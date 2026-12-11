#!/usr/bin/env python3
"""Independent exact integer and analytic checks on generated reference keys."""
from pathlib import Path
import argparse,json
import numpy as np
ROOT=Path(__file__).resolve().parents[1]

def negamul(a,b):
    n=len(a)
    c=np.convolve(np.asarray(a,dtype=np.int64),np.asarray(b,dtype=np.int64))
    out=c[:n].copy(); out[:n-1]-=c[n:]
    return out

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--data',type=Path,default=ROOT/'data/keys.npz')
    p.add_argument('--output',type=Path,default=ROOT/'data/verification.json')
    args=p.parse_args()
    archive=np.load(args.data)
    data={k:archive[k] for k in archive.files}
    n,q,alpha=int(data['n']),int(data['q']),float(data['alpha'])
    count=len(data['f'])
    assert count>0 and n==512 and q==12289
    slots=np.arange(n//2)
    # Verify executable behavior, not the stale header comment in fft.c.
    j=np.array([int(f'{int(v):09b}'[::-1],2) for v in slots])
    E=np.exp(1j*np.pi*(2*j[:,None]+1)*np.arange(n)[None,:]/n)
    metrics={'keys':count,'n':n,'q':q,'alpha':alpha,'checks':{},'max_abs_errors':{}}
    for label,a,b in [('f','f','b10'),('g','g','b11'),('F','F','b20'),('G','G','b21')]:
        direct=data[a].astype(float) @ E.T
        stored=data[b][:,:n//2]+1j*data[b][:,n//2:]
        metrics['max_abs_errors']['direct_DFT_'+label]=float(np.max(np.abs(direct-stored)))
        assert np.max(np.abs(direct-stored))<1e-9
    counts={'public_relation':0,'ntru_identity':0,'annulus':0,'odd_f_g':0,
            'cache_duplicates':0,'finite_caches':0}
    for t in range(count):
        f,g,F,G,h=(data[k][t] for k in ['f','g','F','G','h'])
        counts['public_relation']+=int(np.all((negamul(h,f)-g)%q==0))
        determinant=negamul(f,G)-negamul(g,F)
        counts['ntru_identity']+=int(determinant[0]==q and np.all(determinant[1:]==0))
        counts['odd_f_g']+=int(np.sum(f)%2==1 and np.sum(g)%2==1)
        counts['cache_duplicates']+=int(np.array_equal(data['b10'][t],data['GSO_b10'][t]) and
                                        np.array_equal(data['b11'][t],data['GSO_b11'][t]))
        counts['finite_caches']+=int(all(np.all(np.isfinite(data[k][t])) for k in data
                                        if data[k].ndim==2 and data[k].dtype.kind=='f'))
    fhat=data['b10'][:,:n//2]+1j*data['b10'][:,n//2:]
    ghat=data['b11'][:,:n//2]+1j*data['b11'][:,n//2:]
    s=abs(fhat)**2+abs(ghat)**2
    valid=np.all((s>=q/alpha**2-1e-8)&(s<=q*alpha**2+1e-8),axis=1)
    counts['annulus']=int(np.sum(valid))
    metrics['checks']=counts
    assert all(v==count for v in counts.values())
    def complex_cache(k): return data[k][:,:n//2]+1j*data[k][:,n//2:]
    residuals={
        'GSO_b20':complex_cache('GSO_b20') + q*np.conj(ghat)/s,
        'GSO_b21':complex_cache('GSO_b21') - q*np.conj(fhat)/s,
        'beta10':complex_cache('beta10') - np.conj(fhat)/s,
        'beta11':complex_cache('beta11') - np.conj(ghat)/s,
        'beta20':q*complex_cache('beta20') + ghat,
        'beta21':q*complex_cache('beta21') - fhat,
        'sigma1_squared':data['sigma1'][:,:n//2]**2 - (1.7424*alpha**2*q/s-1.7424),
        'sigma2_squared':data['sigma2'][:,:n//2]**2 - (1.7424*alpha**2*s/q-1.7424),
    }
    for k,v in residuals.items():
        metrics['max_abs_errors'][k]=float(np.max(abs(v)))
        assert np.max(abs(v))<1e-8
    metrics['s_min']=float(s.min()); metrics['s_max']=float(s.max())
    metrics['annulus_lower']=q/alpha**2;metrics['annulus_upper']=q*alpha**2
    metrics['trials_mean']=float(data['trials'].mean())
    metrics['trials_max']=int(data['trials'].max())
    metrics['fg_absolute_max']=int(max(abs(data['f'].astype(int)).max(),abs(data['g'].astype(int)).max()))
    metrics['fg_variance']=float(np.concatenate([data['f'].ravel(),data['g'].ravel()]).var())
    args.output.parent.mkdir(parents=True,exist_ok=True)
    args.output.write_text(json.dumps(metrics,indent=2)+'\n')
    print(json.dumps(metrics,indent=2))
if __name__=='__main__':main()
