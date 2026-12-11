#!/usr/bin/env python3
"""Noisy caches -> diverse spectral candidates -> integer/byte consistency.

Fixed upper32 radius2, K=12, coordinate integrality weight20, three passes.
Evaluation keys never enter the decoder except through corrupted observations.
"""
from pathlib import Path
import argparse,csv,json,time,hashlib
import numpy as np
from numba import set_num_threads
from run_float_audit import flip_words,inverse_fft,pk_ok
from float_codec import decode_fft_candidates,refine_candidates
from hints import noise_bytes,prior_from_training,posterior_table
ROOT=Path(__file__).resolve().parents[1]

def main():
    ap=argparse.ArgumentParser();ap.add_argument('--start',type=int,default=100);ap.add_argument('--count',type=int,default=100)
    ap.add_argument('--p10',type=float,nargs='+',default=[.01,.05,.10]);ap.add_argument('--p01',type=float,default=.001)
    ap.add_argument('--seed',type=int,default=2026120217);ap.add_argument('--threads',type=int,default=4)
    ap.add_argument('--tag',default='test');ap.add_argument('--passes',type=int,default=3)
    ap.add_argument('--weight',type=float,default=20.);ap.add_argument('--candidates',type=int,default=12)
    ap.add_argument('--no-byte',action='store_true',help='ablation: suppress damaged-int8 likelihood')
    ap.add_argument('--data',type=Path,default=ROOT/'data/keys.npz')
    ap.add_argument('--train-data',type=Path,default=ROOT/'data/keys.npz')
    a=ap.parse_args();set_num_threads(a.threads)
    p=a.data;z=np.load(p);training=np.load(a.train_data);sl=slice(a.start,a.start+a.count)
    q=int(z['q']);alpha=float(z['alpha']);n=int(z['n']);rows=[];summaries=[];estimates={}
    inverse_rows=inverse_fft(np.eye(n))
    prior=prior_from_training(np.concatenate([training['f'][:100],training['g'][:100]],axis=-1))
    for p10 in a.p10:
        rng=np.random.default_rng(a.seed)
        names=['b10','b11','GSO_b10','GSO_b11','beta20','beta21']
        o={name:flip_words(z[name][sl],rng,p10,a.p01) for name in names}
        yf=noise_bytes(z['f'][sl],p10,a.p01,rng);yg=noise_bytes(z['g'][sl],p10,a.p01,rng)
        table=posterior_table(prior,p10,a.p01)
        t=time.perf_counter()
        vf,sf=decode_fft_candidates(o['b10'],o['GSO_b10'],o['beta21'],q,alpha,p10,a.p01,sign=1,K=a.candidates)
        vg,sg=decode_fft_candidates(o['b11'],o['GSO_b11'],o['beta20'],q,alpha,p10,a.p01,sign=-1,K=a.candidates)
        candidate_seconds=time.perf_counter()-t
        f_est=np.empty((a.count,n));g_est=np.empty((a.count,n));public=[];err=[]
        for i in range(a.count):
            tt=time.perf_counter()
            costf=np.zeros((n,256)) if a.no_byte else -np.log(table[yf[i].view(np.uint8)])
            costg=np.zeros((n,256)) if a.no_byte else -np.log(table[yg[i].view(np.uint8)])
            ef,cf,nf=refine_candidates(vf[i],sf[i],inverse_rows,costf,a.weight,a.passes)
            eg,cg,ng=refine_candidates(vg[i],sg[i],inverse_rows,costg,a.weight,a.passes)
            f_est[i]=ef;g_est[i]=eg;f=np.rint(ef).astype(np.int64);g=np.rint(eg).astype(np.int64)
            errors=int((f!=z['f'][a.start+i]).sum()+(g!=z['g'][a.start+i]).sum());err.append(errors)
            ok=pk_ok(f,g,z['h'][a.start+i],q);public.append(ok)
            rows.append({'key':a.start+i,'p10':p10,'p01':a.p01,'errors':errors,'pk_verified':ok,
              'changed_fft_scalars':nf+ng,'refine_seconds':time.perf_counter()-tt,
              'truth_fft_not_in_candidate_set':int((np.min(abs(vf[i]-z['b10'][a.start+i,:,None]),axis=-1)>.001).sum()+(np.min(abs(vg[i]-z['b11'][a.start+i,:,None]),axis=-1)>.001).sum())})
        elapsed=time.perf_counter()-t
        summary={'p10':p10,'p01':a.p01,'keys':a.count,'exact_fg_keys':int((np.array(err)==0).sum()),
           'pk_verified_keys':int(sum(public)),'coefficient_accuracy':float(1-np.sum(err)/(a.count*1024)),
           'median_errors':float(np.median(err)),'max_errors':int(max(err)),
           'candidate_seconds':candidate_seconds,'total_seconds':elapsed,'seconds_per_key':elapsed/a.count,
           'error_quantiles':np.quantile(err,[0,.25,.5,.75,.9,.99,1]).tolist()}
        summaries.append(summary);print(json.dumps(summary),flush=True)
        tag=f'p{p10:g}';estimates.update({tag+'_f':f_est,tag+'_g':g_est,tag+'_noisy_f':yf,tag+'_noisy_g':yg,tag+'_candidate_f':np.rint(f_est).astype(np.int64),tag+'_candidate_g':np.rint(g_est).astype(np.int64),tag+'_pk_verified':np.array(public,dtype=bool)})
    out=ROOT/'results';prefix=out/f'float_joint_{a.tag}'
    payload={'algorithm':'duplicate + beta2 upper32 radius2 candidates with coordinate integrality-byte refinement',
       'K':a.candidates,'no_byte':a.no_byte,'integrality_weight':a.weight,'passes':a.passes,'train_split':[0,100],
       'train_sha256':hashlib.sha256(a.train_data.read_bytes()).hexdigest(),'dataset_sha256':hashlib.sha256(p.read_bytes()).hexdigest(),'split':[a.start,a.start+a.count],
       'noise_seed':a.seed,'threads':a.threads,'summary':summaries}
    prefix.with_suffix('.json').write_text(json.dumps(payload,indent=2)+'\n')
    with prefix.with_suffix('.csv').open('w') as f:
        w=csv.DictWriter(f,fieldnames=list(rows[0]));w.writeheader();w.writerows(rows)
    np.savez_compressed(str(prefix)+'_estimates.npz',**estimates)
if __name__=='__main__':main()
