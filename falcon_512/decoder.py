"""Unchanged scalar damped EC equations with storage-specific likelihoods.
No clean coefficients, cache, error mask or generation seed are decoder inputs.
"""
import math,time
from pathlib import Path
import numpy as np
from scipy.special import log_ndtr,logsumexp
from core.moments import VALUES,_integer_moments,_fourier_moments,_extrinsic
from core.float_posterior import float_likelihood_nodes,_log_channel
from core.float_multi import nodes_for_reads
from adapters import Falcon,Mitaka,negacyclic,center
Q=12289

def prior(n,bound):
    sigma=1.17*math.sqrt(Q/(2*n))
    lo=log_ndtr(-(np.abs(VALUES)-.5)/sigma)
    hi=log_ndtr(-(np.abs(VALUES)+.5)/sigma)
    lp=lo+np.log(-np.expm1(hi-lo))
    lp[np.abs(VALUES)>bound]=-np.inf
    lp-=logsumexp(lp)
    return lp,float(np.sum(np.exp(lp)*VALUES**2))

def integer_evidence(observed,kind,bits,lp,p01,p10,n):
    if kind=='none':
        return np.broadcast_to(lp,(n,len(VALUES))).copy()
    if kind=='double_integer':
        cand=VALUES.astype(np.float64).view(np.uint64);nbits=64
    elif kind=='packed':
        cand=(VALUES & ((1<<bits)-1)).astype(np.uint64);nbits=bits
    else: raise ValueError(kind)
    return lp[None,:]+_log_channel(cand[None,:],np.asarray(observed,np.uint64)[:,None],nbits,p01,p10)

class State:
    def __init__(self,obs_i,obs_f,kind,bits,lp,var_prior,p01,p10,adapter,sign=1):
        self.n=adapter.n;self.sign=sign;self.T=adapter;self.B=sign*adapter.get_matrix()
        self.p01=p01;self.p10=p10;self.obs_i=obs_i;self.obs_f=obs_f
        self.kind=kind;self.bits=bits;self.lp=lp
        self.li=integer_evidence(obs_i,kind,bits,lp,p01,p10,self.n)
        w=np.exp(self.li-logsumexp(self.li,axis=1)[:,None])
        self.mean=w@VALUES
        self.var=np.sum(w*(VALUES[None,:]-self.mean[:,None])**2,axis=1)
        self.mode=VALUES[self.li.argmax(axis=1)]
        scale=math.sqrt(self.n/2)
        L=nodes_for_reads(obs_f,p01,p10,scale*math.sqrt(var_prior),top_bits=6)
        self.nodes=L['nodes']/scale;self.within=L['within_var']/scale**2;self.lm=L['log_measure']
        self.lam_if=1/max(float(self.var.mean()),1e-8);self.eta_if=self.lam_if*(self.B@self.mean)
        self.lam_fi=0.;self.eta_fi=np.zeros(self.n)
        self.candidates=[];self.scores=[];self.seen=set();self.round=0;self.stable=0;self.active=True
        self.status='initialized';self.add(self.mode)
    def score(self,c):
        c=np.asarray(c,dtype=np.int64);z=self.sign*self.T.fft(c)
        score=float(_log_channel(z.view(np.uint64),self.obs_f,64,self.p01,self.p10).sum())
        score+=float(self.li[np.arange(self.n),c+128].sum())
        return score
    def add(self,c):
        c=np.asarray(c,np.int8).copy();code=c.tobytes()
        if code not in self.seen:
            self.seen.add(code);self.candidates.append(c);self.scores.append(self.score(c))
    def step(self):
        if not self.active:return
        self.round+=1
        zm,zv=_fourier_moments(self.nodes,self.within,self.lm,self.lam_if,self.eta_if)
        proposal=_extrinsic(zm,zv,self.lam_if,self.eta_if)
        if proposal is None:
            self.active=False;self.status='nonpositive_fourier_precision';return
        l,e=proposal
        self.lam_fi=.5*self.lam_fi+.5*l;self.eta_fi=.5*self.eta_fi+.5*(self.B.T@e)
        m,v,mode=_integer_moments(self.li,self.lam_fi,self.eta_fi)
        rounded=np.clip(np.rint(m),-128,127).astype(int)
        self.add(mode);self.add(rounded)
        change=float(np.linalg.norm(m-self.mean)/math.sqrt(self.n))
        self.mean,self.var,self.mode=m,v,mode
        self.stable=self.stable+1 if change<1e-7 else 0
        proposal=_extrinsic(m,v,self.lam_fi,self.eta_fi)
        if proposal is None:
            self.active=False;self.status='nonpositive_integer_precision';return
        l,e=proposal
        self.lam_if=.5*self.lam_if+.5*l;self.eta_if=.5*self.eta_if+.5*(self.B@e)
        self.active=self.stable<3;self.status='updated' if self.active else 'stable'
    def snapshot(self):
        return dict(round=self.round,active=self.active,status=self.status,
                    mode=self.mode.astype(int).tolist(),candidate_count=len(self.candidates),
                    best_score=max(self.scores),integer_variance=float(self.var.mean()))

class PublicCompletion:
    matrices={}
    def __init__(self,h):
        self.h=np.asarray(h,np.int64)%Q;n=len(h);self.n=n
        if n not in self.matrices:
            primitive=next(a for a in range(2,Q) if pow(a,(Q-1)//2,Q)!=1 and pow(a,(Q-1)//3,Q)!=1)
            psi=pow(primitive,(Q-1)//(2*n),Q);roots=[pow(psi,2*j+1,Q) for j in range(n)]
            V=np.empty((n,n),np.int64);W=np.empty((n,n),np.int64);ni=pow(n,-1,Q)
            for j,r in enumerate(roots):
                x,y,ri=1,ni,pow(r,-1,Q)
                for k in range(n):
                    V[j,k],W[k,j]=x,y;x=x*r%Q;y=y*ri%Q
            self.matrices[n]=(V,W)
        V,W=self.matrices[n];freq=V@self.h%Q;self.hinv=None
        if np.all(freq):
            self.hinv=center(W@np.array([pow(int(v),-1,Q) for v in freq],np.int64)%Q)
            chk=negacyclic(self.h,self.hinv)%Q
            assert chk[0]==1 and np.count_nonzero(chk[1:])==0

class Gate:
    def __init__(self,h,scheme,adapter,solver,states,bound):
        self.P=PublicCompletion(h);self.h=self.P.h;self.scheme=scheme
        self.T=adapter;self.solver=solver;self.states=states;self.bound=bound
        self.directions=set();self.pairs=set();self.valid={}
    def check(self):
        rows=[];n=self.T.n
        for side,s in enumerate(self.states):
            mult=self.h if side==0 else self.P.hinv
            if mult is None:continue
            for idx,a0 in enumerate(s.candidates):
                code=(side,a0.tobytes())
                if code in self.directions:continue
                self.directions.add(code);a=a0.astype(np.int64)
                other=center(negacyclic(mult,a));row=dict(side=side,index=idx)
                row['outside_range']=int(np.count_nonzero(np.abs(other)>self.bound))
                if row['outside_range']:
                    row['status']='range_rejected';rows.append(row);continue
                f,g=(a,other) if side==0 else (other,a)
                if not np.any(f) or not np.any(g):
                    row['status']='zero_rejected';rows.append(row);continue
                if self.scheme=='falcon' and (f.sum()%2==0 or g.sum()%2==0):
                    row['status']='parity_rejected';rows.append(row);continue
                key=f.astype(np.int8).tobytes()+g.astype(np.int8).tobytes()
                if key in self.pairs:continue
                self.pairs.add(key)
                zf=self.T.fft(f);zg=self.T.fft(g);hn=n//2
                D=zf[:hn]**2+zf[hn:]**2+zg[:hn]**2+zg[hn:]**2
                if self.scheme=='falcon':
                    norm=float(f@f+g@g);dual=float(2/n*Q**2*np.sum(1/D))
                    if norm>=16823 or dual>=16822.4121:
                        row['status']='falcon_norm_rejected';rows.append(row);continue
                else:
                    upper=self.T.sigma_square/(1.32**2);lower=Q**2/upper
                    if np.any(D<lower-1e-7) or np.any(D>upper+1e-7):
                        row['status']='mitaka_sampling_width_rejected';rows.append(row);continue
                solved=self.solver.solve(f,g)
                if solved is None:
                    row['status']='ntru_failed';rows.append(row);continue
                c,h=solved
                det=negacyclic(c[0],c[3])-negacyclic(c[1],c[2])
                if det[0]!=Q or np.count_nonzero(det[1:]) or not np.array_equal(h,self.h):
                    row['status']='algebra_failed';rows.append(row);continue
                obj=self.T.expand(c)
                if obj is None:
                    row['status']='expansion_failed';rows.append(row);continue
                payload=obj[8:] if self.scheme=='falcon' else obj
                if not np.all(np.isfinite(payload.view(np.float64))):
                    row['status']='expansion_failed';rows.append(row);continue
                row['status']='valid_candidate'
                score=self.states[0].score(c[0])+self.states[1].score(c[1]);row['score']=score
                self.valid[key]=dict(coefficients=c,expanded_storage=obj,score=score)
                rows.append(row)
        if len(self.valid)!=1:return None,dict(attempts=rows,valid=len(self.valid),decision='continue')
        value=next(iter(self.valid.values()));flags=self.T.sign_check(value['expanded_storage'],self.h)
        if flags&1:
            return value,dict(attempts=rows,valid=1,decision='accept',signature_flags=flags)
        return None,dict(attempts=rows,valid=1,decision='signature_failed',signature_flags=flags)

def recover(observation,scheme,mode,p01,p10,adapter,solver,max_rounds=20):
    start=time.monotonic();n=adapter.n
    bound=(1<<(adapter.fg_bits-1))-1 if scheme=='falcon' else 127
    lp,vp=prior(n,bound)
    ow=adapter.basis_words(observation['expanded_storage'])
    if mode.endswith('_copies'):
        assert scheme=='mitaka'
        all_words=observation['expanded_storage'].view(np.uint64).reshape(14,n)
        ow=np.array([all_words[[0,4]],all_words[[1,5]]])
    if mode.startswith('fft_only'):kind='none';oi=[None,None];bits=0
    else:
        oi=adapter.unpack_integer(observation['integer_storage'])
        kind='packed' if scheme=='falcon' else 'double_integer'
        bits=adapter.fg_bits if scheme=='falcon' else 64
    states=[State(oi[i],ow[i],kind,bits,lp,vp,p01,p10,adapter,-1 if scheme=='falcon' and i==0 else 1) for i in range(2)]
    gate=Gate(observation['public_h'],scheme,adapter,solver,states,bound);trace=[]
    key=None
    for t in range(max_rounds+1):
        if t:
            for s in states:s.step()
        key,decision=gate.check()
        trace.append(dict(round=t,states=[s.snapshot() for s in states],verification=decision))
        if key is not None:break
        if not any(s.active for s in states):break
    return dict(status='accepted' if key is not None else 'unresolved',round=t,
                key=key,trace=trace,seconds=time.monotonic()-start,
                history_candidates=[np.stack(s.candidates) for s in states])
