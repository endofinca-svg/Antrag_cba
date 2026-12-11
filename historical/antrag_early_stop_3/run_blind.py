from pathlib import Path
import sys,json
import numpy as np
from threadpoolctl import threadpool_limits
from early_decoder import Transform,FullKey,SignCheck,recover_early
ROOT=Path(__file__).resolve().parent
threadpool_limits(limits=1)
T=Transform();bridge=FullKey('native');signer=SignCheck()
cases=json.loads((ROOT/'case_parameters.json').read_text())
# After initialization, explicitly deny access to all evaluation references,
# source key datasets, and prior recovery output logs from Python.
def guard(event,args):
 if event=='open' and args and isinstance(args[0],(str,bytes)):
  p=str(Path(args[0]).resolve())
  if '/evaluation_only/' in p or '/base/' in p or '/example/' in p:
   raise RuntimeError('Ground-truth or prior-result access is forbidden during decoding')
sys.addaudithook(guard)
output=[]
for case in cases:
 with np.load(ROOT/f"inputs/case_{case['case']}.npz") as z:
  oi=z['integers'].copy();ow=z['fft_words'].copy();h=z['public_h'].copy()
 answer=recover_early(oi,ow,h,case['p01'],case['p10'],T,bridge,signer)
 key=answer.pop('key')
 answer['coefficients']=None if key is None else key['coefficients'].astype(int).tolist()
 if key is not None:
  np.savez_compressed(ROOT/f"recovered_{case['case']}.npz",**key)
 output.append({**case,**answer})
 print(json.dumps({'case':case['case'],'status':answer['status'],'stop_round':answer['stop_round'],'seconds':answer['seconds']}),flush=True)
(ROOT/'blind_early_results.json').write_text(json.dumps({'algorithm':'EC + per-round completion, reconstruction and public signature check','truth_available':False,'samples':output},indent=2))
