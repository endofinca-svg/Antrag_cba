#!/usr/bin/env python3
"""Non-oracle hard-hint repair experiment, fixed channel and random seeds."""
import argparse,csv,json,time,platform
from pathlib import Path
from collections import Counter
import numpy as np
from hints import noise_bytes,prior_from_training,posterior_table,decode_marginals,wilson_interval
from hint_correction import correct_hints


def run(dataset,output,train_count=100,test_count=100,seed=2026120201,hint_count=520,
        configurations=((.001,.00001),(.005,.00001),(.01,.001),(.05,.001),(.1,.001),(.2,.001)),
        alternative_counts=(2,4)):
    output=Path(output);output.mkdir(parents=True,exist_ok=True)
    data=np.load(dataset);x=np.concatenate((data['f'],data['g']),axis=1).astype(np.int8)
    train=x[:train_count];truth=x[train_count:train_count+test_count];h=data['h'][train_count:train_count+test_count]
    prior=prior_from_training(train);rows=[]
    for ci,(p10,p01) in enumerate(configurations):
        rng=np.random.default_rng(np.random.SeedSequence([seed,12345,ci]))
        observed=noise_bytes(truth,p10,p01,rng);post=posterior_table(prior,p10,p01)
        guesses,confidences=decode_marginals(observed,post)
        for j in range(test_count):
            known=np.zeros(x.shape[1],dtype=bool)
            known[np.argsort(-confidences[j],kind='stable')[:hint_count]]=True
            # Evaluation labels below never enter correct_hints.
            error_positions=known&(guesses[j]!=truth[j])
            true_errors=int(error_positions.sum())
            for altcount in alternative_counts:
                t=time.perf_counter()
                rec=correct_hints(h[j],observed[j],post,known,guesses[j],alternative_count=altcount)
                elapsed=time.perf_counter()-t
                candidate=rec['candidate'];success=int(candidate is not None and np.array_equal(candidate,truth[j]))
                alternatives=np.argsort(-post[observed[j].view(np.uint8)],axis=1,kind='stable')[:,:altcount]-128
                covered=bool(np.all(np.any(alternatives[error_positions]==truth[j,error_positions,None],axis=1)))
                rows.append(dict(p10=p10,p01=p01,key_id=train_count+j,hint_count=hint_count,alternatives=altcount,
                    true_hint_errors=true_errors,true_errors_in_alternatives=int(covered),
                    zero_error_baseline=int(true_errors==0),recovered=success,
                    wrong_valid_candidate=int(candidate is not None and not success),status=rec['status'],
                    repaired_hints=rec['repaired_hints'],checks=rec['checks'],options=rec['options'],
                    syndrome_matches=rec['syndrome_matches'],seconds=elapsed))
        print(f'Correction finished p10={p10} p01={p01}',flush=True)
    with open(output/'hints_correction_trials.csv','w',newline='') as f:
        w=csv.DictWriter(f,fieldnames=list(rows[0]));w.writeheader();w.writerows(rows)
    summary=[]
    for p10,p01 in configurations:
      for alt in alternative_counts:
        g=[r for r in rows if r['p10']==p10 and r['p01']==p01 and r['alternatives']==alt]
        success=sum(r['recovered'] for r in g)
        summary.append(dict(p10=p10,p01=p01,hint_count=hint_count,alternatives=alt,test_keys=len(g),
          recovered=success,recovery_wilson95=wilson_interval(success,len(g)),
          baseline_no_correction=sum(r['zero_error_baseline'] for r in g),
          wrong_valid_candidates=sum(r['wrong_valid_candidate'] for r in g),
          true_hint_error_histogram=dict(Counter(r['true_hint_errors'] for r in g)),
          oracle_upper_bound_two_errors=sum(r['true_hint_errors']<=2 for r in g),
          truth_in_list_two_errors=sum(r['true_hint_errors']<=2 and r['true_errors_in_alternatives'] for r in g),
          mean_seconds=float(np.mean([r['seconds'] for r in g])),
          median_seconds=float(np.median([r['seconds'] for r in g])),
          maximum_seconds=max(r['seconds'] for r in g),
          mean_options=float(np.mean([r['options'] for r in g])),
          status_counts=dict(Counter(r['status'] for r in g))))
    (output/'hints_correction_summary.json').write_text(json.dumps(dict(metadata=dict(
       seed=seed,dataset=str(dataset),train_indices=[0,train_count-1],test_indices=[train_count,train_count+test_count-1],
       description='Single/pair syndrome hash, no oracle hints or correction positions; same noise as hints_top.',
       python=platform.python_version(),numpy=np.__version__),summary=summary),indent=2))
    return summary


if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--dataset',default='data/keys.npz');p.add_argument('--output',default='results')
    p.add_argument('--train',type=int,default=100);p.add_argument('--test',type=int,default=100)
    a=p.parse_args();run(a.dataset,a.output,a.train,a.test)
