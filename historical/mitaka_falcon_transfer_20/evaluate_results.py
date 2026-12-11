"""Post-output evaluation. This program alone reads reference values."""
from pathlib import Path
import argparse,json
import numpy as np
ROOT=Path(__file__).resolve().parent
def evaluate(folder='results'):
    out=ROOT/folder;rows=[]
    for path in sorted(out.glob('*.json')):
        r=json.loads(path.read_text())
        if 'case' not in r:continue
        truth=np.load(ROOT/f"evaluation_only/{r['scheme']}_key_{r['evaluation_key']:03}.npz")
        c=truth['coefficients']
        row={k:r[k] for k in ['case','scheme','n','mode','p01','p10','sample','evaluation_key','status','round','seconds']}
        row['mode_errors_by_round']=[[int(np.count_nonzero(np.asarray(s['mode'])!=c[i])) for i,s in enumerate(t['states'])] for t in r['trace']]
        with np.load(out/f"{r['case']}_candidates.npz") as z:
            row['best_history_errors']=[int(np.count_nonzero(z[k]!=c[i],axis=1).min()) for i,k in enumerate(['f','g'])]
        row['one_complete_in_history']=min(row['best_history_errors'])==0
        row['functional_verified']=False;row['exact_fg']=False;row['exact_four']=False;row['exact_expanded']=False
        if r['status']=='accepted':
            with np.load(out/f"{r['case']}_recovered.npz") as z:
                row['exact_fg']=bool(np.array_equal(z['coefficients'][:2],c[:2]))
                row['exact_four']=bool(np.array_equal(z['coefficients'],c))
                offset=8 if r['scheme']=='falcon' else 0
                row['exact_expanded']=bool(np.array_equal(z['expanded_storage'][offset:],truth['expanded_storage'][offset:]))
            row['functional_verified']=bool(r['trace'][-1]['verification']['signature_flags']&1)
        rows.append(row)
    summary=[]
    groups=sorted({(r['scheme'],r['mode'],r['p10']) for r in rows})
    for scheme,mode,p10 in groups:
        g=[r for r in rows if (r['scheme'],r['mode'],r['p10'])==(scheme,mode,p10)]
        summary.append(dict(scheme=scheme,mode=mode,p01=.001,p10=p10,
            completed=len(g),distinct_keys=len({r['evaluation_key'] for r in g}),
            accepted=sum(r['status']=='accepted' for r in g),functional_verified=sum(r['functional_verified'] for r in g),
            exact_fg=sum(r['exact_fg'] for r in g),exact_four=sum(r['exact_four'] for r in g),
            exact_expanded=sum(r['exact_expanded'] for r in g),
            false_accept=sum(r['status']=='accepted' and not r['exact_fg'] for r in g),
            one_complete_in_history=sum(r['one_complete_in_history'] for r in g),
            mean_seconds=float(np.mean([r['seconds'] for r in g])),
            median_stop_round=float(np.median([r['round'] for r in g])),
            mean_final_errors=np.mean([r['mode_errors_by_round'][-1] for r in g],axis=0).tolist(),
            mean_best_history_errors=np.mean([r['best_history_errors'] for r in g],axis=0).tolist()))
    data=dict(reference_access_after_output=True,rows=rows,summary=summary)
    (ROOT/f'{folder}_evaluation.json').write_text(json.dumps(data,indent=2))
    print(json.dumps(summary,indent=2))
    return data
if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--folder',default='results');a=p.parse_args();evaluate(a.folder)
