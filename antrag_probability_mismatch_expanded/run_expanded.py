#!/usr/bin/env python3
"""Expanded 3x3 probability mismatch experiment for frozen Antrag-512."""
import argparse,csv,hashlib,json,sys,time
from concurrent.futures import ProcessPoolExecutor,as_completed
from pathlib import Path
import numpy as np
HERE=Path(__file__).resolve().parent
REPO=HERE.parent
sys.path.insert(0,str(REPO/"antrag_512"))
import run_structure as rs
from channel_models import corrupt_key,audit_channel
P01_TRUE=.001
P10_TRUE=.05
BASE_SEED=51214117
GROUPS=[
("X0",.0005,.03,"p01 low, p10 low"),
("X1",.0005,.05,"p01 low, p10 matched"),
("X2",.0005,.07,"p01 low, p10 high"),
("X3",.0010,.03,"p01 matched, p10 low"),
("X4",.0010,.05,"matched center control"),
("X5",.0010,.07,"p01 matched, p10 high"),
("X6",.0015,.03,"p01 high, p10 low"),
("X7",.0015,.05,"p01 high, p10 matched"),
("X8",.0015,.07,"p01 high, p10 high")]
def init_worker(): rs.initialize()
def obs_hash(oi,oc):
 h=hashlib.sha256();h.update(np.ascontiguousarray(oi).view(np.uint8));h.update(np.ascontiguousarray(oc).view(np.uint8));return h.hexdigest()
def evaluate(task):
 gi,key=task;group,p01m,p10m,desc=GROUPS[gi]
 truth=rs.DATA["coefficients"][key];clean=rs.DATA["caches"][key]
 seed=[BASE_SEED,0xE7A9,gi,key]
 oi,oc=corrupt_key(truth,clean,P01_TRUE,P10_TRUE,seed,model="independent",rho=.5,line_bytes=64,alignment_offset=0)
 digest=obs_hash(oi,oc)
 # Decoder sees observations, public hint and model probabilities only.
 inferred=rs.decode_all(oi,oc,rs.DATA["public_hint"][key],p01m,p10m,"independent")
 row={"group":group,"description":desc,"key_index":int(key),"p01_true":P01_TRUE,"p10_true":P10_TRUE,
      "p01_model":p01m,"p10_model":p10m,"seed":seed,"observation_sha256":digest,
      "channel_audit":audit_channel(truth,clean,oi,oc),"methods":{},"seconds":float(inferred["seconds"])}
 for method in ("public","structure"):
  rec=inferred[method]
  if rec is None:
   row["methods"][method]={"accepted":False,"fg_exact":False,"f_errors":512,"g_errors":512,"four_exact":False,"recovered_fg":None}
   continue
  coeff=np.asarray(rec["coefficients"],dtype=np.int8)
  ef=int(np.count_nonzero(coeff[0]!=truth[0]));eg=int(np.count_nonzero(coeff[1]!=truth[1]))
  row["methods"][method]={"accepted":True,"fg_exact":ef==0 and eg==0,"f_errors":ef,"g_errors":eg,
      "four_exact":int(np.count_nonzero(coeff!=truth))==0,"recovered_fg":coeff[:2].tolist(),
      "usable":bool(rec.get("usable",True))}
 return row
def main():
 ap=argparse.ArgumentParser();ap.add_argument("--workers",type=int,default=2);ap.add_argument("--start-key",type=int,default=20)
 ap.add_argument("--keys",type=int,default=100);ap.add_argument("--output",type=Path,default=HERE/"results");a=ap.parse_args()
 if (a.start_key,a.keys)!=(20,100): raise SystemExit("Frozen cohort: exactly keys 20..119.")
 out=a.output.resolve();out.mkdir(parents=True,exist_ok=False)
 tasks=[(gi,k) for gi in range(9) for k in range(20,120)]
 rs.initialize();rows=[];t0=time.monotonic()
 with ProcessPoolExecutor(max_workers=a.workers,initializer=init_worker) as pool:
  fs=[pool.submit(evaluate,t) for t in tasks]
  for fut in as_completed(fs):
   rows.append(fut.result())
   if len(rows)%25==0: print(json.dumps({"completed":len(rows),"total":900}),flush=True)
 rows.sort(key=lambda x:(x["group"],x["key_index"]))
 (out/"per_case.json").write_text(json.dumps(rows,separators=(",",":"))+"\n")
 cols=["group","key_index","p01_true","p10_true","p01_model","p10_model","seed","observation_sha256",
 "flips_01","flips_10","zero_bits","one_bits","public_accepted","public_fg_exact","public_f_errors","public_g_errors",
 "public_four_exact","structure_accepted","structure_fg_exact","structure_f_errors","structure_g_errors","structure_four_exact","seconds"]
 with (out/"per_case.csv").open("w",newline="") as f:
  w=csv.DictWriter(f,fieldnames=cols);w.writeheader()
  for r in rows:
   c=r["channel_audit"];p=r["methods"]["public"];s=r["methods"]["structure"]
   w.writerow({"group":r["group"],"key_index":r["key_index"],"p01_true":r["p01_true"],"p10_true":r["p10_true"],
   "p01_model":r["p01_model"],"p10_model":r["p10_model"],"seed":json.dumps(r["seed"]),"observation_sha256":r["observation_sha256"],
   "flips_01":c["flips_01"],"flips_10":c["flips_10"],"zero_bits":c["zero_bits"],"one_bits":c["one_bits"],
   "public_accepted":p["accepted"],"public_fg_exact":p["fg_exact"],"public_f_errors":p["f_errors"],"public_g_errors":p["g_errors"],
   "public_four_exact":p["four_exact"],"structure_accepted":s["accepted"],"structure_fg_exact":s["fg_exact"],
   "structure_f_errors":s["f_errors"],"structure_g_errors":s["g_errors"],"structure_four_exact":s["four_exact"],"seconds":r["seconds"]})
 summary=[]
 for g,p01m,p10m,desc in GROUPS:
  sub=[r for r in rows if r["group"]==g]
  for method in ("public","structure"):
   n=sum(r["methods"][method]["fg_exact"] for r in sub)
   summary.append({"group":g,"description":desc,"method":method,"p01_true":P01_TRUE,"p10_true":P10_TRUE,
   "p01_model":p01m,"p10_model":p10m,"complete_fg":n,"total":100,"success_rate":n/100,"delta_vs_X4_pp":None})
 for method in ("public","structure"):
  base=next(x["success_rate"] for x in summary if x["group"]=="X4" and x["method"]==method)
  for x in summary:
   if x["method"]==method:x["delta_vs_X4_pp"]=100*(x["success_rate"]-base)
 (out/"summary.json").write_text(json.dumps(summary,indent=2)+"\n")
 with (out/"summary.csv").open("w",newline="") as f:
  w=csv.DictWriter(f,fieldnames=list(summary[0]));w.writeheader();w.writerows(summary)
 mainrows=[x for x in summary if x["method"]=="public"]
 with (out/"main_result_table.csv").open("w",newline="") as f:
  w=csv.DictWriter(f,fieldnames=list(mainrows[0]));w.writeheader();w.writerows(mainrows)
 import matplotlib;matplotlib.use("Agg")
 import matplotlib.pyplot as plt
 fig,ax=plt.subplots(figsize=(9,5));ix=np.arange(9);width=.36
 for j,method in enumerate(("public","structure")):
  vals=[next(x["success_rate"] for x in summary if x["group"]==g and x["method"]==method)*100 for g,_,_,_ in GROUPS]
  ax.bar(ix+(j-.5)*width,vals,width,label=method)
 ax.set_xticks(ix,[g[0] for g in GROUPS]);ax.set_ylim(0,105);ax.set_ylabel("Exact (f,g) recovery (%)")
 ax.set_xlabel("Expanded model-mismatch setting");ax.legend();ax.grid(axis="y",alpha=.25);fig.tight_layout()
 fig.savefig(out/"recovery_rate.png",dpi=180);fig.savefig(out/"recovery_rate.pdf");plt.close(fig)
 hashes={}
 for name in ["run_structure.py","structured_decoder.py","iterative.py","float_posterior.py","algebraic_completion.py","channel_models.py","full_key.py","experiment.py"]:
  p=REPO/"antrag_512"/name;hashes[name]=hashlib.sha256(p.read_bytes()).hexdigest()
 meta={"experiment":"Antrag-512 expanded probability-model mismatch grid","true_channel":{"p01":P01_TRUE,"p10":P10_TRUE,"model":"independent bit flips"},
 "cohort":{"file":"antrag_512/data/real_keys.npz","indices":[20,119],"count":100},
 "groups":[{"group":g,"p01_model":p01,"p10_model":p10,"description":d} for g,p01,p10,d in GROUPS],
 "seed_rule":"[51214117,0xE7A9,group_index,key_index]; independent fresh observations, disjoint from previous experiment",
 "decoder":"unchanged run_structure.decode_all; only model probabilities change",
 "primary_endpoint":"all 512 f and all 512 g coefficients exact","primary_method":"public completion; structure branch secondary",
 "decoder_source_sha256":hashes,"cases":len(rows),"elapsed_seconds":time.monotonic()-t0}
 (out/"experiment_metadata.json").write_text(json.dumps(meta,indent=2)+"\n")
 print(json.dumps({"completed":len(rows),"summary":summary,"elapsed_seconds":meta["elapsed_seconds"]},indent=2),flush=True)
if __name__=="__main__":main()
