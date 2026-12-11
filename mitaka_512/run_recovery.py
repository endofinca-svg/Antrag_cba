"""Blind recovery: process inputs only, then write outputs before evaluation."""
from pathlib import Path
import argparse
import concurrent.futures as futures
import json
import sys
import time
import numpy as np
from threadpoolctl import threadpool_limits
from fresh_adapter import FreshMitaka
from sage_completion import SageCompletion
from decoder import recover

ROOT=Path(__file__).resolve().parent
ADAPTER=None

def initialize():
    global ADAPTER
    threadpool_limits(limits=1)
    ADAPTER=FreshMitaka();ADAPTER.get_matrix()
    def guard(event,args):
        if event=='open' and args and isinstance(args[0],(str,bytes)):
            path=str(Path(args[0]).resolve())
            if any('/'+d+'/' in path for d in ['generation','evaluation_only','c_keys','noise_metadata']):
                raise RuntimeError('Decoder cannot access reference data or noise seeds')
    sys.addaudithook(guard)

def run_key(entries):
    pending=[e for e in entries if not (ROOT/'results'/f"{e['case']}.json").exists()]
    if not pending:return []
    started=time.monotonic()
    solver=SageCompletion()
    startup=time.monotonic()-started
    rows=[]
    try:
        for entry in pending:
            path=ROOT/'results'/f"{entry['case']}.json"
            with np.load(ROOT/'inputs'/f"{entry['case']}.npz",allow_pickle=False) as z:
                assert set(z.files)=={'integer_storage','expanded_storage','public_h'}
                observation={k:z[k].copy() for k in z.files}
            before=len(solver.calls)
            answer=recover(observation,'mitaka','integer_fft',entry['p01'],entry['p10'],
                           ADAPTER,solver,max_rounds=20)
            key=answer.pop('key');candidates=answer.pop('history_candidates')
            np.savez_compressed(ROOT/'results'/f"{entry['case']}_candidates.npz",f=candidates[0],g=candidates[1])
            if key is not None:
                np.savez_compressed(ROOT/'results'/f"{entry['case']}_recovered.npz",**key)
            calls=solver.calls[before:]
            result={**entry,**answer,'completion_backend':'authors Sage computeFG',
                    'completion_calls':calls,'completion_seconds':sum(c['seconds'] for c in calls),
                    'completion_service_startup_seconds':startup,
                    'reference_access_denied':True}
            tmp=path.with_suffix('.json.tmp');tmp.write_text(json.dumps(result,indent=2));tmp.replace(path)
            row={k:result[k] for k in ['case','status','round','seconds','completion_seconds']}
            rows.append(row);print(json.dumps(row),flush=True)
    finally:solver.close()
    return rows

def main():
    p=argparse.ArgumentParser();p.add_argument('--workers',type=int,default=4)
    p.add_argument('--first',type=int,default=100)
    args=p.parse_args()
    (ROOT/'results').mkdir(exist_ok=True)
    catalog=json.loads((ROOT/'catalog.json').read_text())
    catalog=[x for x in catalog if x['sample']<args.first]
    groups={i:[x for x in catalog if x['sample']==i] for i in sorted({x['sample'] for x in catalog})}
    start=time.monotonic()
    with futures.ProcessPoolExecutor(max_workers=args.workers,initializer=initialize) as pool:
        jobs={pool.submit(run_key,g):i for i,g in groups.items()}
        for job in futures.as_completed(jobs):
            job.result()
    print(json.dumps({'run_complete':True,'cases_in_catalog':len(catalog),
                      'wall_seconds':time.monotonic()-start,'workers':args.workers}),flush=True)

if __name__=='__main__':main()
