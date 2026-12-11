"""Replay in a fresh output directory, preserving the published observations/results."""
from pathlib import Path
import argparse,json,os,shutil,subprocess,sys
import numpy as np
ROOT=Path(__file__).resolve().parent

def run(command,cwd,log):
    env=dict(os.environ,OPENBLAS_NUM_THREADS='1',OMP_NUM_THREADS='1')
    print('Running:', ' '.join(map(str,command)),flush=True)
    with log.open('w') as f:
        p=subprocess.run(list(map(str,command)),cwd=cwd,env=env,stdout=f,stderr=subprocess.STDOUT)
    if p.returncode:raise RuntimeError(f'Failed: {log}\n'+log.read_text()[-4000:])

def compare(scheme,original,replay,count):
    checks=[]
    if scheme=='antrag':
        old=json.loads((original/'structure_main_results.json').read_text())['samples']
        new=json.loads((replay/'replayed_main_results.json').read_text())['samples']
        old={(r['key'],r['setting']):r for r in old}
        for r in new:
            o=old[(r['key'],r['setting'])]
            for m in ['joint64','joint48','copies','beta','public','structure']:
                k='coefficient_estimate' if m in ['public','structure'] else 'fg_estimate'
                assert r['methods'][m][k]==o['methods'][m][k],(r['key'],r['setting'],m)
            checks.append({'key':r['key'],'setting':r['setting'],'six_methods_same_output':True})
    else:
        cat=json.loads((original/'catalog.json').read_text())
        cat=[r for r in cat if r.get('sample',r.get('key_id'))<count]
        for r in cat:
            name=r['case'];old=json.loads((original/'results'/f'{name}.json').read_text())
            new=json.loads((replay/'results'/f'{name}.json').read_text())
            assert new['status']==old['status']
            if new['status']=='accepted':
                with np.load(original/'results'/f'{name}_recovered.npz') as a,np.load(replay/'results'/f'{name}_recovered.npz') as b:
                    for field in ['coefficients','expanded_storage']:assert np.array_equal(a[field],b[field]),(name,field)
            checks.append({'case':name,'status_and_output_exact':True,'old_round':old['round'],'new_round':new['round']})
    (replay/'replay_comparison.json').write_text(json.dumps(checks,indent=2)+'\n')
    print(json.dumps({'scheme':scheme,'cases':len(checks),'outputs_identical':True,'directory':str(replay)}))

def main():
    p=argparse.ArgumentParser();p.add_argument('--scheme',choices=['falcon','mitaka','antrag'],required=True)
    p.add_argument('--output',type=Path,required=True,help='New directory; must not already exist')
    p.add_argument('--smoke',action='store_true',help='One key at all three rates')
    p.add_argument('--workers',type=int,default=4)
    p.add_argument('--regenerate-keys',action='store_true',help='Regenerate the saved key cohort from its recorded seeds before recovery')
    p.add_argument('--sage-runtime',type=Path,help='Existing directory containing bin/micromamba and sage/')
    a=p.parse_args();out=a.output.resolve();src=ROOT/f'{a.scheme}_512'
    if out.exists():p.error('Choose a new output directory to preserve existing records')
    runtime=(a.sage_runtime or src/'runtime').resolve()
    if a.scheme=='mitaka' and not (runtime/'bin/micromamba').exists():
        p.error('Install Sage following mitaka_512/README.md, or pass --sage-runtime; existing results remain readable without Sage.')
    shutil.copytree(src,out,ignore=shutil.ignore_patterns('runtime','build','__pycache__','*.so'))
    n=1 if a.smoke else 100
    if a.scheme in ['mitaka','falcon']:
        shutil.rmtree(out/'results');(out/'results').mkdir()
    py=sys.executable
    if a.regenerate_keys:
        if a.scheme=='falcon':
            run([py,'batch.py','prepare','--count',100],out,out/'replay_keygen.log')
        elif a.scheme=='antrag':
            run([py,'generate.py','--keys',120,'--reuse-seeds'],out/'key_generation',out/'replay_keygen.log')
            with np.load(out/'key_generation/real_keys.npz') as a0,np.load(src/'data/real_keys.npz') as b0:
                for field in ['coefficients','caches','public_hint']:assert np.array_equal(a0[field],b0[field]),field
            shutil.copy2(out/'key_generation/real_keys.npz',out/'data/real_keys.npz')
        else:
            (out/'runtime').symlink_to(runtime,target_is_directory=True)
            for f in (out/'generation').glob('key_*.json'):f.unlink()
            run([runtime/'bin/micromamba','run','-p',runtime/'sage','python','keygen_batch.py',
                 '--count',100,'--workers',a.workers],out,out/'replay_keygen.log')
            run([py,'prepare_new_inputs.py','--count',100],out,out/'replay_inputs.log')
    if a.scheme=='falcon':
        command=[py,'batch.py','recover','--workers',a.workers]
        if a.smoke:command+=['--limit',3]
        run(command,out,out/'replay.log')
        if not a.smoke:run([py,'batch.py','evaluate'],out,out/'replay_evaluate.log')
    elif a.scheme=='mitaka':
        if not (out/'runtime').exists():(out/'runtime').symlink_to(runtime,target_is_directory=True)
        # Build before starting processes; avoid concurrent writes to build products.
        run([py,'-c','from fresh_adapter import FreshMitaka; FreshMitaka()'],out,out/'replay_build.log')
        run([py,'run_recovery.py','--first',n,'--workers',a.workers],out,out/'replay.log')
        run([py,'evaluate_batch.py','--expected',n*3],out,out/'replay_evaluate.log')
    else:
        run([py,'build_bridge.py','--mode','native'],out,out/'replay_build.log')
        run([py,'run_structure.py','--keys',n,'--start-key',20,'--scenario','native_iid',
             '--workers',a.workers,'--prefix','replayed_main'],out,out/'replay.log')
        run([py,'sign_check.py','--results','replayed_main_results.json','--output','replayed_sign_check.json'],out,out/'replay_sign.log')
    compare(a.scheme,src,out,n)
if __name__=='__main__':main()
