"""Frozen-decoder validation on actual keygen_full coefficients and caches."""
import argparse
from concurrent.futures import ProcessPoolExecutor, as_completed
import json
from pathlib import Path
import time

import numpy as np
from threadpoolctl import threadpool_limits

from experiment import Transform, noise, recover, N
from iterative import recover_iterative

ROOT = Path(__file__).resolve().parent
SETTINGS = [("asym", .001, p) for p in (.01, .05, .1)] + [("sym", p, p) for p in (.001, .01, .05, .1)]


def initialize():
    global TRANSFORM, THREAD_LIMIT
    THREAD_LIMIT = threadpool_limits(limits=1)
    TRANSFORM = Transform()


def evaluate(task):
    setting, key_index, poly_index, seed, truth, actual_cache = task
    kind, p01, p10 = SETTINGS[setting]
    recomputed = TRANSFORM.fft(truth)
    assert np.array_equal(recomputed.view(np.uint64), actual_cache.view(np.uint64))
    draws = np.random.default_rng(np.random.SeedSequence([seed, key_index, poly_index])).random(72*N)
    # Perturb exported keygen_full cache, rather than replacing it with recomputed FFT.
    obs_i, obs_f, flipped = noise(truth, actual_cache, draws, p01, p10)
    static = recover(obs_i, obs_f, p01, p10, TRANSFORM, top_bits=6)
    found = recover_iterative(obs_i, obs_f, p01, p10, TRANSFORM, max_iter=20, top_bits=6)
    with np.errstate(all="ignore"):
        inverse = np.rint(TRANSFORM.ifft(obs_f.view(np.float64)))
    candidates = {"raw_integer": obs_i, "inverse_fft": inverse,
                  "integer_map": static["integer_map"], "static_weighted": static["joint"],
                  "iterative": found["candidate"]}
    errors = {name: int(np.count_nonzero(value != truth)) for name,value in candidates.items()}
    integer_flips = flipped[:8*N].reshape(N,8)
    float_flips = flipped[8*N:].reshape(N,64)
    history = found["history"]
    return {"setting": setting, "key_index": key_index, "poly_index": poly_index,
            "polynomial": "f" if poly_index == 0 else "g", "kind": kind, "p01": p01, "p10": p10,
            "errors": errors,
            "candidate_errors": [int(np.count_nonzero(a != truth)) for a in found["candidates"]],
            "seconds_static": static["seconds"], "seconds_iterative": found["seconds"],
            "intact_integer": int((~integer_flips.any(axis=1)).sum()),
            "intact_float": int((~float_flips.any(axis=1)).sum()),
            "intact_prefix20": int((~float_flips[:,44:].any(axis=1)).sum()),
            "nonfinite_float_reads": int(np.sum(~np.isfinite(obs_f.view(np.float64)))),
            "iterations": len(history), "last_status": history[-1]["status"] if history else "none",
            "scores": found["scores"], "history": history,
            "estimate": found["candidate"].astype(np.int8).tolist()}


def summarize(rows):
    output = []
    for setting,(kind,p01,p10) in enumerate(SETTINGS):
        data = [row for row in rows if row["setting"] == setting]
        if not data:
            continue
        by_index = {(row["key_index"],row["poly_index"]):row for row in data}
        pairs = [(by_index[(key,0)],by_index[(key,1)]) for key in sorted({row["key_index"] for row in data})
                 if (key,0) in by_index and (key,1) in by_index]
        methods = {}
        for name in data[0]["errors"]:
            methods[name] = {"vector_success": sum(row["errors"][name] == 0 for row in data),
                             "pair_success": sum(a["errors"][name] == 0 and b["errors"][name] == 0 for a,b in pairs),
                             "coefficient_accuracy": 1-sum(row["errors"][name] for row in data)/(N*len(data)),
                             "total_wrong_coefficients": sum(row["errors"][name] for row in data)}
        output.append({"setting":setting,"kind":kind,"p01":p01,"p10":p10,"vectors":len(data),"keys":len(pairs),
                       "methods":methods,"mean_intact_integer":float(np.mean([row["intact_integer"] for row in data])),
                       "mean_intact_float":float(np.mean([row["intact_float"] for row in data])),
                       "mean_intact_prefix20":float(np.mean([row["intact_prefix20"] for row in data])),
                       "mean_seconds_iterative":float(np.mean([row["seconds_iterative"] for row in data])),
                       "mean_iterations":float(np.mean([row["iterations"] for row in data])),
                       "budget_exhausted":sum(row["iterations"] == 20 for row in data)})
    return output


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("--keys",type=int,default=20)
    parser.add_argument("--start-key",type=int,default=0)
    parser.add_argument("--noise-seed",type=int,default=51212001)
    parser.add_argument("--workers",type=int,default=4)
    parser.add_argument("--only-setting",type=int,choices=range(len(SETTINGS)))
    parser.add_argument("--prefix",default="real_holdout")
    args=parser.parse_args()
    started=time.monotonic()
    data=np.load(ROOT/'generation/real_keys.npz')
    assert 0<=args.start_key<args.start_key+args.keys<=len(data['f'])
    selected_keys=range(args.start_key,args.start_key+args.keys)
    selected_settings=range(len(SETTINGS)) if args.only_setting is None else [args.only_setting]
    tasks=[]
    for setting in selected_settings:
        for key in selected_keys:
            for poly,(name,cache_name) in enumerate([('f','b10'),('g','b11')]):
                tasks.append((setting,key,poly,args.noise_seed,data[name][key].copy(),data[cache_name][key].copy()))
    with threadpool_limits(limits=1):
        transform=Transform()
        for name,cache_name in [('f','b10'),('g','b11')]:
            for key in selected_keys:
                assert np.array_equal(transform.fft(data[name][key]).view(np.uint64),data[cache_name][key].view(np.uint64))
    metadata={"n":512,"q":12289,"source":"unmodified Antrag keygen_full actual exported f,g,b10,b11",
              "keys":args.keys,"start_key":args.start_key,"noise_seed":args.noise_seed,
              "decoder_prior_sigma":3.5,"max_iterations":20,"top_bits":6,"damping":.5,
              "decoder_frozen":"experiment.py,float_posterior.py,iterative.py are byte-identical to previous Gaussian experiment",
              "noise":"independent asymmetric bit channel; paired uniform draws across settings",
              "truth_usage":"generation, cache identity validation, and post-decoding evaluation only",
              "decoding_inputs":"observed int8 and observed binary64 words, channel probabilities, FFT transform"}
    rows=[]
    with ProcessPoolExecutor(max_workers=args.workers,initializer=initialize) as pool:
        futures=[pool.submit(evaluate,task) for task in tasks]
        for future in as_completed(futures):
            row=future.result();rows.append(row)
            print(json.dumps({key:row[key] for key in ['setting','key_index','polynomial','errors','iterations','seconds_iterative']}),flush=True)
            result={**metadata,"completed":len(rows),"expected":len(tasks),"elapsed_seconds":time.monotonic()-started,
                    "summary":summarize(rows),"samples":sorted(rows,key=lambda row:(row['setting'],row['key_index'],row['poly_index']))}
            temporary=ROOT/(args.prefix+'_results.tmp')
            temporary.write_text(json.dumps(result,indent=2))
            temporary.replace(ROOT/(args.prefix+'_results.json'))


if __name__=='__main__':
    main()
