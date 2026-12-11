#!/usr/bin/env python3
"""Produce publication-style figures directly from the measured JSON outputs."""
from pathlib import Path
import json
import numpy as np
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
ROOT=Path(__file__).resolve().parents[1]

def main():
    plt.rcParams.update({'font.size':10,'axes.spines.top':False,'axes.spines.right':False,
                         'pdf.fonttype':42,'savefig.dpi':180})
    rates=[.01,.05,.1]; colors=['#64748b','#22938d','#1e40af']
    lattice=json.loads((ROOT/'results/lattice_oracle.json').read_text())['summary']
    ftest=json.loads((ROOT/'results/float_joint_test.json').read_text())['summary']
    fconf=json.loads((ROOT/'results/float_joint_confirm.json').read_text())['summary']
    hc=[]
    for name in ['hints_confirm_summary.json','hints_confirm_tail_summary.json']:
        p=ROOT/'results'/name
        if p.exists():hc.extend(json.loads(p.read_text())['summary'])
    fig,axs=plt.subplots(1,3,figsize=(13.2,3.8),layout='constrained')
    ax=axs[0];x=np.arange(3);width=.25
    for k,(mode,label) in enumerate([('baseline','Byte score'),('hinge','Annular hinge'),('center','Energy-center heuristic')]):
        vals=[next((r['recovered'] for r in hc if r['p10']==p and r['mode']==mode),np.nan) for p in rates]
        b=ax.bar(x+(k-1)*width,vals,width,label=label,color=colors[k])
        ax.bar_label(b,fmt='%g',fontsize=9,padding=2)
    ax.set(xticks=x,xticklabels=['1%','5%','10%'],ylim=(0,105),xlabel='1-to-0 flip probability',ylabel='Exact recoveries / 100',title='Integer residuals: new confirmation keys')
    ax.legend(fontsize=8,loc='upper right')
    ax=axs[1];ds=[8,12,16,24,32,48];x=np.arange(len(ds))
    for p,color,label,dx in [(False,colors[0],'Plain',-.18),(True,colors[2],'Spectral pruning',.18)]:
        vals=[next(r['successes'] for r in lattice if r['d']==d and r['pruning']==p) for d in ds]
        ax.bar(x+dx,vals,.36,label=label,color=color)
    ax.set(xticks=x,xticklabels=ds,ylim=(0,105),xlabel='Remaining f dimension',ylabel='Exact recoveries / 100',title='Conditional on correct supplied hints')
    ax.legend(fontsize=8,loc='lower left')
    ax=axs[2];x=np.arange(3)
    for rows,dx,color,label in [(ftest,-.18,colors[0],'Initial test'),(fconf,.18,colors[2],'New confirmation')]:
        vals=[next(r['exact_fg_keys'] for r in rows if r['p10']==p) for p in rates]
        b=ax.bar(x+dx,vals,.36,color=color,label=label);ax.bar_label(b,padding=2)
    ax.set(xticks=x,xticklabels=['1%','5%','10%'],ylim=(0,111),xlabel='1-to-0 flip probability',ylabel='Exact recoveries / 100',title='Actual expanded-key caches + int8')
    ax.legend(fontsize=8,loc='lower left')
    out=ROOT/'figures';out.mkdir(exist_ok=True)
    fig.savefig(out/'recovery_overview.pdf',bbox_inches='tight');fig.savefig(out/'recovery_overview.png',bbox_inches='tight')
    plt.close(fig)
    # Pairwise node counts preserve censoring information; budget points marked.
    rows=json.loads((ROOT/'results/lattice_oracle.json').read_text())['rows']
    d16=[r for r in rows if r['d']==16]
    base={r['key_index']:r for r in d16 if not r['pruning']}
    spec={r['key_index']:r for r in d16 if r['pruning']}
    x=np.array([min(base[k]['nodes'],100000) for k in sorted(base)])
    y=np.array([min(spec[k]['nodes'],100000) for k in sorted(base)])
    fig,ax=plt.subplots(figsize=(5,4.5),layout='constrained')
    ax.loglog([1,100000],[1,100000],color='#94a3b8',linestyle='--')
    ax.scatter(x,y,s=20,c='#1e40af',alpha=.75)
    ax.set(xlabel='Plain enumeration nodes (cap 100,000)',ylabel='Spectral enumeration nodes (cap 100,000)',
           title='Paired 16-dimensional conditional experiment',xlim=(8,130000),ylim=(8,130000))
    fig.savefig(out/'lattice_paired_nodes.pdf');fig.savefig(out/'lattice_paired_nodes.png')
    plt.close(fig)
if __name__=='__main__':main()
