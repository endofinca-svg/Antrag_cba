#!/usr/bin/env python3
"""Paired held-out diagnostics; truth is used only for scoring."""
from pathlib import Path
import json
import numpy as np
from scipy.stats import binomtest
from hints import noise_bytes,prior_from_training,posterior_table
ROOT=Path(__file__).resolve().parents[1]
raw=json.loads((ROOT/'results/spectral_raw.json').read_text());rows=raw['test'];rng=np.random.default_rng(2026120204);out=[]
for p in [.01,.05,.1]:
 base=sorted([r for r in rows if r['p10']==p and r['mode']=='baseline'],key=lambda r:r['key'])
 for mode in ['hinge','center']:
  meth=sorted([r for r in rows if r['p10']==p and r['mode']==mode],key=lambda r:r['key']);n=len(base)
  delta=np.array([b['errors']-r['errors'] for b,r in zip(base,meth)])
  boots=delta[rng.integers(n,size=(10000,n))].mean(axis=1)
  improved=sum(not b['top520_exact_recovery'] and r['top520_exact_recovery'] for b,r in zip(base,meth))
  worsened=sum(b['top520_exact_recovery'] and not r['top520_exact_recovery'] for b,r in zip(base,meth))
  out.append(dict(p10=p,comparison='baseline vs '+mode,mean_errors_removed=float(delta.mean()),bootstrap95=list(np.quantile(boots,[.025,.975])),direct_completion_improved=improved,direct_completion_worsened=worsened,paired_exact_binomial_p=float(binomtest(improved,improved+worsened).pvalue) if improved+worsened else 1.))
(ROOT/'results/spectral_statistics.json').write_text(json.dumps(out,indent=2))
z=np.load(ROOT/'data/keys.npz');x=np.concatenate([z['f'],z['g']],axis=1);prior=prior_from_training(x[:100]);cov=[]
for p in [.01,.05,.1]:
 tab=posterior_table(prior,p,.001);missing=[]
 for i in range(100,200):
  y=noise_bytes(x[i],p,.001,np.random.default_rng(9921000+int(p*1e6)+i));idx=np.argsort(-tab[y.view(np.uint8)],axis=1)[:,:4]-128
  missing.append(int(np.count_nonzero(~np.any(idx==x[i,:,None],axis=1))))
 cov.append(dict(p10=p,missing_true_candidates_total=sum(missing),keys_all_truth_in_top4=sum(m==0 for m in missing),mean_missing_per_key=float(np.mean(missing))))
(ROOT/'results/spectral_coverage.json').write_text(json.dumps(cov,indent=2))
print(json.dumps(out,indent=2))
