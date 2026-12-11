"""Recompute cross-scheme tables and publication figures from saved case outputs."""
from pathlib import Path
import csv,json
import numpy as np
from scipy.stats import beta
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt

ROOT=Path(__file__).resolve().parent

def read(p):return json.loads((ROOT/p).read_text())
def csvwrite(p,rows):
    p.parent.mkdir(parents=True,exist_ok=True)
    fields=list(dict.fromkeys(k for r in rows for k in r))
    with p.open('w',newline='') as f:
        w=csv.DictWriter(f,fieldnames=fields);w.writeheader();w.writerows(rows)
def export(fig,name):
    for suffix in ['png','pdf','svg']:
        fig.savefig(ROOT/'figures'/f'{name}.{suffix}',dpi=200,bbox_inches='tight')
    plt.close(fig)

def main():
    (ROOT/'figures').mkdir(exist_ok=True);(ROOT/'tables').mkdir(exist_ok=True)
    aa=read('antrag_512/structure_main_results.json')['samples']
    asc=read('antrag_512/structure_main_sign_check.json')['checks']
    sign={(r['key'],r['setting'],r['method']):r for r in asc}
    rows=[]
    for r in aa:
        m=r['methods']['public'];s=sign[(r['key'],r['setting'],'public')]
        rows.append(dict(scheme='Antrag-512',case=f"antrag_key{r['key']:03}_r{r['setting']}",
            key_id=r['key'],p01=r['p01'],p10=r['p10'],accepted=m['accepted'],exact_fg=m['fg_exact'],
            exact_four=m['four_exact'],exact_expanded=m['object_exact'],
            functional_verified=all(s[k] for k in ['verified','changed_message_rejected','oversized_signature_rejected']),
            false_accept=m['accepted'] and not m['fg_exact'],
            method='original integer+FFT candidates, public completion',
            timing_scope='not comparable: historical batch ran multiple ablations',
            round='',seconds=''))
    for r in read('mitaka_512/evaluation.json')['rows']:
        rows.append(dict(scheme='Mitaka-512',case=r['case'],key_id=r['sample'],p01=r['p01'],p10=r['p10'],
            accepted=r['status']=='accepted',exact_fg=r['exact_fg'],exact_four=r['exact_four'],
            exact_expanded=r['exact_expanded'],functional_verified=r.get('signature_flags',0)==7,
            false_accept=r['false_accept'],method='integer+FFT, public completion, Sage NTRU completion',
            timing_scope='prior recorded run, early stop plus Sage completion',round=r['round'],seconds=r['seconds'],
            integer_map_errors=r['integer_map_errors']))
    for r in read('falcon_512/evaluation.json'):
        rows.append(dict(scheme='Falcon-512',case=r['case'],key_id=r['key_id'],p01=r['p01'],p10=r['p10'],
            accepted=r['accepted'],exact_fg=r['exact_fg'],exact_four=r['exact_four'],
            exact_expanded=r['exact_expanded_payload'],functional_verified=r['functional_verified'],
            false_accept=r['false_accept'],method='encoded integers+FFT, public completion, native NTRU completion',
            timing_scope='new run, early stop plus native completion',round=r['round'],seconds=r['seconds'],
            integer_map_errors=r['integer_map_errors']))
    assert len(rows)==900
    summaries=[]
    for scheme in ['Antrag-512','Mitaka-512','Falcon-512']:
        for p10 in [.01,.05,.1]:
            group=[r for r in rows if r['scheme']==scheme and r['p10']==p10];n=len(group)
            assert n==100 and len({r['key_id'] for r in group})==100
            d=dict(scheme=scheme,p01=.001,p10=p10,cases=n,distinct_keys=100)
            for k in ['accepted','exact_fg','exact_four','exact_expanded','functional_verified','false_accept']:
                d[k]=sum(r[k] for r in group)
            k=d['exact_four'];d['four_exact_CP95_lower']=float(beta.ppf(.025,k,n-k+1)) if k else 0.
            d['four_exact_CP95_upper']=float(beta.ppf(.975,k+1,n-k)) if k<n else 1.
            summaries.append(d)
    csvwrite(ROOT/'tables/main_900_cases.csv',rows);csvwrite(ROOT/'tables/main_summary.csv',summaries)
    (ROOT/'tables/main_summary.json').write_text(json.dumps(summaries,indent=2)+'\n')
    # Success and its finite-sample uncertainty; the y axis includes zero.
    plt.rcParams.update({'font.family':'DejaVu Sans','font.size':10,'axes.spines.top':False,'axes.spines.right':False,
                         'svg.hashsalt':'ntru-three-schemes-v1','pdf.fonttype':42})
    colors=['#4477AA','#228833','#CC6677'];labels=['1%','5%','10%'];x=np.arange(3)
    fig,ax=plt.subplots(figsize=(8,4.4))
    for j,scheme in enumerate(['Antrag-512','Mitaka-512','Falcon-512']):
        a=[r for r in summaries if r['scheme']==scheme];ys=np.array([r['exact_four'] for r in a])
        lo=np.array([r['four_exact_CP95_lower']*100 for r in a]);up=np.array([r['four_exact_CP95_upper']*100 for r in a])
        xx=x+(j-1)*.24
        ax.bar(xx,ys,width=.22,color=colors[j],label=scheme,yerr=np.array([ys-lo,up-ys]),capsize=3)
        for u,v in zip(xx,ys):ax.text(u,v+1.5,f'{int(v)}/100',ha='center',fontsize=8)
    ax.set(xticks=x,xticklabels=labels,ylim=(0,113),ylabel='Exact four-polynomial recovery (%)',xlabel='p10 (1 to 0), with p01 = 0.1%')
    ax.legend(loc='lower left');ax.set_title('100 distinct keys per scheme; paired rates')
    fig.text(.5,-.01,'Error bars: exact 95% binomial intervals. Rates reuse keys; 900 cases are not 900 keys.',ha='center',fontsize=8)
    export(fig,'main_recovery_100_keys')
    ff=[r for r in rows if r['scheme']=='Falcon-512']
    fig,axes=plt.subplots(1,2,figsize=(9,3.8))
    for j,p in enumerate([.01,.05,.1]):
        g=[r for r in ff if r['p10']==p]
        axes[0].scatter(np.full(100,j)+np.linspace(-.13,.13,100),[r['integer_map_errors'] for r in g],s=9,alpha=.45,color=colors[j])
        axes[0].plot(j,np.mean([r['integer_map_errors'] for r in g]),'k_',ms=18,mew=2)
        counts={k:sum(r['round']==k for r in g) for k in range(5)}
        for k,v in counts.items():
            if v:axes[1].bar(k+(j-1)*.22,v,width=.21,label=f'p10={labels[j]}',color=colors[j])
    axes[0].axhline(0,color='#333333',lw=1,ls='--',label='After complete joint recovery: 0 errors')
    axes[0].set(xticks=x,xticklabels=labels,xlabel='p10',ylabel='Errors among 1024 f/g coefficients',title='Initial integer MAP errors')
    axes[0].legend(fontsize=7,loc='upper left')
    axes[1].set(xticks=range(1,5),xlabel='Accepted round',ylabel='Number of keys',title='Falcon early stopping')
    handles,labs=axes[1].get_legend_handles_labels(); unique=dict(zip(labs,handles));axes[1].legend(unique.values(),unique.keys(),fontsize=8)
    fig.tight_layout();export(fig,'falcon_errors_and_rounds')
    fig,ax=plt.subplots(figsize=(6.7,3.8));data=[[r['seconds'] for r in ff if r['p10']==p] for p in [.01,.05,.1]]
    ax.boxplot(data,tick_labels=labels,showmeans=True)
    ax.set(xlabel='p10, with p01 = 0.1%',ylabel='Recovery seconds per key',title='Falcon-512: 4 workers, 1 BLAS thread per worker')
    fig.text(.5,-.02,'Includes inference, completion and checks; excludes key generation and initial compilation.',ha='center',fontsize=8)
    export(fig,'falcon_runtime')
    stress=read('antrag_512/structure_stress_results.json')['samples'];sr=[]
    for p in [.01,.05,.1]:
        g=[r for r in stress if r['scenario']=='native_lines' and r['p10']==p]
        for method in ['joint64','public','structure']:
            sr.append(dict(p10=p,method=method,total=len(g),exact=sum(r['methods'][method]['fg_exact'] for r in g)))
    csvwrite(ROOT/'tables/antrag_correlated_ablation.csv',sr)
    fig,ax=plt.subplots(figsize=(7,4))
    for j,(method,label) in enumerate([('joint64','Original integer + FFT'),('public','Original candidates + public completion'),('structure','Full structure flow')]):
        g=[r for r in sr if r['method']==method];ys=[r['exact']/r['total']*100 for r in g]
        ax.bar(x+(j-1)*.25,ys,width=.23,label=label,color=colors[j])
        for u,r in zip(x+(j-1)*.25,g):ax.text(u,r['exact']/r['total']*100+1,f"{r['exact']}/{r['total']}",ha='center',fontsize=8)
    ax.set(xticks=x,xticklabels=labels,ylim=(0,112),xlabel='p10, with p01 = 0.1%',ylabel='Exact f/g recovery (%)',title='Antrag: stored native caches, 64-byte correlated errors')
    ax.legend(fontsize=8,loc='lower left');export(fig,'antrag_correlated_ablation')
    fail=[r for r in rows if not r['exact_four']]
    (ROOT/'tables/main_failures.json').write_text(json.dumps(fail,indent=2)+'\n')
    print(json.dumps({'main_cases':len(rows),'main_groups':len(summaries),'main_failures':len(fail),'figures':4}))

if __name__=='__main__':main()
