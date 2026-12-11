"""Frozen holdout protocol for 20 independent rounded-normal pairs."""
import argparse
from concurrent.futures import ProcessPoolExecutor, as_completed
import json
from pathlib import Path
import time

import numpy as np
from threadpoolctl import threadpool_limits

from experiment import Transform, noise, recover, SIGMA, N
from iterative import recover_iterative

ROOT = Path(__file__).resolve().parent
SETTINGS = [("asym", .001, p) for p in (.01, .05, .1)] + [("sym", p, p) for p in (.001, .01, .05, .1)]


def initialize():
    global TRANSFORM, THREAD_LIMIT
    THREAD_LIMIT = threadpool_limits(limits=1)
    TRANSFORM = Transform()


def evaluate(task):
    setting, index, seed, truth = task
    kind, p01, p10 = SETTINGS[setting]
    fft = TRANSFORM.fft(truth)
    draws = np.random.default_rng(np.random.SeedSequence([seed, 999, index])).random(72*N)
    obs_i, obs_f, flipped = noise(truth, fft, draws, p01, p10)
    # Both decoders receive observed data only.
    static = recover(obs_i, obs_f, p01, p10, TRANSFORM, top_bits=6)
    iterative = recover_iterative(obs_i, obs_f, p01, p10, TRANSFORM, max_iter=20, top_bits=6)
    with np.errstate(all="ignore"):
        inverse = np.rint(TRANSFORM.ifft(obs_f.view(np.float64)))
    estimates = {"raw_integer": obs_i, "inverse_fft": inverse,
                 "integer_map": static["integer_map"], "static_weighted": static["joint"],
                 "iterative": iterative["candidate"]}
    errors = {name: int(np.count_nonzero(a != truth)) for name,a in estimates.items()}
    float_flips = flipped[8*N:].reshape(N,64)
    integer_flips = flipped[:8*N].reshape(N,8)
    history = iterative["history"]
    candidate_errors = [int(np.count_nonzero(a != truth)) for a in iterative["candidates"]]
    return {"setting": setting, "sample": index, "kind": kind, "p01": p01, "p10": p10,
            "errors": errors, "candidate_errors": candidate_errors,
            "seconds_static": static["seconds"], "seconds_iterative": iterative["seconds"],
            "intact_integer": int((~integer_flips.any(axis=1)).sum()),
            "intact_float": int((~float_flips.any(axis=1)).sum()),
            "intact_prefix20": int((~float_flips[:,44:].any(axis=1)).sum()),
            "nonfinite_float_reads": int(np.sum(~np.isfinite(obs_f.view(np.float64)))),
            "iterations": len(history), "last_status": history[-1]["status"] if history else "none",
            "scores": iterative["scores"], "history": history,
            "estimate": iterative["candidate"].astype(np.int8).tolist()}


def summarize(rows):
    summary = []
    for setting, (kind, p01, p10) in enumerate(SETTINGS):
        data = sorted([r for r in rows if r["setting"] == setting], key=lambda r:r["sample"])
        if not data:
            continue
        by_index = {r["sample"]: r for r in data}
        paired = [(by_index[i],by_index[i+1]) for i in range(0,100000,2) if i in by_index and i+1 in by_index]
        methods = {}
        for name in data[0]["errors"]:
            methods[name] = {"vector_success": sum(r["errors"][name] == 0 for r in data),
                             "pair_success": sum(a["errors"][name] == 0 and b["errors"][name] == 0 for a,b in paired),
                             "coefficient_accuracy": 1-sum(r["errors"][name] for r in data)/(N*len(data)),
                             "total_wrong_coefficients": sum(r["errors"][name] for r in data)}
        summary.append({"setting":setting,"kind":kind,"p01":p01,"p10":p10,"vectors":len(data),"pairs":len(paired),
                        "methods":methods,"mean_intact_integer":float(np.mean([r["intact_integer"] for r in data])),
                        "mean_intact_float":float(np.mean([r["intact_float"] for r in data])),
                        "mean_intact_prefix20":float(np.mean([r["intact_prefix20"] for r in data])),
                        "mean_seconds_iterative":float(np.mean([r["seconds_iterative"] for r in data])),
                        "mean_iterations":float(np.mean([r["iterations"] for r in data])),
                        "budget_exhausted":sum(r["iterations"] == 20 for r in data)})
    return summary


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--pairs",type=int,default=20)
    parser.add_argument("--seed",type=int,default=51235001)
    parser.add_argument("--workers",type=int,default=4)
    parser.add_argument("--only-setting",type=int,choices=range(len(SETTINGS)))
    parser.add_argument("--prefix",default="holdout")
    args=parser.parse_args()
    started=time.monotonic()
    raw=np.rint(np.random.default_rng(args.seed).normal(0,SIGMA,(2*args.pairs,N)))
    assert raw.min()>=-128 and raw.max()<=127, "int8 overflow would invalidate the requested experiment"
    truth=raw.astype(np.int8)
    with threadpool_limits(limits=1):
        transform=Transform()
        ffts=np.array([transform.fft(a) for a in truth])
    np.savez_compressed(ROOT/(args.prefix+'_data.npz'),coefficients=truth,fft=ffts)
    metadata={"n":N,"sigma_before_rounding":SIGMA,"seed":args.seed,"pairs":args.pairs,
              "coefficient_min":int(raw.min()),"coefficient_max":int(raw.max()),
              "empirical_mean":float(raw.mean()),"empirical_std":float(raw.std()),
              "max_iterations":20,"top_bits":6,"damping":.5,
              "source_model":"iid round(N(0,3.5^2)), no parity/ring-band/NTRU/public-key constraints",
              "inference":"Finite-iteration approximate EC, scalar precisions and Gaussian low-mantissa mixture; final exact-bit candidate scoring. Not global enumeration.",
              "paired_noise":"Same bitwise uniform draws across settings for each vector; independent across vectors."}
    rows=[]
    selected_settings=range(len(SETTINGS)) if args.only_setting is None else [args.only_setting]
    tasks=[(s,j,args.seed,a) for s in selected_settings for j,a in enumerate(truth)]
    with ProcessPoolExecutor(max_workers=args.workers,initializer=initialize) as executor:
        futures=[executor.submit(evaluate,task) for task in tasks]
        for future in as_completed(futures):
            row=future.result()
            rows.append(row)
            print(json.dumps({k:row[k] for k in ("setting","sample","errors","iterations","seconds_iterative")}),flush=True)
            result={**metadata,"seconds_elapsed":time.monotonic()-started,"completed":len(rows),
                    "summary":summarize(rows),"samples":sorted(rows,key=lambda r:(r["setting"],r["sample"]))}
            target=ROOT/(args.prefix+'_results.json')
            temporary=ROOT/(args.prefix+'_results.tmp')
            temporary.write_text(json.dumps(result,indent=2))
            temporary.replace(target)


if __name__=='__main__':
    main()
