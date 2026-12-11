"""Fresh Falcon-512 keys -> stored-bit noise -> blind recovery -> evaluation.

The numerical decoder is frozen byte-for-byte from the prior transfer study.
Reference coefficients, seeds and error masks are not decoder inputs.
"""
from pathlib import Path
import argparse, collections, csv, hashlib, json, multiprocessing as mp
import os, platform, subprocess, sys, time
import numpy as np
from threadpoolctl import threadpool_limits
from adapters import Falcon, negacyclic
from decoder import recover

ROOT = Path(__file__).resolve().parent
RATES = [0.01, 0.05, 0.10]
P01 = 0.001

def dump(path, obj):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, indent=2) + '\n')

def sha(data):
    return hashlib.sha256(data).hexdigest()

def corrupt(raw, p10, seed):
    bits = np.unpackbits(raw, bitorder='little')
    u = np.random.default_rng(int(seed, 16)).random(len(bits))
    flip = u < np.where(bits, p10, P01)
    return np.packbits(bits ^ flip, bitorder='little'), dict(
        zeros=int((bits == 0).sum()), ones=int(bits.sum()),
        flips01=int((flip & (bits == 0)).sum()), flips10=int((flip & (bits == 1)).sum()))

def prepare(count):
    threadpool_limits(1)
    for d in ['generation', 'evaluation_only', 'inputs', 'noise_metadata', 'results']:
        (ROOT/d).mkdir(exist_ok=True)
    f = Falcon(); catalog = []; audits = []; hashes = []
    start = time.monotonic()
    for i in range(count):
        sf = ROOT/f'generation/key_{i:03}.json'
        if sf.exists():
            seeds = json.loads(sf.read_text())
        else:
            seeds = {'key_seed': os.urandom(48).hex(), 'integer_noise_seed': os.urandom(32).hex(),
                     'expanded_noise_seed': os.urandom(32).hex()}
            dump(sf, seeds)
        clean = f.snapshot(bytes.fromhex(seeds['key_seed']))
        c, h = clean['coefficients'], clean['public_h']
        det = negacyclic(c[0], c[3]) - negacyclic(c[1], c[2])
        assert det[0] == 12289 and not np.any(det[1:])
        assert not np.any((negacyclic(h, c[0]) - c[1]) % 12289)
        assert np.array_equal(f.unpack_integer(clean['integer_storage']), c[:2].astype(int) & 63)
        basis = clean['expanded_storage'][8:8+4*512*8].view(np.uint64).reshape(4, 512)
        expected = np.array([f.fft(c[1]), -f.fft(c[0]), f.fft(c[3]), -f.fft(c[2])])
        assert np.array_equal(basis, expected.view(np.uint64))
        assert np.array_equal(clean['expansion_workspace'][:2048], c.view(np.uint8).ravel())
        solved = f.solve(c[0], c[1]); assert solved is not None
        assert np.array_equal(solved[0], c)
        exp = f.expand(solved[0]); assert np.array_equal(exp[8:], clean['expanded_storage'][8:])
        flags = f.sign_check(exp, h); assert flags == 7
        keyhash = sha(clean['integer_storage'].tobytes()); hashes.append(keyhash)
        np.savez_compressed(ROOT/f'evaluation_only/key_{i:03}.npz', **clean)
        audits.append(dict(key_id=i, key_sha256=keyhash, ntru=True, public_relation=True,
                           six_bit_integer_mapping=True, four_fft_blocks_bit_exact=True,
                           expansion_workspace_integers=True, solver_four_exact=True,
                           expanded_payload_exact=True, signature_flags=flags))
        for r, p10 in enumerate(RATES):
            case = f'falcon_512_k{i:03}_r{r}_integer_fft'
            ei, ni = corrupt(clean['integer_storage'], p10, seeds['integer_noise_seed'])
            ef, nf = corrupt(clean['expanded_storage'], p10, seeds['expanded_noise_seed'])
            np.savez_compressed(ROOT/f'inputs/{case}.npz', integer_storage=ei,
                                expanded_storage=ef, public_h=h)
            dump(ROOT/f'noise_metadata/{case}.json', {'integer': ni, 'expanded': nf})
            catalog.append(dict(case=case, scheme='falcon', n=512, mode='integer_fft',
                                key_id=i, p01=P01, p10=p10))
        if (i+1) % 10 == 0: print(json.dumps({'generated': i+1, 'seconds': time.monotonic()-start}), flush=True)
    assert len(set(hashes)) == count
    dump(ROOT/'catalog.json', catalog)
    dump(ROOT/'input_audit.json', audits)
    import scipy, threadpoolctl
    dump(ROOT/'protocol.json', dict(count=count, cases=len(catalog), n=512, q=12289,
         p01=P01, p10=RATES, max_rounds=20, paired_uniform_noise_across_rates=True,
         independent_os_seed_bytes_per_key=48, seed_reuse_on_replay=True,
         observation=['noisy_encoded_secret_key', 'noisy_expanded_key', 'intact_public_h'],
         consumed=['six_bit_f_g_fields', 'primary_stored_minus_FFT_f_and_FFT_g', 'public_h'],
         excluded=['original_F_G', 'clean_coefficients', 'noise_seeds', 'error_masks', 'LDL_tree_likelihood'],
         expanded_exact_metric='binary64 payload after 8-byte alignment/header prefix',
         algorithm_sha256={str(p.relative_to(ROOT)):sha(p.read_bytes()) for p in [ROOT/'decoder.py', *sorted((ROOT/'core').glob('*.py'))]},
         source_sha256={str(p.relative_to(ROOT)):sha(p.read_bytes()) for p in sorted((ROOT/'vendor/falcon').glob('*')) if p.is_file()},
         environment=dict(python=sys.version, numpy=np.__version__, scipy=scipy.__version__,
                          threadpoolctl=threadpoolctl.__version__, platform=platform.platform(),
                          compiler=subprocess.check_output(['cc','--version'],text=True).splitlines()[0]),
         prepare_seconds=time.monotonic()-start))

class TimedSolver:
    def __init__(self, adapter): self.adapter=adapter; self.seconds=0.; self.calls=0
    def solve(self, f, g):
        t=time.monotonic(); self.calls+=1
        try: return self.adapter.solve(f,g)
        finally: self.seconds+=time.monotonic()-t

def init_worker():
    global ADAPTER
    threadpool_limits(1); ADAPTER=Falcon(); ADAPTER.get_matrix()
    def guard(event,args):
        if event == 'open' and args and isinstance(args[0],(str,bytes,os.PathLike)):
            p=Path(os.fsdecode(args[0])).resolve()
            if any(x in p.parts for x in ['evaluation_only','generation','noise_metadata']):
                raise RuntimeError('Reference/seed files are unavailable to recovery')
    sys.addaudithook(guard)

def run_case(entry):
    case=entry['case']; out=ROOT/'results'; path=out/f'{case}.json'
    if path.exists(): return {'case':case,'skipped':True}
    with np.load(ROOT/f'inputs/{case}.npz') as z:
        assert set(z.files)=={'integer_storage','expanded_storage','public_h'}
        obs={k:z[k].copy() for k in z.files}
    solver=TimedSolver(ADAPTER)
    answer=recover(obs,'falcon','integer_fft',entry['p01'],entry['p10'],ADAPTER,solver,max_rounds=20)
    key=answer.pop('key'); candidates=answer.pop('history_candidates')
    np.savez_compressed(out/f'{case}_candidates.npz',f=candidates[0],g=candidates[1])
    if key is not None: np.savez_compressed(out/f'{case}_recovered.npz',**key)
    answer.update(completion_seconds=solver.seconds,completion_calls=solver.calls)
    dump(path,{**entry,**answer})
    return {**entry,**{k:answer[k] for k in ['status','round','seconds']}}

def run_batch(workers, limit):
    Falcon() # Finish compilation before starting workers.
    catalog=json.loads((ROOT/'catalog.json').read_text())
    if limit is not None: catalog=catalog[:limit]
    start=time.monotonic(); counts=collections.Counter()
    with mp.get_context('spawn').Pool(workers,initializer=init_worker) as pool:
        for result in pool.imap_unordered(run_case,catalog):
            counts['finished']+=1; counts['skipped']+=int(result.get('skipped',False))
            if 'status' in result:counts[result['status']]+=1
            print(json.dumps(result),flush=True)
    dump(ROOT/('pilot_run.json' if limit is not None else 'batch_run.json'),
         dict(workers=workers,blas_threads_per_worker=1,wall_seconds=time.monotonic()-start,counts=dict(counts)))

def evaluate():
    from scipy.stats import beta
    f=Falcon(); rows=[]
    for e in json.loads((ROOT/'catalog.json').read_text()):
        case=e['case']; path=ROOT/f'results/{case}.json'
        if not path.exists():continue
        r=json.loads(path.read_text())
        with np.load(ROOT/f'evaluation_only/key_{e["key_id"]:03}.npz') as z:truth={k:z[k].copy() for k in z.files}
        c=truth['coefficients']; accepted=r['status']=='accepted'
        four=fg=payload=whole=sign=False
        ntru=public=False; h=truth['public_h']
        if accepted:
            with np.load(ROOT/f'results/{case}_recovered.npz') as z:
                rec=z['coefficients']; obj=z['expanded_storage']
            fg=bool(np.array_equal(rec[:2],c[:2])); four=bool(np.array_equal(rec,c))
            payload=bool(np.array_equal(obj[8:],truth['expanded_storage'][8:]))
            whole=bool(np.array_equal(obj,truth['expanded_storage']))
            det=negacyclic(rec[0],rec[3])-negacyclic(rec[1],rec[2])
            ntru=bool(det[0]==12289 and not np.any(det[1:]))
            public=bool(not np.any((negacyclic(h,rec[0])-rec[1])%12289))
            sign=f.sign_check(obj,h)==7
        init=np.array([s['mode'] for s in r['trace'][0]['states']])
        errors=int(np.count_nonzero(init!=c[:2]))
        rows.append({**e,'accepted':accepted,'exact_fg':fg,'exact_four':four,'exact_expanded_payload':payload,
                     'exact_expanded_whole':whole,'functional_verified':sign,'ntru_verified':ntru,'public_verified':public,
                     'false_accept':bool(accepted and not fg),'integer_map_errors':errors,'integer_map_exact_fg':errors==0,
                     'round':r['round'],'seconds':r['seconds'],'completion_seconds':r['completion_seconds']})
    assert len(rows)==300, f'Expected 300 complete cases, got {len(rows)}'
    summaries=[]
    for p10 in RATES:
        a=[r for r in rows if r['p10']==p10]; n=len(a); k=sum(r['exact_fg'] for r in a)
        s={'p01':P01,'p10':p10,'completed':n,'distinct_keys':len({r['key_id'] for r in a})}
        for name in ['accepted','exact_fg','exact_four','exact_expanded_payload','exact_expanded_whole','functional_verified',
                     'false_accept','integer_map_exact_fg']:s[name]=sum(r[name] for r in a)
        s.update(unresolved=n-s['accepted'],mean_round=float(np.mean([r['round'] for r in a])),
                 max_round=max(r['round'] for r in a),median_round=float(np.median([r['round'] for r in a])),
                 mean_seconds=float(np.mean([r['seconds'] for r in a])),
                 mean_completion_seconds=float(np.mean([r['completion_seconds'] for r in a])),
                 integer_map_mean_errors=float(np.mean([r['integer_map_errors'] for r in a])),
                 exact_fg_95pct_CP=[float(beta.ppf(.025,k,n-k+1)) if k else 0.,float(beta.ppf(.975,k+1,n-k)) if k<n else 1.],
                 failures=[r['case'] for r in a if not r['exact_fg']])
        summaries.append(s)
    dump(ROOT/'evaluation.json',rows); dump(ROOT/'summary.json',summaries)
    with (ROOT/'per_case.csv').open('w',newline='') as stream:
        w=csv.DictWriter(stream,fieldnames=list(rows[0]));w.writeheader();w.writerows(rows)
    print(json.dumps(summaries,indent=2))

def replay():
    f=Falcon(); checks=[]
    for i in [0,49,99]:
        seeds=json.loads((ROOT/f'generation/key_{i:03}.json').read_text())
        actual=f.snapshot(bytes.fromhex(seeds['key_seed']))
        with np.load(ROOT/f'evaluation_only/key_{i:03}.npz') as z:
            for name in ['coefficients','integer_storage','expanded_storage','public_h','encoded_public_key']:
                assert np.array_equal(actual[name],z[name]),(i,name)
        for ri,p10 in enumerate(RATES):
            with np.load(ROOT/f'inputs/falcon_512_k{i:03}_r{ri}_integer_fft.npz') as z:
                for name,sn in [('integer_storage','integer_noise_seed'),('expanded_storage','expanded_noise_seed')]:
                    assert np.array_equal(corrupt(actual[name],p10,seeds[sn])[0],z[name]),(i,ri,name)
        checks.append({'key_id':i,'key_and_three_observations_exact':True})
    dump(ROOT/'seed_replay_check.json',checks);print(json.dumps(checks))

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('stage',choices=['prepare','recover','evaluate','replay'])
    p.add_argument('--count',type=int,default=100);p.add_argument('--workers',type=int,default=4)
    p.add_argument('--limit',type=int);a=p.parse_args()
    if a.stage=='prepare':prepare(a.count)
    elif a.stage=='recover':run_batch(a.workers,a.limit)
    elif a.stage=='evaluate':evaluate()
    else:replay()
