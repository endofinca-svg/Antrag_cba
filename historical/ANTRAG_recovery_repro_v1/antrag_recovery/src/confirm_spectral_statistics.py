#!/usr/bin/env python3
"""Key-level paired statistics on the independent confirmation dataset."""
from pathlib import Path
import json
import numpy as np
from scipy.stats import binomtest
ROOT=Path(__file__).resolve().parents[1]
rows=json.loads((ROOT/'results/confirm_spectral_raw.json').read_text())['test'];rng=np.random.default_rng(202612029901);out=[]
for p in [.01,.05,.1]:
 base=sorted([r for r in rows if r['p10']==p and r['mode']=='baseline'],key=lambda r:r['key'])
 for mode in ['hinge','center']:
  meth=sorted([r for r in rows if r['p10']==p and r['mode']==mode],key=lambda r:r['key']);n=len(base)
  delta=np.array([b['errors']-r['errors'] for b,r in zip(base,meth)])
  boots=delta[rng.integers(n,size=(10000,n))].mean(axis=1)
  improved=sum(not b['top520_exact_recovery'] and r['top520_exact_recovery'] for b,r in zip(base,meth))
  worsened=sum(b['top520_exact_recovery'] and not r['top520_exact_recovery'] for b,r in zip(base,meth))
  out.append(dict(p10=p,comparison='baseline vs '+mode,mean_errors_removed=float(delta.mean()),bootstrap95=list(np.quantile(boots,[.025,.975])),direct_completion_improved=improved,direct_completion_worsened=worsened,paired_exact_binomial_p=float(binomtest(improved,improved+worsened).pvalue) if improved+worsened else 1.))
(ROOT/'results/confirm_spectral_statistics.json').write_text(json.dumps(out,indent=2))
print(json.dumps(out,indent=2))
loaded=np.load(ROOT/'results/confirm_spectral_predictions.npz');pred={k:loaded[k] for k in loaded.files};data=np.load(ROOT/'data/confirm_keys.npz');truth=np.c_[data['f'],data['g']];calibration=[]
for p10 in [.01,.05,.1]:
 for mode in ['baseline','hinge','center']:
  idx=(pred['p10']==p10)&(pred['mode']==mode);v=pred['x'][idx];c=pred['confidence'][idx];t=truth[pred['key'][idx]]
  for threshold in [.9,.99,.999]:
   selected=c>=threshold;counts=selected.sum(1);err=(selected&(v!=t)).sum(1)
   calibration.append(dict(p10=p10,mode=mode,threshold=threshold,mean_selected=float(counts.mean()),mean_errors=float(err.mean()),all_correct=int((err==0).sum()),false_rate=float(err.sum()/max(1,counts.sum())),mean_pseudo_predicted_errors=float(((1-c)*selected).sum(1).mean())))
(ROOT/'results/confirm_spectral_calibration.json').write_text(json.dumps(calibration,indent=2))
