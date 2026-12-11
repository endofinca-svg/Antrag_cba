#!/usr/bin/env python3
"""Replay already selected settings and export predictions for downstream repair."""
from pathlib import Path
import json
import numpy as np
from spectral_repair import repair
from hints import noise_bytes, prior_from_training, posterior_table
ROOT=Path(__file__).resolve().parents[1]
data=np.load(ROOT/'data/keys.npz'); truths=np.concatenate([data['f'],data['g']],axis=1)
report=json.loads((ROOT/'results/spectral_raw.json').read_text())
prior=prior_from_training(truths[:100]); records=[];xs=[];cs=[];ys=[]
for p10 in [.01,.05,.1]:
    table=posterior_table(prior,p10,.001)
    settings=[dict(mode='baseline',weight=0.)]+[s for s in report['selected'] if s['p10']==p10]
    for i in range(100,200):
        y=noise_bytes(truths[i],p10,.001,np.random.default_rng(9921000+int(p10*1e6)+i))
        for setting in settings:
            mode=0 if setting['mode'] in ['baseline','hinge'] else 1
            out=repair(y,table,weight=setting['weight'],mode=mode)
            records.append((i,p10,.001,setting['mode'],setting['weight']))
            xs.append(out['x']);cs.append(out['confidence']);ys.append(y)
np.savez_compressed(ROOT/'results/spectral_predictions.npz',x=np.asarray(xs,dtype=np.int8),confidence=np.array(cs),observations=np.array(ys),key=np.array([r[0] for r in records]),p10=np.array([r[1] for r in records]),p01=np.array([r[2] for r in records]),mode=np.array([r[3] for r in records]),weight=np.array([r[4] for r in records]))
print('Wrote',len(records),'predictions')
