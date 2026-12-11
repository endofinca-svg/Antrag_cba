"""One EC update per round, then observable completion and verification.

No secret reference, error mask, clean cache, or original-key file is accepted.
Stopping certifies the implemented public/structural/functional checks, not
identity with an unknown historical memory image.
"""
from pathlib import Path
import hashlib,math,sys,time
import numpy as np
from scipy.special import logsumexp
ROOT=Path(__file__).resolve().parent
sys.path.insert(0,str(ROOT/'decoder'))
from experiment import Transform,VALUES,VAR_INT_PRIOR,integer_posterior,exact_score
from float_posterior import float_likelihood_nodes
from iterative import _integer_moments,_fourier_moments,_extrinsic
from algebraic_completion import PublicCompletion,negacyclic,center,N,Q,ALPHA
from structured_decoder import structured_score
from full_key import FullKey
from sign_check import SignCheck

class ECState:
    def __init__(self,oi,ow,p01,p10,transform):
        self.oi=np.asarray(oi).copy();self.ow=np.asarray(ow).copy()
        self.p01=p01;self.p10=p10;self.T=transform;self.B=transform.matrix
        self.log_integer,self.mean,self.var,self.mode=integer_posterior(oi,p01,p10)
        L=float_likelihood_nodes(ow,p01,p10,16*math.sqrt(VAR_INT_PRIOR),top_bits=6)
        self.nodes=L['nodes']/16;self.within=L['within_var']/256;self.log_measure=L['log_measure']
        self.lam_if=1/max(float(self.var.mean()),1e-8)
        self.eta_if=self.lam_if*(self.B@self.mean)
        self.lam_fi=0.;self.eta_fi=np.zeros(N)
        self.candidates=[];self.scores=[];self.seen=set();self.add(self.mode)
        self.rounded=self.mode.copy();self.round=0;self.stable=0;self.active=True;self.status='initialized'
        self.last_logp=self.log_integer-logsumexp(self.log_integer,axis=1)[:,None]
    def add(self,c):
        c=np.asarray(c,dtype=np.int8).copy();key=c.tobytes()
        if key in self.seen:return
        self.seen.add(key);self.candidates.append(c)
        self.scores.append(exact_score(c,self.oi,self.ow,self.p01,self.p10,self.T))
    def step(self):
        if not self.active:return
        self.round+=1
        zm,zv=_fourier_moments(self.nodes,self.within,self.log_measure,self.lam_if,self.eta_if)
        proposal=_extrinsic(zm,zv,self.lam_if,self.eta_if)
        if proposal is None:
            self.active=False;self.status='nonpositive_fourier_precision';return
        lp,eta=proposal
        self.lam_fi=.5*self.lam_fi+.5*lp
        self.eta_fi=.5*self.eta_fi+.5*(self.B.T@eta)
        m,v,mode=_integer_moments(self.log_integer,self.lam_fi,self.eta_fi)
        rounded=np.clip(np.rint(m),-128,127).astype(int)
        self.add(mode);self.add(rounded)
        change=float(np.linalg.norm(m-self.mean)/math.sqrt(N))
        self.mean,self.var,self.mode,self.rounded=m,v,mode,rounded
        lp=self.log_integer+self.eta_fi[:,None]*VALUES[None,:]-.5*self.lam_fi*VALUES[None,:]**2
        self.last_logp=lp-logsumexp(lp,axis=1)[:,None]
        self.stable=self.stable+1 if change<1e-7 else 0
        proposal=_extrinsic(m,v,self.lam_fi,self.eta_fi)
        if proposal is None:
            self.active=False;self.status='nonpositive_integer_precision';return
        lp,eta=proposal
        self.lam_if=.5*self.lam_if+.5*lp
        self.eta_if=.5*self.eta_if+.5*(self.B@eta)
        self.active=self.stable<3;self.status='updated' if self.active else 'stable'
    def snapshot(self):
        k=int(np.argmax(self.scores))
        return {'round':self.round,'active':self.active,'status':self.status,
                'candidate_count':len(self.candidates),'mode':self.mode.astype(int).tolist(),
                'best':self.candidates[k].astype(int).tolist(),'best_score':self.scores[k],
                'p92':{str(a):float(np.exp(self.last_logp[92,a+128])) for a in [0,1,2,3]},
                'integer_variance':float(self.var.mean())}

class VerificationGate:
    def __init__(self,h,oi,ow,p01,p10,T,bridge,signer):
        self.P=PublicCompletion(h);self.h=np.asarray(h,dtype=np.int64)%Q
        self.oi=oi;self.ow=ow;self.p01=p01;self.p10=p10;self.T=T;self.bridge=bridge;self.signer=signer
        self.seen_directions=set();self.seen_pairs=set();self.valid={};self.sign_cache={}
    def check(self,states,round_id):
        details=[]
        for side,state in enumerate(states):
            multiplier=self.h if side==0 else self.P.h_inverse
            if multiplier is None:continue
            for index,a0 in enumerate(state.candidates):
                a=a0.astype(np.int64);code=(side,a0.tobytes())
                if code in self.seen_directions:continue
                self.seen_directions.add(code)
                other=center(negacyclic(multiplier,a))
                row={'source':'f' if side==0 else 'g','candidate_index':index,
                     'outside_int8':int(np.count_nonzero((other < -128)|(other > 127))),
                     'other_maxabs':int(np.max(np.abs(other)))}
                if row['outside_int8']:
                    row['status']='range_rejected';details.append(row);continue
                f,g=(a,other) if side==0 else (other,a)
                if f.sum()%2==0 or g.sum()%2==0:
                    row['status']='parity_rejected';details.append(row);continue
                f=f.astype(np.int8);g=g.astype(np.int8);key=f.tobytes()+g.tobytes()
                if key in self.seen_pairs:
                    row['status']='duplicate_pair';details.append(row);continue
                self.seen_pairs.add(key)
                zf=self.T.fft(f);zg=self.T.fft(g)
                D=zf[:256]**2+zf[256:]**2+zg[:256]**2+zg[256:]**2
                row['D_min']=float(D.min());row['D_max']=float(D.max())
                if np.any(D<Q/ALPHA**2-1e-8) or np.any(D>Q*ALPHA**2+1e-8):
                    row['status']='band_rejected';details.append(row);continue
                sk=self.bridge.reconstruct(f,g)
                if sk is None:
                    row['status']='reconstruction_failed';details.append(row);continue
                c=sk['coefficients'];det=negacyclic(c[0],c[3])-negacyclic(c[1],c[2])
                ok_ntru=bool(det[0]==Q and np.count_nonzero(det[1:])==0)
                ok_public=bool(np.array_equal(sk['public_hint'].astype(np.int64)%Q,self.h))
                ok_second=bool(np.all((negacyclic(self.h,c[2])-c[3])%Q==0))
                finite=bool(np.all(np.isfinite(sk['caches'])))
                row.update(ntru=ok_ntru,public_key=ok_public,second_public_relation=ok_second,finite_caches=finite)
                if not all([ok_ntru,ok_public,ok_second,finite]):
                    row['status']='full_validation_failed';details.append(row);continue
                score=sum(structured_score(c[i],self.oi[i],{'base':self.ow[i]},self.p01,self.p10,self.T,mode='single',prefix_bits=48) for i in range(2))
                row.update(status='valid_candidate',score=score)
                self.valid[key]={'key':sk,'score':score,'origin':dict(row)}
                details.append(row)
        ordered=sorted(self.valid.items(),key=lambda kv:kv[1]['score'],reverse=True)
        summary={'round':round_id,'h_invertible':self.P.h_inverse is not None,
                 'new_completion_attempts':len(details),'cumulative_completion_attempts':len(self.seen_directions),
                 'valid_candidates':len(ordered),'details':details,'accepted':False}
        # With several surviving keys, do not turn an uncalibrated score gap into
        # certainty about which historical memory image was originally stored.
        if len(ordered)!=1:
            summary['decision']='continue_no_candidate' if not ordered else 'continue_ambiguous'
            return None,summary
        code,entry=ordered[0]
        if code not in self.sign_cache:
            message=hashlib.sha256(b'Antrag early-stop public-key functional check v2').digest()
            seed=hashlib.sha384(b'Antrag early-stop v2 signer randomness').digest()
            self.sign_cache[code]=self.signer.check(entry['key']['object'],self.h,seed=seed,message=message)
        check=self.sign_cache[code];summary['signature_check']=check
        if not check['verified']:
            summary['decision']='continue_signature_failed';return None,summary
        summary.update(accepted=True,decision='accept_verified_signing_key',selected_score=entry['score'])
        return entry['key'],summary

def recover_early(oi,ow,h,p01,p10,T,bridge,signer,max_rounds=20):
    start=time.monotonic();states=[ECState(oi[i],ow[i],p01,p10,T) for i in [0,1]]
    gate=VerificationGate(h,oi,ow,p01,p10,T,bridge,signer);history=[]
    for t in range(max_rounds+1):
        if t:
            for s in states:s.step()
        key,check=gate.check(states,t)
        modes=[s.mode for s in states]
        residual=(negacyclic(h,modes[0])-modes[1])%Q
        history.append({'round':t,'states':[s.snapshot() for s in states],
                        'current_mode_public_residual_nonzero':int(np.count_nonzero(residual)),
                        'verification':check})
        if key is not None:
            return {'status':'accepted_verified_signing_key','stop_round':t,'key':key,
                    'history':history,'seconds':time.monotonic()-start}
        if t==max_rounds or not any(s.active for s in states):break
    return {'status':'unresolved','stop_round':history[-1]['round'],'key':None,
            'history':history,'seconds':time.monotonic()-start}
