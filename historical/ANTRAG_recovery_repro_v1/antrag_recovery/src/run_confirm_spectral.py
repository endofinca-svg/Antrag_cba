#!/usr/bin/env python3
"""Frozen independent confirmation of the spectral-hint pilot.

No parameter is selected on this dataset. Original training prior and frozen
8-key development choices are reused verbatim. Observations are simulated from
new public-seed keys solely in the experiment harness; repair never sees truth.
"""
from pathlib import Path
import argparse,hashlib,json,time
import numpy as np
from spectral_repair import repair
from hints import (noise_bytes,prior_from_training,posterior_table,
                   complete_from_hints,negacyclic_matrix)
ROOT=Path(__file__).resolve().parents[1]
# Frozen from the original development keys 200:208, before confirmation keys.
FROZEN={.01:[('baseline',0.),('hinge',100.),('center',10.)],
        .05:[('baseline',0.),('hinge',100.),('center',10.)],
        .10:[('baseline',0.),('hinge',10.),('center',10.)]}

def main():
    p=argparse.ArgumentParser();p.add_argument('--count',type=int,default=100);a=p.parse_args()
    old=np.load(ROOT/'data/keys.npz');new=np.load(ROOT/'data/confirm_keys.npz')
    training=np.concatenate([old['f'][:100],old['g'][:100]],axis=1)
    truth=np.concatenate([new['f'],new['g']],axis=1)
    if len(truth)<a.count:raise ValueError('Insufficient confirmation keys')
    prior=prior_from_training(training)
    metadata=dict(purpose='Independent confirmation; no retuning',prior='original keys0:100 empirical+.5 per int8 value',original_key_file='data/keys.npz',confirmation_key_file='data/confirm_keys.npz',confirmation_key_file_sha256=hashlib.sha256((ROOT/'data/confirm_keys.npz').read_bytes()).hexdigest(),original_training_bytes_sha256=hashlib.sha256(training.tobytes()).hexdigest(),frozen_weights={str(p):s for p,s in FROZEN.items()},topk=4,max_sweeps=12,noise_seed='2026120299 + 1000*rate_index + key_index; rates [.01,.05,.1]',p01=.001,count=a.count,confidence='local conditional probability of current value on top4; uncalibrated',tie_break='stable index order',downstream='fixed top520/600 direct completion; separate agent runs frozen syndrome4 then16 fallback')
    (ROOT/'results/confirm_spectral_protocol.json').write_text(json.dumps(metadata,indent=2))
    rows=[];xs=[];cs=[];ys=[];keys=[];rates=[];modes=[];weights=[];t0=time.perf_counter()
    for rate_index,p10 in enumerate([.01,.05,.1]):
        tab=posterior_table(prior,p10,.001)
        for i in range(a.count):
            y=noise_bytes(truth[i],p10,.001,np.random.default_rng(2026120299+1000*rate_index+i))
            H=negacyclic_matrix(new['h'][i],12289)
            for name,weight in FROZEN[p10]:
                st=time.perf_counter();out=repair(y,tab,weight=weight,mode=int(name=='center'),topk=4,max_sweeps=12);elapsed=time.perf_counter()-st
                x=out.pop('x');conf=out.pop('confidence')
                rows.append(dict(key=i,p10=p10,p01=.001,mode=name,weight=weight,seconds=elapsed,errors=int(np.count_nonzero(x!=truth[i])),exact=bool(np.array_equal(x,truth[i])),public_valid=bool(np.all((H@x[:512]-x[512:])%12289==0)),**out))
                r=rows[-1]
                for count in [520,600]:
                    known=np.zeros(1024,dtype=bool);known[np.argsort(-conf,kind='stable')[:count]]=True
                    r['top%d_hint_errors'%count]=int(np.count_nonzero(x[known]!=truth[i,known]))
                    comp=complete_from_hints(new['h'][i],known,x,matrix=H)
                    r['top%d_completion_status'%count]=comp['status']
                    r['top%d_exact_recovery'%count]=bool(comp['candidate'] is not None and np.array_equal(comp['candidate'],truth[i]))
                xs.append(x);cs.append(conf);ys.append(y);keys.append(i);rates.append(p10);modes.append(name);weights.append(weight)
            if (i+1)%10==0:print('confirm',p10,i+1,flush=True)
        np.savez_compressed(ROOT/'results/confirm_spectral_predictions.npz',x=np.asarray(xs,dtype=np.int8),confidence=np.array(cs),observations=np.array(ys),key=np.array(keys),p10=np.array(rates),p01=np.full(len(keys),.001),mode=np.array(modes),weight=np.array(weights))
        (ROOT/'results/confirm_spectral_raw.json').write_text(json.dumps(dict(protocol=metadata,test=rows),indent=2))
    summary=[]
    for p10 in [.01,.05,.1]:
        for name,weight in FROZEN[p10]:
            rr=[r for r in rows if r['p10']==p10 and r['mode']==name]
            r=dict(p10=p10,mode=name,weight=weight,count=len(rr),mean_errors=float(np.mean([x['errors'] for x in rr])),exact=sum(x['exact'] for x in rr),public_valid=sum(x['public_valid'] for x in rr),mean_violations=float(np.mean([x['violations'] for x in rr])),mean_seconds=float(np.mean([x['seconds'] for x in rr])))
            for count in [520,600]:
                r['mean_top%d_hint_errors'%count]=float(np.mean([x['top%d_hint_errors'%count] for x in rr]))
                r['top%d_all_correct'%count]=sum(x['top%d_hint_errors'%count]==0 for x in rr)
                r['top%d_at_most_two_errors'%count]=sum(x['top%d_hint_errors'%count]<=2 for x in rr)
                r['top%d_exact_recovery'%count]=sum(x['top%d_exact_recovery'%count] for x in rr)
            summary.append(r)
    (ROOT/'results/confirm_spectral_summary.json').write_text(json.dumps(dict(summary=summary,elapsed=time.perf_counter()-t0),indent=2))
    print(json.dumps(summary,indent=2),flush=True)
if __name__=='__main__':main()
