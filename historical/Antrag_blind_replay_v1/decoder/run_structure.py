"""Paired, observation-only structural recovery experiments on generated keys."""
import argparse
from concurrent.futures import ProcessPoolExecutor, as_completed
import hashlib
import json
from pathlib import Path
import time

import numpy as np
from threadpoolctl import threadpool_limits

from experiment import Transform
from iterative import recover_iterative
from structured_decoder import recover_structured, structured_score
from full_key import FullKey
from channel_models import corrupt_key, audit_channel, OFFSETS, encode_key
from algebraic_completion import PublicCompletion, unique_candidates, select_completion, negacyclic, Q

ROOT=Path(__file__).resolve().parent
SETTINGS=[(.001,.01),(.001,.05),(.001,.1)]
SCENARIOS={'native_iid':('native','independent'), 'native_lines':('native','cacheline'),
           'numpy_iid':('numpy','independent'), 'numpy_lines':('numpy','cacheline')}


def initialize():
    global TRANSFORM, BRIDGE, NUMPY_BRIDGE, DATA, LIMIT
    LIMIT=threadpool_limits(limits=1)
    TRANSFORM=Transform();BRIDGE=FullKey('native');NUMPY_BRIDGE=FullKey('numpy')
    DATA=np.load(ROOT/'data/real_keys.npz')
    assert BRIDGE.object_size==59392 and BRIDGE.offsets==OFFSETS


def observations(cache,poly):
    return {'base':cache[poly], 'copy':cache[4+poly],
            'beta2':cache[11 if poly==0 else 10], 'beta_scale':12289 if poly==0 else -12289}


def decode_all(obs_i, obs_cache, h, p01,p10, channel):
    """All decoding inputs are noisy observations, public h, and model parameters."""
    start=time.monotonic()
    results={'joint64':[],'joint48':[],'copies':[],'beta':[]}
    raw_results={'base':[],'copies':[],'beta':[]}
    for poly in range(2):
        view=observations(obs_cache,poly)
        baseline=recover_iterative(obs_i[poly],view['base'],p01,p10,TRANSFORM,max_iter=20,top_bits=6)
        raw_results['base'].append(baseline)
        results['joint64'].append(baseline['candidate'])
        scores=[structured_score(c,obs_i[poly],view,p01,p10,TRANSFORM,mode='single',prefix_bits=48)
                for c in baseline['candidates']]
        results['joint48'].append(baseline['candidates'][int(np.argmax(scores))])
        for method,mode in [('copies','duplicate'),('beta','beta')]:
            result=recover_structured(obs_i[poly],view,p01,p10,TRANSFORM,mode=mode,
                                      max_iter=20,top_bits=6,prefix_bits=48)
            raw_results[method].append(result);results[method].append(result['candidate'])
    completion=PublicCompletion(h)
    pairs_base,checks_base=completion.pairs(raw_results['base'][0]['candidates'],
                                          raw_results['base'][1]['candidates'],TRANSFORM)
    public,public_stats=select_completion(pairs_base,obs_i,obs_cache,p01,p10,
                                          TRANSFORM,BRIDGE,model=channel,full_cache=False)
    candidates=[unique_candidates([raw_results[k][i] for k in ['base','copies','beta']]) for i in range(2)]
    pairs_all,checks_all=completion.pairs(candidates[0],candidates[1],TRANSFORM)
    full,full_stats=select_completion(pairs_all,obs_i,obs_cache,p01,p10,
                                      TRANSFORM,BRIDGE,model=channel,full_cache=True)
    return {'estimates':{k:np.asarray(v,dtype=np.int8) for k,v in results.items()},
            'raw_results':raw_results,'public':public,'structure':full,
            'completion_diagnostics':{'public':{**checks_base,**public_stats},
                                      'structure':{**checks_all,**full_stats}},
            'seconds':time.monotonic()-start}


def evaluate(task):
    key,setting,scenario,seed=task
    producer,channel=SCENARIOS[scenario];p01,p10=SETTINGS[setting]
    truth=DATA['coefficients'][key]
    # Alternate producer uses the same integer basis but independent FFT math.
    clean_cache=DATA['caches'][key] if producer=='native' else NUMPY_BRIDGE.expand(truth)['caches']
    obs_i,obs_cache=corrupt_key(truth,clean_cache,p01,p10,[seed,key],model=channel,rho=.5)
    inferred=decode_all(obs_i,obs_cache,DATA['public_hint'][key],p01,p10,channel)
    # All access to truth below this line is post-decoding measurement.
    methods={}
    for name,estimate in inferred['estimates'].items():
        errors=np.count_nonzero(estimate!=truth[:2],axis=1).tolist()
        methods[name]={'fg_errors':errors,'fg_exact':sum(errors)==0,'fg_estimate':estimate.tolist()}
    for name in ['public','structure']:
        recovered=inferred[name]
        if recovered is None:
            methods[name]={'accepted':False,'fg_exact':False,'four_exact':False,
                           'object_exact':False,'usable':False,'coefficient_estimate':None}
            continue
        a=recovered['coefficients'];c=recovered['caches']
        integer_errors=np.count_nonzero(a!=truth,axis=1).tolist()
        determinant=negacyclic(a[0],a[3])-negacyclic(a[1],a[2])
        ntru=bool(determinant[0]==Q and np.count_nonzero(determinant[1:])==0)
        h=DATA['public_hint'][key]
        public_ok=bool(np.all((negacyclic(h,a[0])-a[1])%Q==0) and
                       np.all((negacyclic(h,a[2])-a[3])%Q==0))
        cache_diff=np.count_nonzero(c.view(np.uint64)!=clean_cache.view(np.uint64),axis=1).tolist()
        methods[name]={'accepted':True,'fg_exact':sum(integer_errors[:2])==0,
                       'four_exact':sum(integer_errors)==0,'integer_errors':integer_errors,
                       'object_exact':sum(integer_errors)==0 and sum(cache_diff)==0,
                       'usable':ntru and public_ok and bool(np.all(np.isfinite(c))),
                       'changed_cache_words':cache_diff,'coefficient_estimate':a.tolist()}
    diagnostic={}
    for name,rows in inferred['raw_results'].items():
        diagnostic[name]=[{'iterations':len(r['history']),'seconds':r['seconds'],
                          'last_status':r['history'][-1]['status'] if r['history'] else None,
                          'candidate_count':len(r['candidates']),
                          'candidate_min_errors_posthoc':min(int(np.count_nonzero(c!=truth[i])) for c in r['candidates'])}
                         for i,r in enumerate(rows)]
    return {'key':key,'setting':setting,'scenario':scenario,'producer':producer,'channel':channel,
            'p01':p01,'p10':p10,'methods':methods,'diagnostic':diagnostic,
            'completion':inferred['completion_diagnostics'],'seconds':inferred['seconds'],
            'noise':audit_channel(truth,clean_cache,obs_i,obs_cache)}


def summarize(rows):
    output=[]
    for scenario in SCENARIOS:
        for setting,(p01,p10) in enumerate(SETTINGS):
            subset=[r for r in rows if r['scenario']==scenario and r['setting']==setting]
            if not subset:continue
            methods={}
            for method in subset[0]['methods']:
                samples=[r['methods'][method] for r in subset]
                d={'fg_exact':sum(r['fg_exact'] for r in samples)}
                if method in ['public','structure']:
                    for field in ['accepted','four_exact','object_exact','usable']:
                        d[field]=sum(r[field] for r in samples)
                    d['wrong_accepted']=sum(r['accepted'] and not r['four_exact'] for r in samples)
                else:
                    d['coefficient_accuracy']=1-sum(sum(r['fg_errors']) for r in samples)/(1024*len(samples))
                methods[method]=d
            output.append({'scenario':scenario,'setting':setting,'p01':p01,'p10':p10,'keys':len(subset),
                           'methods':methods,'mean_seconds':float(np.mean([r['seconds'] for r in subset])),
                           'observed_p01':sum(r['noise']['flips_01'] for r in subset)/sum(r['noise']['zero_bits'] for r in subset),
                           'observed_p10':sum(r['noise']['flips_10'] for r in subset)/sum(r['noise']['one_bits'] for r in subset)})
    return output


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--keys',type=int,default=100)
    parser.add_argument('--start-key',type=int,default=20)
    parser.add_argument('--scenario',choices=list(SCENARIOS)+['stress','all'],default='native_iid')
    parser.add_argument('--setting',type=int,choices=[0,1,2])
    parser.add_argument('--workers',type=int,default=4)
    parser.add_argument('--seed',type=int,default=51214003)
    parser.add_argument('--prefix',default='structure_main')
    args=parser.parse_args();assert 0<=args.start_key<args.start_key+args.keys<=120
    scenarios=list(SCENARIOS) if args.scenario=='all' else (list(SCENARIOS)[1:] if args.scenario=='stress' else [args.scenario])
    settings=list(range(3)) if args.setting is None else [args.setting]
    tasks=[(key,s,scenario,args.seed) for scenario in scenarios for s in settings
           for key in range(args.start_key,args.start_key+args.keys)]
    rows=[];started=time.monotonic()
    metadata={'protocol':'frozen pilot then holdout; complete object noise; no oracle decoding',
              'n':512,'q':12289,'seed':args.seed,'rho':.5,'line_bytes':64,'alignment_offset':0,
              'max_iter':20,'top_bits':6,'float_prefix_bits':48,
              'source_sha256':{p.name:hashlib.sha256(p.read_bytes()).hexdigest() for p in ROOT.glob('*.py')},
              'requested_keys':args.keys,'start_key':args.start_key,
              'cross_implementation':'NumPy produces caches from same native integer basis; decoder and output use native C',
              'methods':'joint64 original; joint48 same candidates rescore; copies; beta; public baseline completion; structure pooled completion and all cache scoring'}
    with threadpool_limits(limits=1):
        Transform();FullKey('native');FullKey('numpy')
    with ProcessPoolExecutor(max_workers=args.workers,initializer=initialize) as executor:
        futures=[executor.submit(evaluate,t) for t in tasks]
        for future in as_completed(futures):
            row=future.result();rows.append(row)
            print(json.dumps({'done':len(rows),'scenario':row['scenario'],'setting':row['setting'],'key':row['key'],
                              'fg':{m:v['fg_exact'] for m,v in row['methods'].items()},'seconds':row['seconds']}),flush=True)
            if len(rows)%5==0 or len(rows)==len(tasks):
                output={**metadata,'completed':len(rows),'expected':len(tasks),'seconds_elapsed':time.monotonic()-started,
                        'summary':summarize(rows),'samples':sorted(rows,key=lambda r:(r['scenario'],r['setting'],r['key']))}
                temp=ROOT/(args.prefix+'.tmp');temp.write_text(json.dumps(output,indent=2))
                temp.replace(ROOT/(args.prefix+'_results.json'))


if __name__=='__main__':main()
