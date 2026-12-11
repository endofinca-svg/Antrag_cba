#!/usr/bin/env python3
"""Paired, explicitly oracle-hint conditional benchmarks on genuine ANT-RAG keys."""
import os
os.environ.setdefault('OPENBLAS_NUM_THREADS','1')
os.environ.setdefault('OMP_NUM_THREADS','1')
import argparse,json,time,csv
from pathlib import Path
from concurrent.futures import ProcessPoolExecutor,as_completed
import numpy as np
from lattice_engine import *
ROOT=Path(__file__).resolve().parents[1]
CONFIGS=[(8,2),(12,3),(16,4),(24,7),(32,10),(48,16)]


def task(spec):
    keyidx,d,m,limit,radiusfactor=spec
    a=np.load(ROOT/'data/keys.npz');q=int(a['q']);alpha=float(a['alpha'])
    f=a['f'][keyidx].astype(np.int64);g=a['g'][keyidx].astype(np.int64);h=a['h'][keyidx]
    rng=np.random.default_rng(np.random.SeedSequence([20261202,keyidx,d,m]))
    U=np.sort(rng.choice(len(f),d,replace=False));I=np.sort(rng.choice(len(f),m,replace=False))
    known=f.copy();known[U]=0
    B,t,base,r=build_exact_g_instance(h,known,U,I,g[I],q=q)
    Br,lllsec=reduce_basis(B);v=babai(Br,t)
    babai_ok=bool(np.array_equal(v+base[U],f[U]))
    R2=radiusfactor*d
    out=[]
    for pruning in [False,True]:
        sol,st=enumerate_cvp(Br,t,R2,base,U,h,q=q,alpha=alpha,
                             spectral_prune=pruning,node_limit=limit)
        st.update(key_index=keyidx,d=d,m=m,rank=r,pruning=pruning,
                  exact_f_hints=len(f)-d,exact_g_hints=m,
                  radius_squared=R2,true_inside_radius=bool(np.dot(f[U],f[U])<=R2),
                  true_radius_squared=int(np.dot(f[U],f[U])),babai_success=babai_ok,
                  lll_seconds=lllsec,
                  success=bool(len(sol)>0 and np.array_equal(sol[0][0],f) and np.array_equal(sol[0][1],g)),
                  unknown_indices=U.tolist(),g_hint_indices=I.tolist(),
                  hint_model='oracle_conditional_not_end_to_end')
        out.append(st)
    return out


def summarize(rows):
    ans=[]
    for d,m in sorted(set((r['d'],r['m']) for r in rows)):
        group=[r for r in rows if r['d']==d and r['m']==m]
        both={False:{r['key_index']:r for r in group if not r['pruning']},
              True:{r['key_index']:r for r in group if r['pruning']}}
        common=[k for k in both[False] if both[False][k]['success'] and both[True][k]['success']]
        for p in [False,True]:
            rr=list(both[p].values())
            ans.append(dict(d=d,m=m,pruning=p,trials=len(rr),successes=sum(r['success'] for r in rr),
              radius_covered=sum(r['true_inside_radius'] for r in rr),
              babai_successes=sum(r['babai_success'] for r in rr),
              budget_exceeded=sum(r['node_limit'] for r in rr),
              median_nodes=float(np.median([r['nodes'] for r in rr])),
              mean_nodes=float(np.mean([r['nodes'] for r in rr])),
              total_nodes=sum(r['nodes'] for r in rr),
              median_seconds=float(np.median([r['seconds'] for r in rr])),
              total_seconds=sum(r['seconds'] for r in rr),
              spectral_cuts=sum(r['spectral_cuts'] for r in rr),
              common_successes=len(common),
              paired_common_node_ratio=(sum(both[False][k]['nodes'] for k in common)/max(1,sum(both[True][k]['nodes'] for k in common))),
              paired_common_time_ratio=(sum(both[False][k]['seconds'] for k in common)/max(1e-12,sum(both[True][k]['seconds'] for k in common))),
              total_lll_seconds=sum(r['lll_seconds'] for r in rr)))
    return ans


def main():
    p=argparse.ArgumentParser();p.add_argument('--keys',type=int,default=100);p.add_argument('--start',type=int,default=100)
    p.add_argument('--node-limit',type=int,default=100000);p.add_argument('--workers',type=int,default=4)
    p.add_argument('--radius-factor',type=float,default=40);p.add_argument('--configs',default='8:2,12:3,16:4,24:7,32:10,48:16')
    p.add_argument('--out',default='lattice_oracle');args=p.parse_args()
    configs=[tuple(map(int,x.split(':'))) for x in args.configs.split(',')]
    specs=[(k,d,m,args.node_limit,args.radius_factor) for d,m in configs for k in range(args.start,args.start+args.keys)]
    rows=[];out=ROOT/'results';out.mkdir(exist_ok=True)
    progress=out/(args.out+'.jsonl');st=time.perf_counter()
    with progress.open('w') as fh,ProcessPoolExecutor(max_workers=args.workers) as pool:
        jobs=[pool.submit(task,x) for x in specs]
        for i,j in enumerate(as_completed(jobs)):
            for row in j.result():
                rows.append(row);fh.write(json.dumps(row)+'\n')
            fh.flush()
            if (i+1)%10==0: print(f'{i+1}/{len(jobs)} pairs, {time.perf_counter()-st:.1f}s',flush=True)
    rows.sort(key=lambda r:(r['d'],r['m'],r['key_index'],r['pruning']))
    (out/(args.out+'.json')).write_text(json.dumps(dict(config=vars(args),wall_seconds=time.perf_counter()-st,rows=rows,summary=summarize(rows)),indent=2))
    summary=summarize(rows)
    with (out/(args.out+'_summary.csv')).open('w') as fh:
        w=csv.DictWriter(fh,fieldnames=list(summary[0]));w.writeheader();w.writerows(summary)
    print(json.dumps(summary,indent=2),flush=True)
if __name__=='__main__':main()
