#!/usr/bin/env python3
"""Matched global-energy baseline and alternating-order serial timing control."""
import os
os.environ['OPENBLAS_NUM_THREADS']='1';os.environ['OMP_NUM_THREADS']='1'
from pathlib import Path
import json,time
import numpy as np
from lattice_engine import *
ROOT=Path(__file__).resolve().parents[1]


def instance(keyidx,d,m):
 a=np.load(ROOT/'data/keys.npz');q=int(a['q']);alpha=float(a['alpha'])
 f=a['f'][keyidx].astype(np.int64);g=a['g'][keyidx].astype(np.int64);h=a['h'][keyidx]
 rng=np.random.default_rng(np.random.SeedSequence([20261202,keyidx,d,m]))
 U=np.sort(rng.choice(len(f),d,replace=False));I=np.sort(rng.choice(len(f),m,replace=False))
 known=f.copy();known[U]=0
 B,t,base,r=build_exact_g_instance(h,known,U,I,g[I],q=q);Br,_=reduce_basis(B)
 return f,g,h,U,I,known,Br,t,base,q,alpha


def main():
 rows=[];src=json.loads((ROOT/'results/lattice_oracle.json').read_text())['rows']
 index={(r['key_index'],r['d'],r['m'],r['pruning']):r for r in src}
 for d,m in [(12,3),(16,4)]:
  for keyidx in range(100,200):
   f,g,h,U,I,known,B,t,base,q,alpha=instance(keyidx,d,m)
   cap=float(q*alpha*alpha-np.dot(known,known)-np.dot(g[I],g[I]))
   # Parseval consequence of upper annular bounds:
   # ||f||²+||g||² <= alpha² q. Subtract known coordinate energy.
   # The unknown g-coordinate contribution is nonnegative.
   r2=min(40*d,cap)
   sol,st=enumerate_cvp(B,t,r2,base,U,h,q=q,alpha=alpha,node_limit=100000)
   st.update(key_index=keyidx,d=d,m=m,baseline='global_norm',global_norm_cap=cap,
             radius_squared=r2,norm_cap_active=bool(cap<40*d),
             nodes_equal_plain=st['nodes']==index[keyidx,d,m,False]['nodes'],
             success=bool(sol and np.array_equal(sol[0][0],f) and np.array_equal(sol[0][1],g)))
   rows.append(st)
  print('global complete',d,flush=True)
 timing=[]
 for keyidx in range(100,110):
  f,g,h,U,I,known,B,t,base,q,alpha=instance(keyidx,16,4)
  order=[False,True] if keyidx%2==0 else [True,False]
  for orderidx,prune in enumerate(order):
   sol,st=enumerate_cvp(B,t,640,base,U,h,q=q,alpha=alpha,spectral_prune=prune,node_limit=100000)
   st.update(key_index=keyidx,d=16,m=4,pruning=prune,execution_order=orderidx,
             success=bool(sol and np.array_equal(sol[0][0],f) and np.array_equal(sol[0][1],g)),
             nodes_equal_primary=st['nodes']==index[keyidx,16,4,prune]['nodes'])
   timing.append(st)
 summary=[]
 for d in [12,16]:
  rr=[r for r in rows if r['d']==d]
  summary.append(dict(d=d,trials=len(rr),successes=sum(r['success'] for r in rr),norm_cap_active=sum(r['norm_cap_active'] for r in rr),
      minimum_cap=min(r['global_norm_cap'] for r in rr),maximum_cap=max(r['global_norm_cap'] for r in rr),
      all_node_counts_identical=all(r['nodes_equal_plain'] for r in rr),total_nodes=sum(r['nodes'] for r in rr)))
 pair={p:{r['key_index']:r for r in timing if r['pruning']==p} for p in [False,True]}
 common=[k for k in pair[False] if pair[False][k]['success'] and pair[True][k]['success']]
 timing_summary=dict(keys=10,common_successes=len(common),
   plain_successes=sum(r['success'] for r in pair[False].values()),pruned_successes=sum(r['success'] for r in pair[True].values()),
   all_node_counts_identical=all(r['nodes_equal_primary'] for r in timing),
   common_time_ratio=sum(pair[False][k]['seconds'] for k in common)/sum(pair[True][k]['seconds'] for k in common),
   common_node_ratio=sum(pair[False][k]['nodes'] for k in common)/sum(pair[True][k]['nodes'] for k in common),
   all_plain_seconds=sum(r['seconds'] for r in pair[False].values()),all_pruned_seconds=sum(r['seconds'] for r in pair[True].values()))
 result=dict(global_norm_rows=rows,global_norm_summary=summary,serial_timing_rows=timing,serial_timing_summary=timing_summary)
 (ROOT/'results/lattice_controls.json').write_text(json.dumps(result,indent=2))
 print(json.dumps(dict(global_summary=summary,serial_summary=timing_summary),indent=2))
if __name__=='__main__':main()
