#!/usr/bin/env python3
"""Quick validation; optional compiler-dependent full-key reconstruction check."""
from pathlib import Path
import argparse, json, os, subprocess, sys, time

ROOT=Path(__file__).resolve().parent

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--with-rebuild',action='store_true',
                   help='Also compile upstream code, rebuild 100 signing keys, and sign/verify.')
    p.add_argument('--with-small-experiments',action='store_true',
                   help='Add two-key non-oracle byte-hint and conditional lattice smoke runs.')
    a=p.parse_args()
    env=os.environ.copy()
    env.update(OPENBLAS_NUM_THREADS='1',OMP_NUM_THREADS='1',MKL_NUM_THREADS='1',
               NUMBA_NUM_THREADS='2',PYTHONPATH=str(ROOT/'src'))
    commands=[
        [sys.executable,'src/verify_keys.py'],
        [sys.executable,'-m','unittest','discover','-s','src','-p','test_*.py','-v'],
        [sys.executable,'src/test_float_codec.py'],
    ]
    if a.with_small_experiments:
        commands.extend([
          [sys.executable,'-c',
           "from run_hint_experiments import evaluate; "
           "evaluate('data/keys.npz','results/smoke/hints',test_count=2,"
           "rates=(.01,),thresholds=(.9,.99),completion=True)"],
          [sys.executable,'-c',
           "from run_hint_correction import run; "
           "run('data/keys.npz','results/smoke/correction',test_count=2,"
           "configurations=((.001,.00001),),alternative_counts=(4,))"],
          [sys.executable,'src/run_lattice_experiments.py','--keys','2','--start','200',
           '--configs','8:2','--workers','1','--out','smoke_lattice'],
        ])
    if a.with_rebuild:
        commands.append([sys.executable,'src/rebuild_basis.py'])
    records=[]
    for command in commands:
        print('\nRunning: '+' '.join(command),flush=True)
        t=time.perf_counter()
        result=subprocess.run(command,cwd=ROOT,env=env)
        records.append({'command':command,'returncode':result.returncode,
                        'elapsed_seconds':time.perf_counter()-t})
        if result.returncode:
            print('FAILED; remaining smoke checks were not run.',file=sys.stderr)
            return result.returncode
    folder=ROOT/'results/smoke';folder.mkdir(parents=True,exist_ok=True)
    (folder/'smoke_status.json').write_text(json.dumps(records,indent=2)+'\n')
    print('\nAll selected smoke checks passed.',flush=True)
    return 0
if __name__=='__main__':
    raise SystemExit(main())
