#!/usr/bin/env python3
"""Actual ANT-RAG double-cache noise audit; no oracle repairs or key-dependent tuning.

b10/b11 and GSO_b10/GSO_b11 are exact duplicated FFT arrays in upstream.
OR has effective binary-channel rates p10**2 and 2*p01-p01**2.
Clipping uses only the public annular upper bound; it is an estimator, not a certificate.
"""
from pathlib import Path
import argparse, csv, json, hashlib, warnings
import numpy as np

ROOT=Path(__file__).resolve().parents[1]

def flip_words(values,rng,p10,p01):
    words=np.ascontiguousarray(values,dtype='<f8').view(np.uint64).copy()
    source=words.copy()
    for b in range(64):
        original=(source >> np.uint64(b)) & np.uint64(1)
        flips=rng.random(words.shape)<np.where(original!=0,p10,p01)
        words ^= flips.astype(np.uint64) << np.uint64(b)
    return words.view(np.float64)

def inverse_fft(stored):
    n=stored.shape[-1]; m=n//2
    # Executable upstream FFT convention, independently checked against DFT.
    js=np.array([int(f'{k:0{n.bit_length()-1}b}'[::-1],2) for k in range(m)])
    with np.errstate(invalid='ignore',over='ignore'):
        w=stored[...,:m]+1j*stored[...,m:]
    v=np.empty(stored.shape,dtype=np.complex128)
    v[...,js]=w; v[...,n-1-js]=np.conj(w)
    with np.errstate(invalid='ignore',over='ignore'):
        return (np.fft.fft(v,axis=-1)/n*np.exp(-1j*np.pi*np.arange(n)/n)).real

def spectrum_energy(f,g):
    m=f.shape[-1]//2
    with np.errstate(invalid='ignore',over='ignore'):
        return f[...,:m]**2+f[...,m:]**2+g[...,:m]**2+g[...,m:]**2

def pk_ok(f,g,h,q):
    n=len(f)
    c=np.convolve(f.astype(np.int64),h.astype(np.int64))
    out=c[:n].copy();out[:n-1]-=c[n:]
    return bool(np.all((out-g)%q==0))

def numeric_metrics(observed,true):
    w=np.ascontiguousarray(observed).view(np.uint64); z=np.ascontiguousarray(true).view(np.uint64)
    exponent_mask=np.uint64(0x7ff0000000000000)
    with np.errstate(invalid='ignore',over='ignore',divide='ignore'):
        rel=np.abs(observed-true)/np.maximum(np.abs(true),1e-300)
    return dict(exponent_changed=float(np.mean((w & exponent_mask)!=(z & exponent_mask))),
        sign_changed=float(np.mean((w>>np.uint64(63))!=(z>>np.uint64(63)))),
        float_nonfinite=float(np.mean(~np.isfinite(observed))),
        numeric_relative_error_gt_10pct=float(np.mean((rel>.1)|~np.isfinite(rel))),
        numeric_relative_error_gt_50pct=float(np.mean((rel>.5)|~np.isfinite(rel))),
        exact_word_intact=float(np.mean(w==z)))

def main():
    ap=argparse.ArgumentParser();ap.add_argument('--data',type=Path,default=ROOT/'data/keys.npz')
    ap.add_argument('--start',type=int,default=100);ap.add_argument('--count',type=int,default=100)
    ap.add_argument('--p10',type=float,nargs='+',default=[.01,.05,.10]);ap.add_argument('--p01',type=float,default=.001)
    ap.add_argument('--seed',type=int,default=2026120217)
    args=ap.parse_args(); z=np.load(args.data); sl=slice(args.start,args.start+args.count)
    n=int(z['n']);q=int(z['q']);alpha=float(z['alpha']);lo=q/alpha**2;hi=q*alpha**2
    truef=z['f'][sl];trueg=z['g'][sl];h=z['h'][sl]
    cleanf=z['b10'][sl];cleang=z['b11'][sl]
    assert np.array_equal(cleanf,z['GSO_b10'][sl]);assert np.array_equal(cleang,z['GSO_b11'][sl])
    assert np.max(abs(inverse_fft(cleanf)-truef))<1e-11
    assert np.max(abs(inverse_fft(cleang)-trueg))<1e-11
    true_s=spectrum_energy(cleanf,cleang);assert true_s.min()>=lo-1e-8 and true_s.max()<=hi+1e-8
    rows=[]; summaries=[];estimates={}; clip=lambda x:np.where(np.isfinite(x)&(abs(x)<=np.sqrt(hi)),x,0.)
    for p10 in args.p10:
        rng=np.random.default_rng(args.seed)
        names=['b10','b11','GSO_b10','GSO_b11','beta20','beta21']
        o={name:flip_words(z[name][sl],rng,p10,args.p01) for name in names}
        orf=(o['b10'].view(np.uint64)|o['GSO_b10'].view(np.uint64)).view(np.float64)
        org=(o['b11'].view(np.uint64)|o['GSO_b11'].view(np.uint64)).view(np.float64)
        methods={'raw':(o['b10'],o['b11']),'duplicate_or':(orf,org),
                 'duplicate_or_clip':(clip(orf),clip(org))}
        # Independent third numerical view is approximate, not a third duplicate.
        with np.errstate(over='ignore',invalid='ignore'):
            thirdf=q*o['beta21'];thirdg=-q*o['beta20']
        with warnings.catch_warnings():
            warnings.simplefilter('ignore',RuntimeWarning)
            for outname,arrs in [('f',[o['b10'],o['GSO_b10'],thirdf]),('g',[o['b11'],o['GSO_b11'],thirdg])]:
                stacked=np.stack(arrs);valid=np.isfinite(stacked)&(abs(stacked)<=np.sqrt(hi))
                median=np.nanmedian(np.where(valid,stacked,np.nan),axis=0)
                if outname=='f': mf=np.nan_to_num(median,nan=0.)
                else: mg=np.nan_to_num(median,nan=0.)
        methods['median3_clip']=(mf,mg)
        goodf=np.isfinite(orf)&(abs(orf)<=np.sqrt(hi));goodg=np.isfinite(org)&(abs(org)<=np.sqrt(hi))
        methods['duplicate_or_beta_fallback']=(np.where(goodf,orf,clip(thirdf)),np.where(goodg,org,clip(thirdg)))
        for method,(ff,gg) in methods.items():
            metrics=numeric_metrics(np.concatenate([ff,gg],axis=-1),np.concatenate([cleanf,cleang],axis=-1))
            s=spectrum_energy(ff,gg);inband=np.isfinite(s)&(s>=lo)&(s<=hi)
            f_est=inverse_fft(ff);g_est=inverse_fft(gg)
            with np.errstate(invalid='ignore',over='ignore'):
                f_round=np.rint(f_est);g_round=np.rint(g_est)
            correct=np.concatenate([f_round==truef,g_round==trueg],axis=-1)
            valid=np.all(np.isfinite(f_round)&(f_round>=-128)&(f_round<=127),axis=-1)&np.all(np.isfinite(g_round)&(g_round>=-128)&(g_round<=127),axis=-1)
            public=np.zeros(args.count,dtype=bool)
            for k in np.where(valid)[0]:public[k]=pk_ok(f_round[k].astype(np.int64),g_round[k].astype(np.int64),h[k],q)
            ef=np.clip(np.nan_to_num(f_est,nan=0,posinf=0,neginf=0),-1e300,1e300)
            eg=np.clip(np.nan_to_num(g_est,nan=0,posinf=0,neginf=0),-1e300,1e300)
            prefix=f'p{p10:g}_{method}'; estimates[prefix+'_f']=f_est;estimates[prefix+'_g']=g_est
            summary={'p10':p10,'p01':args.p01,'method':method,'keys':args.count,**metrics,
                 'annular_observation_in_band':float(inband.mean()),
                 'rounded_coefficient_accuracy':float(correct.mean()),
                 'exact_fg_keys':int(np.all(correct,axis=-1).sum()),'pk_verified_keys':int(public.sum()),
                 'int8_range_keys':int(valid.sum())}
            for width in [.05,.10,.20]:
                il=np.maximum(lo,s-width*q);iu=np.minimum(hi,s+width*q)
                nonempty=np.isfinite(il)&np.isfinite(iu)&(il<=iu)
                contains=nonempty&(true_s>=il)&(true_s<=iu)
                tag=f'interval_pm_{width:g}q'
                summary[tag+'_nonempty_rate']=float(nonempty.mean())
                summary[tag+'_conditional_coverage']=float(contains.sum()/max(1,nonempty.sum()))
                summary[tag+'_all_selected_contain_keys']=int(np.all(contains|~nonempty,axis=-1).sum())
            summaries.append(summary)
            for k in range(args.count):
                rows.append({'key':k+args.start,'p10':p10,'p01':args.p01,'method':method,
                    'correct_coefficients':int(correct[k].sum()),'exact_fg':bool(correct[k].all()),
                    'pk_verified':bool(public[k]),'int8_range':bool(valid[k]),
                    'annular_in_band_count':int(inband[k].sum()),
                    'nonfinite_double_count':int((~np.isfinite(ff[k])).sum()+(~np.isfinite(gg[k])).sum())})
    out=ROOT/'results';out.mkdir(exist_ok=True)
    payload={'dataset_sha256':hashlib.sha256(args.data.read_bytes()).hexdigest(),
      'split':[args.start,args.start+args.count],'noise_seed':args.seed,'alpha':alpha,'L':lo,'U':hi,
      'model':'independent asymmetric bit flips, exact all-64-bit IEEE754 corruption',
      'summary':summaries}
    (out/'float_summary.json').write_text(json.dumps(payload,indent=2)+'\n')
    with (out/'float_per_key.csv').open('w') as f:
        w=csv.DictWriter(f,fieldnames=list(rows[0]));w.writeheader();w.writerows(rows)
    np.savez_compressed(out/'float_estimates.npz',**estimates)
    for a in summaries:print(json.dumps(a))
if __name__=='__main__':main()
