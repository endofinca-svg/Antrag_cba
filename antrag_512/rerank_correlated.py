"""Strong scoring-only baseline for the fixed original EC candidate generator.

No structural cache, public key, or true key enters candidate generation or
ranking. Re-ranking uses the exact cacheline channel on integer + base FFT
observations, retaining all integer bits and high48 float bits.
"""
import argparse
from concurrent.futures import ProcessPoolExecutor, as_completed
import hashlib
import json
from pathlib import Path
import time

import numpy as np
from threadpoolctl import threadpool_limits

from experiment import Transform, LOG_PRIOR
from iterative import recover_iterative
from full_key import FullKey
from channel_models import corrupt_key, byte_log_likelihood

ROOT=Path(__file__).resolve().parent
SETTINGS=[(.001,.01),(.001,.05),(.001,.1)]
SCENARIOS={'native_lines':'native','numpy_lines':'numpy'}


def initialize():
    global TRANSFORM, NUMPY_BRIDGE, DATA, LIMIT, MASK
    LIMIT=threadpool_limits(limits=1)
    TRANSFORM=Transform();NUMPY_BRIDGE=FullKey('numpy')
    DATA=np.load(ROOT/'data/real_keys.npz')
    mask_words=np.full(512,np.uint64(0xffffffffffff0000),dtype='<u8')
    MASK=np.concatenate((np.full(512,255,dtype=np.uint8),mask_words.view(np.uint8)))


def original_candidates_then_rerank(obs_integer,obs_fft,p01,p10):
    """Observation-only; generates the same candidates as frozen joint64."""
    found=recover_iterative(obs_integer,obs_fft,p01,p10,TRANSFORM,max_iter=20,top_bits=6)
    started=time.monotonic()
    observed=np.concatenate((np.asarray(obs_integer,dtype=np.int8).view(np.uint8),
                             np.asarray(obs_fft,dtype='<u8').view(np.uint8)))
    scores=[]
    for candidate in found['candidates']:
        c=np.asarray(candidate,dtype=np.int8)
        candidate_bytes=np.concatenate((c.view(np.uint8),TRANSFORM.fft(c).view(np.uint8)))
        score=byte_log_likelihood(candidate_bytes,observed,p01,p10,model='cacheline',
                                  rho=.5,line_bytes=64,alignment_offset=0,valid_bitmask=MASK)
        score+=float(LOG_PRIOR[c.astype(int)+128].sum())
        scores.append(score)
    selected=int(np.argmax(scores))
    return {'original':found['candidate'],'reranked':found['candidates'][selected],
            'candidates':found['candidates'],'candidate_count':len(found['candidates']),
            'original_scores':found['scores'],'matched_scores':scores,
            'selected_matched_index':selected,'iterations':len(found['history']),
            'last_status':found['history'][-1]['status'] if found['history'] else None,
            'seconds_original':found['seconds'],'seconds_rerank':time.monotonic()-started}


def evaluate(task):
    key,setting,scenario,seed=task
    p01,p10=SETTINGS[setting]
    truth=DATA['coefficients'][key]
    cache=DATA['caches'][key] if scenario=='native_lines' else NUMPY_BRIDGE.expand(truth)['caches']
    observed_i,observed_cache=corrupt_key(truth,cache,p01,p10,[seed,key],model='cacheline',rho=.5)
    recovered=[original_candidates_then_rerank(observed_i[i],observed_cache[i],p01,p10)
               for i in range(2)]
    # Truth is used only in evaluation, after both rankings are fixed.
    original_errors=[int(np.count_nonzero(r['original']!=truth[i])) for i,r in enumerate(recovered)]
    matched_errors=[int(np.count_nonzero(r['reranked']!=truth[i])) for i,r in enumerate(recovered)]
    details=[]
    for i,r in enumerate(recovered):
        details.append({k:r[k] for k in ['candidate_count','original_scores','matched_scores',
                         'selected_matched_index','iterations','last_status','seconds_original','seconds_rerank']})
        details[-1]['candidate_sha256']=[hashlib.sha256(np.asarray(c,dtype=np.int8)).hexdigest() for c in r['candidates']]
        details[-1]['candidate_min_errors_posthoc']=min(int(np.count_nonzero(c!=truth[i])) for c in r['candidates'])
    return {'key':key,'setting':setting,'scenario':scenario,'p01':p01,'p10':p10,
            'original64_errors':original_errors,'reranked48_correlated_errors':matched_errors,
            'original64_fg_exact':sum(original_errors)==0,
            'reranked48_correlated_fg_exact':sum(matched_errors)==0,
            'original64_estimate':[np.asarray(r['original'],dtype=np.int8).tolist() for r in recovered],
            'reranked48_correlated_estimate':[np.asarray(r['reranked'],dtype=np.int8).tolist() for r in recovered],
            'details':details}


def summarize(rows):
    output=[]
    for scenario in SCENARIOS:
        for setting,(p01,p10) in enumerate(SETTINGS):
            data=[r for r in rows if r['scenario']==scenario and r['setting']==setting]
            if not data:continue
            out={'scenario':scenario,'setting':setting,'p01':p01,'p10':p10,'keys':len(data)}
            for prefix in ['original64','reranked48_correlated']:
                out[prefix]={'fg_exact':sum(r[prefix+'_fg_exact'] for r in data),
                             'coefficient_accuracy':1-sum(sum(r[prefix+'_errors']) for r in data)/(1024*len(data)),
                             'wrong_coefficients':sum(sum(r[prefix+'_errors']) for r in data)}
            out['pair_improvements']=sum(not r['original64_fg_exact'] and r['reranked48_correlated_fg_exact'] for r in data)
            out['pair_regressions']=sum(r['original64_fg_exact'] and not r['reranked48_correlated_fg_exact'] for r in data)
            output.append(out)
    return output


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--keys',type=int,default=20)
    parser.add_argument('--start-key',type=int,default=20)
    parser.add_argument('--scenario',choices=list(SCENARIOS)+['all'],default='all')
    parser.add_argument('--setting',type=int,choices=[0,1,2])
    parser.add_argument('--workers',type=int,default=2)
    parser.add_argument('--seed',type=int,default=51214003)
    parser.add_argument('--prefix',default='correlated_rerank')
    args=parser.parse_args()
    assert 0<=args.start_key<args.start_key+args.keys<=120
    scenarios=list(SCENARIOS) if args.scenario=='all' else [args.scenario]
    settings=list(range(3)) if args.setting is None else [args.setting]
    tasks=[(k,s,scenario,args.seed) for scenario in scenarios for s in settings
           for k in range(args.start_key,args.start_key+args.keys)]
    metadata={'n':512,'q':12289,'seed':args.seed,'rho':.5,'line_bytes':64,'alignment_offset':0,
              'keys':args.keys,'start_key':args.start_key,'max_iter':20,'top_bits':6,
              'rerank_float_prefix_bits':48,'original_float_bits':64,
              'candidate_generation':'unchanged recover_iterative on noisy integer + base FFT',
              'ranking':'exact cacheline mixture likelihood on all int bits and high48 float bits, plus original integer prior',
              'no_additional_inputs':'no copies, beta, public h, ring-band, NTRU, clean values or flip masks',
              'source_sha256':{n:hashlib.sha256((ROOT/n).read_bytes()).hexdigest() for n in
                               ['rerank_correlated.py','iterative.py','experiment.py','channel_models.py','full_key.py']}}
    with threadpool_limits(limits=1):Transform();FullKey('numpy')
    rows=[];started=time.monotonic()
    with ProcessPoolExecutor(max_workers=args.workers,initializer=initialize) as executor:
        futures=[executor.submit(evaluate,t) for t in tasks]
        for future in as_completed(futures):
            row=future.result();rows.append(row)
            print(json.dumps({'done':len(rows),'key':row['key'],'scenario':row['scenario'],'setting':row['setting'],
                              'original':row['original64_errors'],'reranked':row['reranked48_correlated_errors']}),flush=True)
            output={**metadata,'completed':len(rows),'expected':len(tasks),'seconds_elapsed':time.monotonic()-started,
                    'summary':summarize(rows),'samples':sorted(rows,key=lambda r:(r['scenario'],r['setting'],r['key']))}
            temporary=ROOT/(args.prefix+'.tmp');temporary.write_text(json.dumps(output,indent=2))
            temporary.replace(ROOT/(args.prefix+'_results.json'))


if __name__=='__main__':main()
