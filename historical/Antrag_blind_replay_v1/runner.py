import sys,json,time
from pathlib import Path
import numpy as np
from threadpoolctl import threadpool_limits
work=Path(sys.argv[1]);sys.path.insert(0,str(work/'decoder'))
import run_structure as rs
threadpool_limits(limits=1)
rs.TRANSFORM=rs.Transform();rs.BRIDGE=rs.FullKey('native')
assert not hasattr(rs,'DATA')
with np.load(work/'noisy_inputs.npz') as z:inputs={k:z[k].copy() for k in z.files}
metadata=json.loads((work/'model.json').read_text())
blocked='/workspace/scratch/0ac759f0cd73/antrag_structure_test'
def guard(event,args):
 if event=='open' and args and isinstance(args[0],(str,bytes)):
  path=str(Path(args[0]).resolve())
  if path.startswith(blocked):raise RuntimeError('Original experiment directory access denied')
sys.addaudithook(guard)
output=[]
for row in metadata:
 i=row['id'];start=time.monotonic()
 result=rs.decode_all(inputs[f'i{i}'],inputs[f'c{i}'],inputs[f'h{i}'],row['p01'],row['p10'],row['channel'])
 assert not hasattr(rs,'DATA')
 entry={'id':i,'seconds':time.monotonic()-start,'diagnostics':result['completion_diagnostics'],'estimates':{k:v.tolist() for k,v in result['estimates'].items()}}
 for key in ['public','structure']:entry[key]=None if result[key] is None else result[key]['coefficients'].tolist()
 output.append(entry)
 print(json.dumps({'blind_case':i,'seconds':entry['seconds'],'survivors':{k:v['unique_pairs'] for k,v in entry['diagnostics'].items()}}),flush=True)
(work/'blind_outputs.json').write_text(json.dumps(output))
