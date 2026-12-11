#!/usr/bin/env python3
"""Independent scoring of exported confirmation predictions with fixed stable ties.

This does not modify predictions or tune any parameter. It harmonizes the exact
same hint-set tie rule with downstream public-syndrome correction.
"""
from pathlib import Path
import json
import numpy as np
from hints import complete_from_hints,negacyclic_matrix
ROOT=Path(__file__).resolve().parents[1]
loaded=np.load(ROOT/'results/confirm_spectral_predictions.npz');a={k:loaded[k] for k in loaded.files};z=np.load(ROOT/'data/confirm_keys.npz');truth=np.concatenate([z['f'],z['g']],axis=1)
report=json.loads((ROOT/'results/confirm_spectral_raw.json').read_text());rows=report['test'];lookup={(r['key'],r['p10'],r['mode']):r for r in rows}
for j in range(len(a['x'])):
 i=int(a['key'][j]);p10=float(a['p10'][j]);mode=str(a['mode'][j]);r=lookup[(i,p10,mode)];x=a['x'][j].astype(np.int64);c=a['confidence'][j];H=negacyclic_matrix(z['h'][i],12289)
 assert r['errors']==np.count_nonzero(x!=truth[i])
 for count in [520,600]:
  known=np.zeros(1024,dtype=bool);known[np.argsort(-c,kind='stable')[:count]]=True
  r['top%d_hint_errors'%count]=int(np.count_nonzero(x[known]!=truth[i,known]))
  comp=complete_from_hints(z['h'][i],known,x,matrix=H)
  r['top%d_completion_status'%count]=comp['status']
  r['top%d_exact_recovery'%count]=bool(comp['candidate'] is not None and np.array_equal(comp['candidate'],truth[i]))
report['protocol']['tie_break']='stable index order'
(ROOT/'results/confirm_spectral_raw.json').write_text(json.dumps(report,indent=2))
(ROOT/'results/confirm_spectral_protocol.json').write_text(json.dumps(report['protocol'],indent=2))
summary=[]
for p10 in [.01,.05,.1]:
 for name in ['baseline','hinge','center']:
  rr=[r for r in rows if r['p10']==p10 and r['mode']==name]
  rec=dict(p10=p10,mode=name,weight=rr[0]['weight'],count=len(rr),mean_errors=float(np.mean([r['errors'] for r in rr])),exact=sum(r['exact'] for r in rr),public_valid=sum(r['public_valid'] for r in rr),mean_violations=float(np.mean([r['violations'] for r in rr])),mean_seconds=float(np.mean([r['seconds'] for r in rr])))
  for count in [520,600]:
   rec['mean_top%d_hint_errors'%count]=float(np.mean([r['top%d_hint_errors'%count] for r in rr]))
   rec['top%d_all_correct'%count]=sum(r['top%d_hint_errors'%count]==0 for r in rr)
   rec['top%d_at_most_two_errors'%count]=sum(r['top%d_hint_errors'%count]<=2 for r in rr)
   rec['top%d_exact_recovery'%count]=sum(r['top%d_exact_recovery'%count] for r in rr)
  summary.append(rec)
old=json.loads((ROOT/'results/confirm_spectral_summary.json').read_text());old['summary']=summary
(ROOT/'results/confirm_spectral_summary.json').write_text(json.dumps(old,indent=2))
print(json.dumps(summary,indent=2))
