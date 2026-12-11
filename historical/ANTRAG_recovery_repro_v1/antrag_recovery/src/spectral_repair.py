#!/usr/bin/env python3
"""Heuristic annular-aware discrete posterior repair. No truth enters decoding.

This is an exploratory ablation, not a certified decoder. Marginal byte priors
are learned on train keys; penalty weight is selected on separate development
keys. All candidate lists are obtained from observations and this prior.
"""
from pathlib import Path
import argparse, json, time
import numpy as np
from numba import njit
from hints import (noise_bytes, prior_from_training, posterior_table,
                   negacyclic_matrix, complete_from_hints)
ROOT=Path(__file__).resolve().parents[1]

@njit(cache=True)
def loss(s,L,U,q,mode):
    if mode==0:
        t=max(L-s,0.)+max(s-U,0.)
        return (t/q)**2
    return ((s-q)/q)**2

@njit(cache=True)
def repair_core(candidates,costs,er,ei,weight,L,U,q,mode,max_sweeps,order):
    p,k=candidates.shape; n=p//2; m=n//2
    x=candidates[:,0].copy()
    fr=np.zeros(m); fi=np.zeros(m); gr=np.zeros(m); gi=np.zeros(m)
    for j in range(n):
        for a in range(m):
            fr[a]+=x[j]*er[a,j]; fi[a]+=x[j]*ei[a,j]
            gr[a]+=x[n+j]*er[a,j]; gi[a]+=x[n+j]*ei[a,j]
    s=fr*fr+fi*fi+gr*gr+gi*gi
    indices=np.zeros(p,np.int64)
    moves=0; sweeps=0
    for sweep in range(max_sweeps):
        changed=0
        for jj in range(p):
            j=order[jj]; col=j%n
            best=indices[j]; bestdiff=0.
            for v in range(k):
                delta=candidates[j,v]-x[j]
                if delta==0: continue
                dif=costs[j,v]-costs[j,indices[j]]
                for a in range(m):
                    if j<n: dot=fr[a]*er[a,col]+fi[a]*ei[a,col]
                    else: dot=gr[a]*er[a,col]+gi[a]*ei[a,col]
                    news=s[a]+2*delta*dot+delta*delta
                    dif+=weight*(loss(news,L,U,q,mode)-loss(s[a],L,U,q,mode))
                if dif < bestdiff-1e-10:
                    bestdiff=dif; best=v
            if best!=indices[j]:
                delta=candidates[j,best]-x[j]
                for a in range(m):
                    if j<n:
                        fr[a]+=delta*er[a,col]; fi[a]+=delta*ei[a,col]
                    else:
                        gr[a]+=delta*er[a,col]; gi[a]+=delta*ei[a,col]
                    s[a]=fr[a]*fr[a]+fi[a]*fi[a]+gr[a]*gr[a]+gi[a]*gi[a]
                x[j]=candidates[j,best]; indices[j]=best; changed+=1; moves+=1
        sweeps=sweep+1
        if changed==0: break
    # Local conditional scores, NOT calibrated global posterior probabilities.
    conditional=np.zeros((p,k))
    for j in range(p):
        col=j%n
        for v in range(k):
            delta=candidates[j,v]-x[j]
            dif=costs[j,v]-costs[j,indices[j]]
            for a in range(m):
                if j<n: dot=fr[a]*er[a,col]+fi[a]*ei[a,col]
                else: dot=gr[a]*er[a,col]+gi[a]*ei[a,col]
                news=s[a]+2*delta*dot+delta*delta
                dif+=weight*(loss(news,L,U,q,mode)-loss(s[a],L,U,q,mode))
            conditional[j,v]=dif
    return x,conditional,s,moves,sweeps


def repair(y, table, alpha=1.15, q=12289, weight=100.,mode=0, topk=4,max_sweeps=12):
    y=np.asarray(y,dtype=np.int8); n=len(y)//2
    rows=table[y.view(np.uint8)]
    idx=np.argsort(-rows,axis=1)[:,:topk]
    cand=(idx-128).astype(np.int64)
    costs=-np.log(np.maximum(np.take_along_axis(rows,idx,axis=1),1e-300))
    theta=np.pi*(2*np.arange(n//2)[:,None]+1)*np.arange(n)[None,:]/n
    order=np.argsort(costs[:,1]-costs[:,0]).astype(np.int64)
    x,cond,s,moves,sweeps=repair_core(cand,costs,np.cos(theta),np.sin(theta),weight,q/alpha**2,q*alpha**2,q,mode,max_sweeps,order)
    cond-=np.min(cond,axis=1,keepdims=True)
    pp=np.exp(-cond); pp/=pp.sum(axis=1,keepdims=True)
    chosen=np.argmax(cand==x[:,None],axis=1)
    conf=pp[np.arange(len(x)),chosen]
    return dict(x=x,confidence=conf,moves=int(moves),sweeps=int(sweeps),violations=int(np.count_nonzero((s<q/alpha**2-1e-8)|(s>q*alpha**2+1e-8))))


def main():
    pa=argparse.ArgumentParser();pa.add_argument('--dev',type=int,default=12);pa.add_argument('--test',type=int,default=100);pa.add_argument('--completion',action='store_true');pa.add_argument('--weights',default='0,1,10,100,1000');a=pa.parse_args()
    data=np.load(ROOT/'data/keys.npz');truth=np.concatenate([data['f'],data['g']],axis=1)
    prior=prior_from_training(truth[:100]);weights=[float(t) for t in a.weights.split(',')]
    rows=[];devrows=[];params=[]
    t0=time.perf_counter()
    for p10 in [.01,.05,.1]:
        tab=posterior_table(prior,p10,.001)
        records=[]
        # Paired noise reused across candidate weights and modes.
        devobs=[noise_bytes(truth[i],p10,.001,np.random.default_rng(9921000+int(p10*1e6)+i)) for i in range(200,200+a.dev)]
        for mode in [0,1]:
            for weight in weights:
                errors=[];viol=[]
                for offset,y in enumerate(devobs):
                    out=repair(y,tab,weight=weight,mode=mode)
                    errors.append(int(np.count_nonzero(out['x']!=truth[200+offset])))
                    viol.append(out['violations'])
                rec=dict(p10=p10,mode=['hinge','center'][mode],weight=weight,errors_mean=float(np.mean(errors)),violations_mean=float(np.mean(viol)))
                records.append(rec);devrows.append(rec)
                print('dev',rec,flush=True)
        # Each penalty family separately tuned; evaluate both families and byte MAP.
        selected=[min([r for r in records if r['mode']==name],key=lambda r:(r['errors_mean'],r['weight'])) for name in ['hinge','center']]
        params.extend(selected)
        for i in range(100,100+a.test):
            y=noise_bytes(truth[i],p10,.001,np.random.default_rng(9921000+int(p10*1e6)+i))
            for setting in [dict(mode='baseline',weight=0.)]+selected:
                mode=0 if setting['mode'] in ['hinge','baseline'] else 1
                st=time.perf_counter();out=repair(y,tab,weight=setting['weight'],mode=mode)
                x=out.pop('x');confidence=out.pop('confidence')
                H=negacyclic_matrix(data['h'][i],12289)
                public_valid=bool(np.all((H@x[:512]-x[512:])%12289==0))
                rec=dict(key=i,p10=p10,p01=.001,mode=setting['mode'],weight=setting['weight'],errors=int(np.count_nonzero(x!=truth[i])),exact=bool(np.array_equal(x,truth[i])),public_valid=public_valid,seconds=time.perf_counter()-st,**out)
                for count in [520,600]:
                    known=np.zeros(1024,dtype=bool);known[np.argsort(-confidence)[:count]]=True
                    rec['top%d_hint_errors'%count]=int(np.count_nonzero(x[known]!=truth[i,known]))
                    if a.completion:
                        comp=complete_from_hints(data['h'][i],known,x,matrix=H)
                        rec['top%d_completion_status'%count]=comp['status']
                        rec['top%d_exact_recovery'%count]=bool(comp['candidate'] is not None and np.array_equal(comp['candidate'],truth[i]))
                rows.append(rec)
            if (i-99)%10==0:print('test',p10,i-99,flush=True)
        (ROOT/'results/spectral_raw.json').write_text(json.dumps(dict(configuration={'dev':a.dev,'test':a.test,'weights':weights,'topk':4,'sweeps':12,'noise_seed':'9921000+int(p10*1e6)+key','training':'0:100','dev':'200:200+dev','test':'100:100+test','posterior':'empirical pseudocount .5; independent per-coordinate marginal','confidence':'local conditional softmax on top4, NOT calibrated'},selected=params,development=devrows,test=rows),indent=2))
    summary=[]
    for p10 in [.01,.05,.1]:
        for name in ['baseline','hinge','center']:
            subset=[r for r in rows if r['p10']==p10 and r['mode']==name]
            rec=dict(p10=p10,mode=name,weight=subset[0]['weight'],count=len(subset),mean_errors=float(np.mean([r['errors'] for r in subset])),exact=sum(r['exact'] for r in subset),public_valid=sum(r['public_valid'] for r in subset),mean_violations=float(np.mean([r['violations'] for r in subset])),mean_seconds=float(np.mean([r['seconds'] for r in subset])))
            for count in [520,600]:
                rec['mean_top%d_hint_errors'%count]=float(np.mean([r['top%d_hint_errors'%count] for r in subset]))
                rec['top%d_all_correct'%count]=sum(r['top%d_hint_errors'%count]==0 for r in subset)
                if a.completion:rec['top%d_exact_recovery'%count]=sum(r['top%d_exact_recovery'%count] for r in subset)
            summary.append(rec)
    (ROOT/'results/spectral_summary.json').write_text(json.dumps(dict(summary=summary,elapsed=time.perf_counter()-t0),indent=2))
    print(json.dumps(summary,indent=2),flush=True)
if __name__=='__main__':main()
