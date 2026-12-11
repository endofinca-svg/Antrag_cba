#!/usr/bin/env python3
"""Nontrivial checks of actual FFT convention, binary scoring, and refinement."""
from pathlib import Path
import numpy as np
from numba import set_num_threads
from float_codec import pop32,logchan,decode_fft_candidates,refine_candidates,coefficient_cost
from run_float_audit import inverse_fft
ROOT=Path(__file__).resolve().parents[1]

def main():
    set_num_threads(2)
    rng=np.random.default_rng(42819)
    for v in rng.integers(0,2**32,1000,dtype=np.uint32):assert pop32(v)==int(v).bit_count()
    logs=np.log([.05,.95,.001,.999])
    for _ in range(500):
        x,o=rng.integers(0,2**32,2,dtype=np.uint32)
        literal=0.
        for b in range(32):
            xb=(int(x)>>b)&1;ob=(int(o)>>b)&1
            literal+=logs[0 if xb and not ob else 1 if xb else 2 if ob else 3]
        assert abs(logchan(x,o,logs)-literal)<1e-10
    z=np.load(ROOT/'data/keys.npz');n=512;q=12289;alpha=1.15
    for cache,poly in [('b10','f'),('b11','g')]:
        assert np.max(abs(inverse_fft(z[cache])-z[poly]))<1e-10
    assert np.array_equal(z['b10'],z['GSO_b10']);assert np.array_equal(z['b11'],z['GSO_b11'])
    assert np.max(abs(q*z['beta21']-z['b10']))<1e-10
    assert np.max(abs(q*z['beta20']+z['b11']))<1e-10
    # Intact observed arrays must preserve enough precision to round all coefficients.
    for cache,dup,beta,poly,sign in [('b10','GSO_b10','beta21','f',1),('b11','GSO_b11','beta20','g',-1)]:
        vals,scores=decode_fft_candidates(z[cache][:2],z[dup][:2],z[beta][:2],q,alpha,.05,.001,sign=sign)
        assert np.array_equal(np.rint(inverse_fft(vals[...,0])),z[poly][:2])
        assert np.all(scores[...,:-1]>=scores[...,1:])
    # Refine must never increase its stated objective on arbitrary candidate data.
    m=16;K=5;inv=np.eye(m);values=rng.normal(0,2,(m,K));scores=-rng.uniform(0,4,(m,K));scores.sort(axis=1);scores=scores[:,::-1].copy()
    bc=rng.uniform(0,3,(m,256))
    before=coefficient_cost(values[:,0]@inv,bc,20.)-scores[:,0].sum()
    y,choice,moves=refine_candidates(values,scores,inv,bc,20.,3)
    after=coefficient_cost(y,bc,20.)-scores[np.arange(m),choice].sum()
    assert after<=before+1e-8
    print('PASS: bitcount, 32-bit likelihood, 240-key FFT inversion, duplicate/scaled identities, intact decoding, candidate ordering, objective monotonicity')
if __name__=='__main__':main()
