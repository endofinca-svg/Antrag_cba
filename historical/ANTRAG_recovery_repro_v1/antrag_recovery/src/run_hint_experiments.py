#!/usr/bin/env python3
"""Train/test evaluation of non-oracle byte hints on reference ANT-RAG keys."""
import argparse, csv, json, time, platform
from pathlib import Path
from collections import Counter
import numpy as np
from hints import (noise_bytes, prior_from_training, posterior_table, decode_marginals,
                   negacyclic_matrix, complete_from_hints, wilson_interval)


def evaluate(dataset, output, train_count=100, test_count=100, seed=2026120201,
             rates=(.01,.05,.1,.2), thresholds=(.5,.75,.9,.95,.99,.999,.9999,.99999),
             p01=.001, completion=True):
    dataset=Path(dataset);output=Path(output);output.mkdir(parents=True,exist_ok=True)
    keys=np.load(dataset)
    x=np.concatenate((keys['f'],keys['g']),axis=1).astype(np.int8)
    if len(x)<train_count+test_count:
        raise ValueError(f'Need {train_count+test_count} keys; dataset has {len(x)}')
    train=x[:train_count]; truth=x[train_count:train_count+test_count]
    h=keys['h'][train_count:train_count+test_count]
    n=truth.shape[1]//2;q=12289
    rows=[]
    priors={mode:prior_from_training(train,mode) for mode in ('empirical','gaussian','uniform')}
    max_confidence={}
    for pindex,p10 in enumerate(rates):
        rng=np.random.default_rng(np.random.SeedSequence([seed,pindex]))
        observed=noise_bytes(truth,p10,p01,rng)
        raw_ok=np.sum(observed==truth,axis=1)
        for mode,prior in priors.items():
            table=posterior_table(prior,p10,p01)
            prediction,confidence=decode_marginals(observed,table)
            max_confidence[f'{mode}:{p10}']=float(table.max())
            for key_id in range(test_count):
                H=None
                for tau in thresholds:
                    known=confidence[key_id]>=tau
                    err=int(np.sum(prediction[key_id,known]!=truth[key_id,known]))
                    row=dict(prior=mode,p10=p10,p01=p01,key_id=int(train_count+key_id),threshold=tau,
                      raw_intact=int(raw_ok[key_id]),map_correct=int(np.sum(prediction[key_id]==truth[key_id])),
                      hint_count=int(known.sum()),hint_errors=err,hints_all_correct=int(err==0),
                      expected_hint_errors=float(np.sum(1-confidence[key_id,known])),
                      unknown=int(2*n-known.sum()),completion_status='not_run',recovered=0,
                      completion_seconds=0.,rank=-1)
                    # Only empirical prior is sent through the exact public completion.
                    # Other priors supply a clean extraction/calibration baseline.
                    if completion and mode=='empirical' and row['hint_count']>=n:
                        if H is None: H=negacyclic_matrix(h[key_id],q)
                        t=time.perf_counter()
                        rec=complete_from_hints(h[key_id],known,prediction[key_id],q,matrix=H)
                        row['completion_seconds']=time.perf_counter()-t
                        row['completion_status']=rec['status']
                        row['rank']=-1 if rec['rank'] is None else rec['rank']
                        if rec['candidate'] is not None:
                            row['recovered']=int(np.array_equal(rec['candidate'],truth[key_id]))
                            row['completion_status']='correct' if row['recovered'] else 'wrong_candidate'
                    elif mode=='empirical' and completion:
                        row['completion_status']='too_few_hints'
                    rows.append(row)
        print(f'Completed p10={p10} p01={p01} on {test_count} test keys',flush=True)
    with open(output/'hints_trials.csv','w',newline='') as fp:
        w=csv.DictWriter(fp,fieldnames=list(rows[0]));w.writeheader();w.writerows(rows)
    summaries=[]
    for mode in priors:
      for p10 in rates:
       for tau in thresholds:
        group=[r for r in rows if r['prior']==mode and r['p10']==p10 and r['threshold']==tau]
        successes=sum(r['recovered'] for r in group)
        all_correct=sum(r['hints_all_correct'] for r in group)
        summaries.append(dict(prior=mode,p10=p10,p01=p01,threshold=tau,test_keys=len(group),
          hint_count_mean=float(np.mean([r['hint_count'] for r in group])),
          hint_count_min=min(r['hint_count'] for r in group),hint_count_max=max(r['hint_count'] for r in group),
          hint_errors_total=sum(r['hint_errors'] for r in group),
          expected_hint_errors_total=sum(r['expected_hint_errors'] for r in group),
          all_hints_correct_keys=all_correct,all_hints_correct_wilson95=wilson_interval(all_correct,len(group)),
          unknown_mean=float(np.mean([r['unknown'] for r in group])),
          raw_intact_mean=float(np.mean([r['raw_intact'] for r in group])),
          map_correct_mean=float(np.mean([r['map_correct'] for r in group])),
          completions_correct=successes,completion_wilson95=wilson_interval(successes,len(group)),
          statuses=dict(Counter(r['completion_status'] for r in group)),
          completion_time_total=sum(r['completion_seconds'] for r in group)))
    metadata=dict(dataset=str(dataset),train_indices=[0,train_count-1],test_indices=[train_count,train_count+test_count-1],
      seed=seed,n=n,q=q,p01=p01,thresholds=thresholds,rates=rates,
      prior_pseudocount=.5,max_confidence=max_confidence,python=platform.python_version(),numpy=np.__version__,
      notes=['Confidence is one-coordinate Bayesian score, not certified correctness.',
             'All-correct with zero selected hints is vacuous; inspect hint_count.',
             'Only empirical posterior completion attempted; no oracle selects hints.',
             'Recovered means exact f||g equality, not F,G basis reconstruction.'])
    (output/'hints_summary.json').write_text(json.dumps(dict(metadata=metadata,summary=summaries),indent=2))
    return metadata,summaries


if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--dataset',default='data/keys.npz');p.add_argument('--output',default='results')
    p.add_argument('--train',type=int,default=100);p.add_argument('--test',type=int,default=100);p.add_argument('--seed',type=int,default=2026120201)
    p.add_argument('--p01',type=float,default=.001);p.add_argument('--no-completion',action='store_true')
    args=p.parse_args()
    evaluate(args.dataset,args.output,args.train,args.test,args.seed,p01=args.p01,completion=not args.no_completion)


def evaluate_top(dataset, output, train_count=100, test_count=100, seed=2026120201,
                 configurations=((.001,.00001),(.005,.00001),(.01,.001),(.05,.001),(.1,.001),(.2,.001)),
                 counts=(520,600)):
    """A fixed number of highest-confidence hypotheses, without oracle repair."""
    dataset=Path(dataset);output=Path(output);output.mkdir(parents=True,exist_ok=True)
    keys=np.load(dataset);x=np.concatenate((keys['f'],keys['g']),axis=1).astype(np.int8)
    train=x[:train_count];truth=x[train_count:train_count+test_count]
    h=keys['h'][train_count:train_count+test_count];n=truth.shape[1]//2;q=12289
    prior=prior_from_training(train,'empirical');rows=[]
    for ci,(p10,p01) in enumerate(configurations):
        rng=np.random.default_rng(np.random.SeedSequence([seed,12345,ci]))
        observed=noise_bytes(truth,p10,p01,rng)
        prediction,confidence=decode_marginals(observed,posterior_table(prior,p10,p01))
        for j in range(test_count):
            H=negacyclic_matrix(h[j],q)
            order=np.argsort(-confidence[j],kind='stable')
            for count in counts:
                known=np.zeros(2*n,dtype=bool);known[order[:count]]=True
                t=time.perf_counter();r=complete_from_hints(h[j],known,prediction[j],q,matrix=H);elapsed=time.perf_counter()-t
                errors=int(np.sum(prediction[j,known]!=truth[j,known]))
                recovered=int(r['candidate'] is not None and np.array_equal(r['candidate'],truth[j]))
                rows.append(dict(p10=p10,p01=p01,key_id=int(train_count+j),hint_count=count,
                   hint_errors=errors,hints_all_correct=int(errors==0),
                   expected_hint_errors=float(np.sum(1-confidence[j,known])),
                   min_confidence=float(confidence[j,known].min()),
                   unknown=2*n-count,completion_status=r['status'],recovered=recovered,seconds=elapsed))
        print(f'Completed top{counts} p10={p10} p01={p01}',flush=True)
    with open(output/'hints_top_trials.csv','w',newline='') as f:
        w=csv.DictWriter(f,fieldnames=list(rows[0]));w.writeheader();w.writerows(rows)
    summaries=[]
    for p10,p01 in configurations:
      for count in counts:
        g=[r for r in rows if r['p10']==p10 and r['p01']==p01 and r['hint_count']==count]
        success=sum(r['recovered'] for r in g);correct=sum(r['hints_all_correct'] for r in g)
        summaries.append(dict(p10=p10,p01=p01,hint_count=count,test_keys=len(g),
          hint_errors_total=sum(r['hint_errors'] for r in g),expected_hint_errors_total=sum(r['expected_hint_errors'] for r in g),
          all_hints_correct_keys=correct,recovered=success,recovery_wilson95=wilson_interval(success,len(g)),
          status_counts=dict(Counter(r['completion_status'] for r in g)),
          mean_seconds=float(np.mean([r['seconds'] for r in g])),max_seconds=max(r['seconds'] for r in g)))
    (output/'hints_top_summary.json').write_text(json.dumps(dict(seed=seed,train_indices=[0,train_count-1],
       test_indices=[train_count,train_count+test_count-1],summary=summaries),indent=2))
    return summaries
