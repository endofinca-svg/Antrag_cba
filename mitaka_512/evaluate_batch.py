"""Post-output reference evaluation. Never called by the recovery worker."""
from pathlib import Path
from collections import Counter
import argparse
import csv
import json
import numpy as np
from scipy.stats import beta
from adapters import negacyclic

ROOT=Path(__file__).resolve().parent

def evaluate(expected):
    catalog=json.loads((ROOT/'catalog.json').read_text())
    rows=[]
    for entry in catalog:
        resultpath=ROOT/'results'/f"{entry['case']}.json"
        if not resultpath.exists():continue
        result=json.loads(resultpath.read_text())
        with np.load(ROOT/'evaluation_only'/f"mitaka_key_{entry['sample']:03d}.npz") as z:
            original=z['coefficients'].copy();expanded=z['expanded_storage'].copy();h=z['public_h'].copy()
        row={**entry,**{k:result[k] for k in ['status','round','seconds','completion_seconds']}}
        row['inference_and_checks_seconds']=result['seconds']-result['completion_seconds']
        row['integer_map_errors']=sum(int(np.count_nonzero(np.array(s['mode'])!=original[i]))
                                      for i,s in enumerate(result['trace'][0]['states']))
        row['integer_map_exact_fg']=row['integer_map_errors']==0
        row['final_mode_errors']=sum(int(np.count_nonzero(np.array(s['mode'])!=original[i]))
                                    for i,s in enumerate(result['trace'][-1]['states']))
        row.update(exact_fg=False,exact_four=False,exact_expanded=False,
                   functional_verified=False,exact_ntru=False,public_relation=False,
                   fg_errors=-1,four_errors=-1,changed_expanded_bytes=-1)
        if result['status']=='accepted':
            with np.load(ROOT/'results'/f"{entry['case']}_recovered.npz") as z:
                c=z['coefficients'].copy();e=z['expanded_storage'].copy()
            row['fg_errors']=int(np.count_nonzero(c[:2]!=original[:2]))
            row['four_errors']=int(np.count_nonzero(c!=original))
            row['changed_expanded_bytes']=int(np.count_nonzero(e!=expanded))
            row['exact_fg']=row['fg_errors']==0
            row['exact_four']=row['four_errors']==0
            row['exact_expanded']=row['changed_expanded_bytes']==0
            d=negacyclic(c[0],c[3])-negacyclic(c[1],c[2])
            row['exact_ntru']=bool(d[0]==12289 and not np.any(d[1:]))
            row['public_relation']=bool(not np.any((negacyclic(h,c[0])-c[1])%12289))
            flags=result['trace'][-1]['verification'].get('signature_flags',0)
            row['functional_verified']=bool(flags&1)
            row['signature_flags']=flags
        row['false_accept']=result['status']=='accepted' and not row['exact_fg']
        rows.append(row)
    if expected is not None:assert len(rows)==expected,(len(rows),expected)
    summary=[]
    for p10 in [.01,.05,.1]:
        group=[r for r in rows if r['p10']==p10]
        if not group:continue
        k=sum(r['exact_fg'] for r in group);n=len(group)
        lower=0.0 if k==0 else float(beta.ppf(.025,k,n-k+1))
        upper=1.0 if k==n else float(beta.ppf(.975,k+1,n-k))
        summary.append(dict(p01=.001,p10=p10,completed=n,distinct_keys=len({r['sample'] for r in group}),
            accepted=sum(r['status']=='accepted' for r in group),
            exact_fg=k,exact_four=sum(r['exact_four'] for r in group),
            exact_expanded=sum(r['exact_expanded'] for r in group),
            functional_verified=sum(r['functional_verified'] for r in group),
            false_accept=sum(r['false_accept'] for r in group),
            unresolved=sum(r['status']!='accepted' for r in group),
            integer_map_exact_fg=sum(r['integer_map_exact_fg'] for r in group),
            integer_map_mean_errors=float(np.mean([r['integer_map_errors'] for r in group])),
            mean_round=float(np.mean([r['round'] for r in group])),
            median_round=float(np.median([r['round'] for r in group])),
            max_round=max(r['round'] for r in group),
            mean_seconds=float(np.mean([r['seconds'] for r in group])),
            mean_completion_seconds=float(np.mean([r['completion_seconds'] for r in group])),
            mean_inference_and_checks_seconds=float(np.mean([r['inference_and_checks_seconds'] for r in group])),
            exact_fg_95pct_CP=[lower,upper],
            failures=[r['sample'] for r in group if not r['exact_fg']] ))
    generation=[json.loads(p.read_text()) for p in sorted((ROOT/'generation').glob('key_*.json'))]
    rejection_counts=Counter(x['reason'] for g in generation for x in g['rejected_outputs'])
    source_info=dict(generated=len(generation),sage_versions=sorted({g['sage_version'] for g in generation}),
                     nonintegral_or_noninvertible_rejections=dict(rejection_counts),
                     outer_attempts=sum(g['outer_attempts'] for g in generation),
                     generation_seconds_sum=sum(g['generation_seconds'] for g in generation),
                     quality_range=[min(g['quality'] for g in generation),max(g['quality'] for g in generation)])
    data={'reference_access_after_output':True,'generation':source_info,'summary':summary,'rows':rows}
    (ROOT/'evaluation.json').write_text(json.dumps(data,indent=2))
    with (ROOT/'per_case_results.csv').open('w',newline='') as f:
        columns=sorted(set().union(*(r.keys() for r in rows)))
        writer=csv.DictWriter(f,fieldnames=columns);writer.writeheader();writer.writerows(rows)
    with (ROOT/'summary.csv').open('w',newline='') as f:
        writer=csv.DictWriter(f,fieldnames=list(summary[0]));writer.writeheader();writer.writerows(summary)
    print(json.dumps({'generation':source_info,'summary':summary},indent=2))

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--expected',type=int)
    evaluate(p.parse_args().expected)
