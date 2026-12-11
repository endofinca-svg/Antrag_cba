#!/usr/bin/env python3
"""Evaluate the fixed duplicate-plus-scaled-cache candidate decoder.
Uses public parameters and noisy caches only. Truth is used solely for scoring.
"""
from pathlib import Path
import argparse,csv,json,time,hashlib
import numpy as np
from numba import set_num_threads
from run_float_audit import flip_words,inverse_fft,pk_ok
from float_codec import decode_fft_scalar
ROOT=Path(__file__).resolve().parents[1]

def main():
    ap=argparse.ArgumentParser();ap.add_argument('--start',type=int,default=100);ap.add_argument('--count',type=int,default=100)
    ap.add_argument('--p10',type=float,nargs='+',default=[.01,.05,.10]);ap.add_argument('--p01',type=float,default=.001)
    ap.add_argument('--seed',type=int,default=2026120217);ap.add_argument('--threads',type=int,default=4)
    ap.add_argument('--tag',default='test');ap.add_argument('--data',type=Path,default=ROOT/'data/keys.npz')
    a=ap.parse_args();set_num_threads(a.threads)
    p=a.data;z=np.load(p);sl=slice(a.start,a.start+a.count)
    q=int(z['q']);alpha=float(z['alpha']);rows=[];summaries=[];estimates={}
    for p10 in a.p10:
        rng=np.random.default_rng(a.seed)
        names=['b10','b11','GSO_b10','GSO_b11','beta20','beta21']
        o={name:flip_words(z[name][sl],rng,p10,a.p01) for name in names}
        t=time.perf_counter()
        ff,gapf,hif=decode_fft_scalar(o['b10'],o['GSO_b10'],o['beta21'],q,alpha,p10,a.p01,sign=1)
        gg,gapg,hig=decode_fft_scalar(o['b11'],o['GSO_b11'],o['beta20'],q,alpha,p10,a.p01,sign=-1)
        elapsed=time.perf_counter()-t
        f_est=inverse_fft(ff);g_est=inverse_fft(gg)
        f=np.rint(f_est).astype(np.int64);g=np.rint(g_est).astype(np.int64)
        truthf=z['f'][sl];truthg=z['g'][sl];err=np.concatenate([f!=truthf,g!=truthg],axis=-1)
        public=[]
        for i in range(a.count):
            ok=pk_ok(f[i],g[i],z['h'][sl][i],q);public.append(ok)
            rows.append({'key':a.start+i,'p10':p10,'p01':a.p01,'errors':int(err[i].sum()),'pk_verified':ok,
              'fft_error_gt_1':int((abs(ff[i]-z['b10'][sl][i])>1).sum()+(abs(gg[i]-z['b11'][sl][i])>1).sum()),
              'max_fft_absolute_error':float(max(abs(ff[i]-z['b10'][sl][i]).max(),abs(gg[i]-z['b11'][sl][i]).max())),
              'min_gap':float(min(gapf[i].min(),gapg[i].min()))})
        summary={'p10':p10,'p01':a.p01,'keys':a.count,'exact_fg_keys':int((err.sum(axis=-1)==0).sum()),
           'pk_verified_keys':int(sum(public)),'coefficient_accuracy':float(1-err.mean()),
           'median_errors':float(np.median(err.sum(axis=-1))),'max_errors':int(err.sum(axis=-1).max()),
           'fft_rmse':float(np.sqrt((np.sum((ff-z['b10'][sl])**2)+np.sum((gg-z['b11'][sl])**2))/(a.count*1024))),
           'total_seconds':elapsed,'seconds_per_key':elapsed/a.count,
           'error_quantiles':np.quantile(err.sum(axis=-1),[0,.25,.5,.75,.9,.99,1]).tolist()}
        summaries.append(summary);print(json.dumps(summary),flush=True)
        tag=f'p{p10:g}';estimates.update({tag+'_f':f_est,tag+'_g':g_est,tag+'_fft_f':ff,tag+'_fft_g':gg,tag+'_gap_f':gapf,tag+'_gap_g':gapg,tag+'_candidate_f':f,tag+'_candidate_g':g,tag+'_pk_verified':np.array(public,dtype=bool)})
    out=ROOT/'results';out.mkdir(exist_ok=True);prefix=out/f'float_codec_{a.tag}'
    payload={'algorithm':'upper32 Hamming-radius2 around duplicate OR; joint likelihood with beta2; fixed Gaussian prior','dataset_sha256':hashlib.sha256(p.read_bytes()).hexdigest(),
       'split':[a.start,a.start+a.count],'noise_seed':a.seed,'threads':a.threads,'summary':summaries}
    prefix.with_suffix('.json').write_text(json.dumps(payload,indent=2)+'\n')
    with prefix.with_suffix('.csv').open('w') as f:
        w=csv.DictWriter(f,fieldnames=list(rows[0]));w.writeheader();w.writerows(rows)
    np.savez_compressed(str(prefix)+'_estimates.npz',**estimates)
if __name__=='__main__':main()
