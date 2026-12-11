from pathlib import Path
import argparse,json,sys
import numpy as np
from threadpoolctl import threadpool_limits
from adapters import Falcon,Mitaka
from decoder import recover
ROOT=Path(__file__).resolve().parent
def run(first=None,copies=False):
    threadpool_limits(limits=1)
    f=Falcon();m=Mitaka();f.get_matrix();m.get_matrix()
    catalog=json.loads((ROOT/'catalog.json').read_text())
    if first is not None:catalog=[x for x in catalog if x['sample']<first]
    if copies:
        catalog=[{**x,'input_case':x['case'],'case':x['case']+'_copies','mode':x['mode']+'_copies'}
                 for x in catalog if x['scheme']=='mitaka']
    out=ROOT/(('pilot' if first is not None else 'results')+('_copies' if copies else ''));out.mkdir(exist_ok=True)
    def guard(event,args):
        if event=='open' and args and isinstance(args[0],(str,bytes)):
            p=str(Path(args[0]).resolve())
            if '/evaluation_only/' in p or '/base/' in p or '/example/' in p or '/antrag_early_stop_v2/' in p:
                raise RuntimeError('Reference values are unavailable to the decoder')
    sys.addaudithook(guard)
    for entry in catalog:
        path=out/f"{entry['case']}.json"
        if path.exists():continue
        with np.load(ROOT/f"inputs/{entry.get('input_case',entry['case'])}.npz") as z:
            expected={'expanded_storage','public_h'}|({'integer_storage'} if entry['mode'].startswith('integer_fft') else set())
            assert set(z.files)==expected
            obs={k:z[k].copy() for k in z.files}
        adapter=f if entry['scheme']=='falcon' else m
        answer=recover(obs,entry['scheme'],entry['mode'],entry['p01'],entry['p10'],adapter,f)
        key=answer.pop('key');candidates=answer.pop('history_candidates')
        np.savez_compressed(out/f"{entry['case']}_candidates.npz",f=candidates[0],g=candidates[1])
        if key is not None:
            np.savez_compressed(out/f"{entry['case']}_recovered.npz",**key)
        result={**entry,**answer}
        path.write_text(json.dumps(result,indent=2))
        print(json.dumps({**entry,**{k:answer[k] for k in ['status','round','seconds']}}),flush=True)
if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--first',type=int);p.add_argument('--copies',action='store_true');a=p.parse_args();run(a.first,a.copies)
