#!/usr/bin/env python3
"""Probability-model mismatch experiment for the frozen Antrag-512 decoder.

True channel parameters are used only by corrupt_key(). Model parameters are
passed only to decode_all(). The decoder never receives truth, seeds or masks.
"""
from __future__ import annotations
import argparse, csv, hashlib, json, os, sys, time
from concurrent.futures import ProcessPoolExecutor, as_completed
from pathlib import Path
import numpy as np

HERE = Path(__file__).resolve().parent
REPO = HERE.parent
sys.path.insert(0, str(REPO / "antrag_512"))
import run_structure as rs
from channel_models import corrupt_key, audit_channel

P01_TRUE = 0.001
P10_TRUE = 0.05
BASE_SEED = 51214003
GROUPS = [
    ("E0", .0010, .05, "matched"),
    ("E1", .0008, .05, "p01 low"),
    ("E2", .0012, .05, "p01 high"),
    ("E3", .0010, .04, "p10 low"),
    ("E4", .0010, .06, "p10 high"),
    ("E5", .0008, .04, "both low"),
    ("E6", .0008, .06, "p01 low, p10 high"),
    ("E7", .0012, .04, "p01 high, p10 low"),
    ("E8", .0012, .06, "both high"),
]

def worker_init():
    rs.initialize()

def digest_arrays(obs_i, obs_cache):
    h = hashlib.sha256()
    h.update(np.ascontiguousarray(obs_i).view(np.uint8))
    h.update(np.ascontiguousarray(obs_cache).view(np.uint8))
    return h.hexdigest()

def evaluate(task):
    group_idx, key = task
    group, p01_model, p10_model, _ = GROUPS[group_idx]
    truth = rs.DATA["coefficients"][key]
    clean_cache = rs.DATA["caches"][key]
    seed = [BASE_SEED, 0xB1A5, group_idx, key]
    # True physical/simulation channel is fixed for every group.
    obs_i, obs_cache = corrupt_key(
        truth, clean_cache, P01_TRUE, P10_TRUE, seed,
        model="independent", rho=.5, line_bytes=64, alignment_offset=0
    )
    obs_sha256 = digest_arrays(obs_i, obs_cache)
    # Decoder sees only observations, public key, and the group's model values.
    inferred = rs.decode_all(
        obs_i, obs_cache, rs.DATA["public_hint"][key],
        p01_model, p10_model, "independent"
    )
    output = {
        "group": group, "key_index": int(key),
        "p01_true": P01_TRUE, "p10_true": P10_TRUE,
        "p01_model": p01_model, "p10_model": p10_model,
        "seed": seed, "observation_sha256": obs_sha256,
        "channel_audit": audit_channel(truth, clean_cache, obs_i, obs_cache),
        "methods": {}
    }
    # The public-completion branch is the published main Antrag branch.
    # The all-cache structure branch is retained as a secondary full-cache result.
    for method in ("public", "structure"):
        recovered = inferred[method]
        if recovered is None:
            output["methods"][method] = {
                "accepted": False, "fg_exact": False, "f_errors": 512,
                "g_errors": 512, "four_exact": False, "usable": False
            }
            continue
        coeff = np.asarray(recovered["coefficients"], dtype=np.int8)
        ferr = int(np.count_nonzero(coeff[0] != truth[0]))
        gerr = int(np.count_nonzero(coeff[1] != truth[1]))
        allerr = int(np.count_nonzero(coeff != truth))
        output["methods"][method] = {
            "accepted": True, "fg_exact": ferr == 0 and gerr == 0,
            "f_errors": ferr, "g_errors": gerr,
            "four_exact": allerr == 0,
            "usable": bool(recovered.get("usable", True)),
            "recovered_fg": coeff[:2].tolist(),
            "recovered_four": coeff.tolist(),
            "completion_diagnostics": inferred["completion_diagnostics"][method]
        }
    output["seconds"] = float(inferred["seconds"])
    return output

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--workers", type=int, default=2)
    ap.add_argument("--start-key", type=int, default=20)
    ap.add_argument("--keys", type=int, default=100)
    ap.add_argument("--output", type=Path, default=HERE / "results")
    a = ap.parse_args()
    if a.start_key != 20 or a.keys != 100:
        raise SystemExit("Frozen cohort constraint: this experiment must use keys 20..119 (100 keys).")
    out = a.output.resolve()
    out.mkdir(parents=True, exist_ok=False)
    tasks = [(gi, key) for gi in range(len(GROUPS)) for key in range(20, 120)]
    started = time.monotonic()
    rows = []
    # Initialize native C bridge before forking, then each process initializes its own state.
    rs.initialize()
    with ProcessPoolExecutor(max_workers=a.workers, initializer=worker_init) as pool:
        futures = [pool.submit(evaluate, task) for task in tasks]
        for fut in as_completed(futures):
            row = fut.result()
            rows.append(row)
            if len(rows) % 10 == 0:
                print(json.dumps({"completed": len(rows), "total": len(tasks)}), flush=True)
    rows.sort(key=lambda r: (r["group"], r["key_index"]))
    (out / "per_case.json").write_text(json.dumps(rows, indent=2) + "\n")
    fields = ["group","key_index","p01_true","p10_true","p01_model","p10_model",
              "seed","observation_sha256","flips_01","flips_10","zero_bits","one_bits",
              "public_accepted","public_fg_exact","public_f_errors","public_g_errors",
              "public_four_exact","structure_accepted","structure_fg_exact",
              "structure_f_errors","structure_g_errors","structure_four_exact","seconds"]
    with (out / "per_case.csv").open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fields); w.writeheader()
        for r in rows:
            ca=r["channel_audit"]; pub=r["methods"]["public"]; st=r["methods"]["structure"]
            w.writerow({
                "group":r["group"],"key_index":r["key_index"],
                "p01_true":r["p01_true"],"p10_true":r["p10_true"],
                "p01_model":r["p01_model"],"p10_model":r["p10_model"],
                "seed":json.dumps(r["seed"]),"observation_sha256":r["observation_sha256"],
                "flips_01":ca["flips_01"],"flips_10":ca["flips_10"],
                "zero_bits":ca["zero_bits"],"one_bits":ca["one_bits"],
                "public_accepted":pub["accepted"],"public_fg_exact":pub["fg_exact"],
                "public_f_errors":pub["f_errors"],"public_g_errors":pub["g_errors"],
                "public_four_exact":pub["four_exact"],
                "structure_accepted":st["accepted"],"structure_fg_exact":st["fg_exact"],
                "structure_f_errors":st["f_errors"],"structure_g_errors":st["g_errors"],
                "structure_four_exact":st["four_exact"],"seconds":r["seconds"]
            })
    summary=[]
    for group,p01m,p10m,label in GROUPS:
        subset=[r for r in rows if r["group"]==group]
        for method in ("public","structure"):
            good=sum(r["methods"][method]["fg_exact"] for r in subset)
            summary.append({
                "group":group,"description":label,"method":method,
                "p01_true":P01_TRUE,"p10_true":P10_TRUE,
                "p01_model":p01m,"p10_model":p10m,
                "complete_fg":good,"total":len(subset),
                "success_rate":good/len(subset),
                "delta_vs_E0_pp":None
            })
    for method in ("public","structure"):
        base=next(x["success_rate"] for x in summary if x["group"]=="E0" and x["method"]==method)
        for x in summary:
            if x["method"]==method:
                x["delta_vs_E0_pp"]=100*(x["success_rate"]-base)
    (out/"summary.json").write_text(json.dumps(summary,indent=2)+"\n")
    with (out/"summary.csv").open("w",newline="") as f:
        w=csv.DictWriter(f,fieldnames=list(summary[0]));w.writeheader();w.writerows(summary)
    # Main result table: published public-completion branch.
    main_rows=[x for x in summary if x["method"]=="public"]
    with (out/"main_result_table.csv").open("w",newline="") as f:
        w=csv.DictWriter(f,fieldnames=list(main_rows[0]));w.writeheader();w.writerows(main_rows)
    # Plot both decoder branches, with exact f,g recovery as the endpoint.
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    fig,ax=plt.subplots(figsize=(9,5))
    x=np.arange(9);width=.36
    for j,method in enumerate(("public","structure")):
        vals=[next(z["success_rate"] for z in summary if z["group"]==g and z["method"]==method)*100
              for g,_,_,_ in GROUPS]
        ax.bar(x+(j-.5)*width,vals,width,label=method)
    ax.set_xticks(x,[g[0] for g in GROUPS]);ax.set_ylim(0,105)
    ax.set_ylabel("Exact (f,g) recovery (%)");ax.set_xlabel("Model-probability setting")
    ax.legend();ax.grid(axis="y",alpha=.25);fig.tight_layout()
    fig.savefig(out/"recovery_rate.png",dpi=180);fig.savefig(out/"recovery_rate.pdf")
    plt.close(fig)
    meta={
      "experiment":"Antrag-512 probability-model mismatch",
      "true_channel":{"p01":P01_TRUE,"p10":P10_TRUE,"model":"independent bit flips"},
      "cohort":{"source":"antrag_512/data/real_keys.npz","key_indices":[20,119],"count":100},
      "groups":[{"group":g,"p01_model":p01,"p10_model":p10,"description":d} for g,p01,p10,d in GROUPS],
      "noise_seed_rule":"[51214003, 0xB1A5, group_index, key_index]",
      "decoder_inputs":"noisy integer observations, noisy cache observations, public hint, model p01/p10 only",
      "primary_endpoint":"all 512 coefficients of f and g exactly equal the original key",
      "primary_method":"public completion (published main Antrag branch); structure/all-cache branch is secondary",
      "decoder_source_sha256":{},
      "elapsed_seconds":time.monotonic()-started,
      "cases":len(rows)
    }
    import hashlib
    for p in [REPO/"antrag_512"/n for n in ["run_structure.py","structured_decoder.py","iterative.py","float_posterior.py","algebraic_completion.py","channel_models.py","full_key.py","experiment.py"]]:
        meta["decoder_source_sha256"][p.name]=hashlib.sha256(p.read_bytes()).hexdigest()
    (out/"experiment_metadata.json").write_text(json.dumps(meta,indent=2)+"\n")
    print(json.dumps({"output":str(out),"cases":len(rows),"summary":summary},indent=2),flush=True)

if __name__=="__main__":
    main()
