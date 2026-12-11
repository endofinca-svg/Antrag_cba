#!/usr/bin/env python3
"""Paired public-syndrome completion after blind spectral hint refinement."""
import argparse,csv,json,time
from pathlib import Path
from collections import Counter
import numpy as np
from hints import prior_from_training,posterior_table,wilson_interval
from hint_correction import correct_hints


def run(dataset,predictions,output,hint_count=520,alternative_count=4,
        fallback_alternatives=None,prior_dataset=None,prefix="hints_spectral"):
    output=Path(output);output.mkdir(parents=True,exist_ok=True)
    dk=np.load(dataset);keys={name:dk[name] for name in ('f','g','h')}
    dp=np.load(predictions);pred={name:dp[name] for name in dp.files}
    truth=np.c_[keys['f'],keys['g']].astype(np.int64)
    if prior_dataset is None:
        prior_training=truth[:100]
    else:
        prior_data=np.load(prior_dataset)
        prior_training=np.c_[prior_data['f'][:100],prior_data['g'][:100]].astype(np.int64)
    prior=prior_from_training(prior_training);tables={};rows=[];candidates=[]
    for j in range(len(pred['key'])):
        key_id=int(pred['key'][j]);p10=float(pred['p10'][j]);p01=float(pred['p01'][j]);mode=str(pred['mode'][j])
        config=(p10,p01)
        if config not in tables:tables[config]=posterior_table(prior,p10,p01)
        post=tables[config];guess=pred['x'][j].astype(np.int64);obs=pred['observations'][j].astype(np.int8)
        known=np.zeros(len(guess),dtype=bool)
        known[np.argsort(-pred['confidence'][j],kind='stable')[:hint_count]]=True
        t=time.perf_counter()
        rec=correct_hints(keys['h'][key_id],obs,post,known,guess,alternative_count=alternative_count)
        fallback_used=bool(rec['candidate'] is None and fallback_alternatives is not None)
        if fallback_used:
            rec=correct_hints(keys['h'][key_id],obs,post,known,guess,alternative_count=fallback_alternatives)
        effective_alternatives=fallback_alternatives if fallback_used else alternative_count
        elapsed=time.perf_counter()-t
        cand=rec['candidate'];success=int(cand is not None and np.array_equal(cand,truth[key_id]))
        candidates.append(np.full(len(guess),-999,dtype=np.int16) if cand is None else cand.astype(np.int16))
        bad=known&(guess!=truth[key_id]);err=int(bad.sum())
        alternatives=np.argsort(-post[obs.view(np.uint8)],axis=1,kind='stable')[:,:effective_alternatives]-128
        covered=bool(np.all(np.any(alternatives[bad]==truth[key_id,bad,None],axis=1)))
        rows.append(dict(record=j,key_id=key_id,p10=p10,p01=p01,mode=mode,weight=float(pred['weight'][j]),
           hint_count=hint_count,alternatives=alternative_count,fallback_used=int(fallback_used),
           effective_alternatives=effective_alternatives,true_hint_errors=err,
           true_errors_in_alternatives=int(covered),baseline_zero_error=int(err==0),recovered=success,
           wrong_valid_candidate=int(cand is not None and not success),status=rec['status'],
           repaired_hints=rec['repaired_hints'],checks=rec['checks'],options=rec['options'],
           syndrome_matches=rec['syndrome_matches'],seconds=elapsed))
        if (j+1)%100==0:
            print(f'Processed spectral record {j+1}/{len(pred["key"])}',flush=True)
            with open(output/f'{prefix}_checkpoint.json','w') as f:json.dump(rows,f)
    with open(output/f'{prefix}_trials.csv','w',newline='') as f:
        w=csv.DictWriter(f,fieldnames=list(rows[0]));w.writeheader();w.writerows(rows)
    np.savez_compressed(output/f'{prefix}_candidates.npz',candidate=np.array(candidates),
        key=pred['key'],p10=pred['p10'],p01=pred['p01'],mode=pred['mode'])
    summary=[]
    for p10,p01 in sorted(tables):
      for mode in sorted(set(pred['mode'])):
        g=[r for r in rows if r['p10']==p10 and r['p01']==p01 and r['mode']==mode]
        success=sum(r['recovered'] for r in g)
        summary.append(dict(p10=p10,p01=p01,mode=str(mode),hint_count=hint_count,alternatives=alternative_count,
           fallback_alternatives=fallback_alternatives,fallback_uses=sum(r['fallback_used'] for r in g),
           test_keys=len(g),recovered=success,recovery_wilson95=wilson_interval(success,len(g)),
           baseline_zero_error=sum(r['baseline_zero_error'] for r in g),
           true_hint_error_histogram=dict(Counter(r['true_hint_errors'] for r in g)),
           oracle_upper_bound_two_errors=sum(r['true_hint_errors']<=2 for r in g),
           truth_in_list_two_errors=sum(r['true_hint_errors']<=2 and r['true_errors_in_alternatives'] for r in g),
           wrong_valid_candidates=sum(r['wrong_valid_candidate'] for r in g),
           mean_seconds=float(np.mean([r['seconds'] for r in g])),
           median_seconds=float(np.median([r['seconds'] for r in g])),
           status_counts=dict(Counter(r['status'] for r in g))))
    payload=dict(metadata=dict(dataset=str(dataset),predictions=str(predictions),prior_dataset=str(prior_dataset or dataset),
         prior_training_indices=[0,99],fallback_alternatives=fallback_alternatives,
         note='Spectral confidence is an uncalibrated conditional score. No truth selected positions/alternatives.'),summary=summary)
    (output/f'{prefix}_summary.json').write_text(json.dumps(payload,indent=2))
    return payload


if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--dataset',default='data/keys.npz');p.add_argument('--predictions',default='results/spectral_predictions.npz')
    p.add_argument('--output',default='results');p.add_argument('--prior-dataset')
    p.add_argument('--fallback-alternatives',type=int);p.add_argument('--prefix',default='hints_spectral')
    a=p.parse_args();run(a.dataset,a.predictions,a.output,fallback_alternatives=a.fallback_alternatives,
      prior_dataset=a.prior_dataset,prefix=a.prefix)
