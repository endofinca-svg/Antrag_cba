"""Exact paired success-count test for the conditional benchmark (optional)."""
import json,math
from pathlib import Path
root=Path(__file__).resolve().parents[1]
a=json.loads((root/'results/lattice_oracle.json').read_text());out=[]
for d,m in sorted(set((r['d'],r['m']) for r in a['rows'])):
    b={p:{r['key_index']:r for r in a['rows'] if r['d']==d and r['m']==m and r['pruning']==p} for p in [False,True]}
    wins=sum(not b[False][k]['success'] and b[True][k]['success'] for k in b[False])
    losses=sum(b[False][k]['success'] and not b[True][k]['success'] for k in b[False]);N=wins+losses
    p=min(1.,2*sum(math.comb(N,j) for j in range(min(wins,losses)+1))/2**N) if N else 1.
    out.append(dict(d=d,m=m,pruning_only_success=wins,plain_only_success=losses,exact_mcnemar_p=p))
(root/'results/lattice_paired_stats.json').write_text(json.dumps(out,indent=2))
print(json.dumps(out,indent=2))
