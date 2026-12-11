"""Generate independent keys with the authors' Sage code and sampler.

Run with the installed Sage Python. No NumPy reimplementation of keygen is used.
Only scheme-valid integral keys with invertible f for the C convention are kept.
Every rejected output and the independent per-key seed are recorded.
"""
from pathlib import Path
import argparse
import concurrent.futures as futures
import hashlib
import json
import os
import time

ROOT = Path(__file__).resolve().parent
SOURCE = ROOT/'vendor/mitaka/utility_scripts/keygen_serial.sage'
NS = None

def initialize():
    global NS
    import sage.all as sa
    from sage.repl.preparse import preparse
    ns = dict(sa.__dict__)
    code = SOURCE.read_text()
    # Python string-identity comparison is implementation dependent. Equality
    # preserves the intended qf branch without changing candidate selection.
    compatible = code.replace("alg is 'qf'", "alg == 'qf'")
    exec(compile(preparse(compatible), str(SOURCE), 'exec'), ns)
    sa.pari.allocatemem(256*1024*1024, silent=True)
    NS = ns

def one_key(key_id):
    import sage.all as sa
    from sage.version import version
    output = ROOT/'generation'/f'key_{key_id:03d}.json'
    seedpath = ROOT/'generation'/f'seed_{key_id:03d}.txt'
    seed = seedpath.read_text().strip()
    sa.set_random_seed(int(seed,16))
    q, n = 12289, 512
    R = sa.PolynomialRing(sa.GF(q), 'X')
    modulus = R.gen()**n+1
    start = time.monotonic()
    rejected = []
    attempts = 0
    while True:
        attempts += 1
        attempt_start = time.monotonic()
        try:
            f,g,F,G = NS['keygen'](sigratio=1.17,m=16,ng=256,thr=2.04,
                                   verbose=False,early=False,alg='qf')
            arrays = [a.list()+[sa.ZZ(0)]*(n-len(a.list())) for a in [f,g,F,G]]
            if any(sa.QQ(x).denominator()!=1 for a in arrays for x in a):
                rejected.append({'attempt':attempts,'reason':'nonintegral_basis',
                                 'seconds':time.monotonic()-attempt_start})
                continue
            arrays = [[int(x) for x in a] for a in arrays]
            try:
                inv = R(arrays[0]).inverse_mod(modulus)
            except (ZeroDivisionError, ValueError, ArithmeticError) as e:
                rejected.append({'attempt':attempts,'reason':'f_not_invertible_mod_q',
                                 'exception':type(e).__name__,'seconds':time.monotonic()-attempt_start})
                continue
            public = ((R(arrays[1])*inv)%modulus).list()
            public = [int(x) for x in public]+[0]*(n-len(public))
            assert f*G-g*F == q
            assert ((R(arrays[0])*R(public)-R(arrays[1]))%modulus).is_zero()
            quality = float(NS['qual'](f,g))
            assert quality <= 2.04+1e-10
            break
        except (ZeroDivisionError, ArithmeticError) as e:
            rejected.append({'attempt':attempts,'reason':'arithmetic_failure',
                             'exception':repr(e),'seconds':time.monotonic()-attempt_start})
    result = dict(key_id=key_id,n=n,q=q,seed_hex=seed,sage_version=version,
                  source_sha256=hashlib.sha256(SOURCE.read_bytes()).hexdigest(),
                  settings={'sigratio':1.17,'m':16,'ng':256,'thr':2.04,'early':False,'alg':'qf'},
                  compatibility_patch="alg is 'qf' -> alg == 'qf'",
                  coefficients=arrays,public_h=public,quality=quality,
                  coefficient_max_abs=[max(map(abs,a)) for a in arrays],
                  outer_attempts=attempts,rejected_outputs=rejected,
                  exact_ntru_check=True,public_key_check=True,
                  generation_seconds=time.monotonic()-start)
    temporary = output.with_suffix('.json.tmp')
    temporary.write_text(json.dumps(result,separators=(',',':')))
    temporary.replace(output)
    return {k:result[k] for k in ['key_id','quality','coefficient_max_abs','outer_attempts','generation_seconds']}

def main():
    p=argparse.ArgumentParser()
    p.add_argument('--count',type=int,default=100)
    p.add_argument('--workers',type=int,default=4)
    p.add_argument('--start',type=int,default=0)
    args=p.parse_args()
    (ROOT/'generation').mkdir(exist_ok=True)
    pending=[]
    for i in range(args.start,args.start+args.count):
        seed=ROOT/'generation'/f'seed_{i:03d}.txt'
        if not seed.exists(): seed.write_text(os.urandom(32).hex()+'\n')
        if not (ROOT/'generation'/f'key_{i:03d}.json').exists():pending.append(i)
    with futures.ProcessPoolExecutor(max_workers=args.workers,initializer=initialize) as pool:
        jobs={pool.submit(one_key,i):i for i in pending}
        for job in futures.as_completed(jobs):
            try:result=job.result()
            except BaseException as e:
                print(json.dumps({'key_id':jobs[job],'error':repr(e)}),flush=True)
                raise
            print(json.dumps(result),flush=True)

if __name__=='__main__':main()
