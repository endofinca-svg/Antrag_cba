"""ctypes access to deterministic NTRU reconstruction and cache expansion.

Only f,g enter reconstruct(). It never reads stored ground-truth F,G or caches.
expand() is separate and accepts a specified basis for alternate-cache datasets.
"""
import ctypes as ct
from pathlib import Path
import numpy as np

ROOT=Path(__file__).resolve().parent
N=512
CACHE_NAMES=['b10','b11','b20','b21','GSO_b10','GSO_b11','GSO_b20','GSO_b21',
             'beta10','beta11','beta20','beta21','sigma1','sigma2']
FIELD_NAMES=['f','g','F','G']+CACHE_NAMES


class FullKey:
    def __init__(self, mode='native'):
        backend='native' if mode=='numpy' else mode
        path=ROOT/f'libbridge_{backend}.so'
        if not path.exists():
            from build_bridge import build
            build(backend)
        self.mode=mode
        self.lib=ct.CDLL(str(path))
        i8=ct.POINTER(ct.c_int8);f64=ct.POINTER(ct.c_double)
        u8=ct.POINTER(ct.c_uint8);u16=ct.POINTER(ct.c_uint16)
        self.lib.bridge_object_size.restype=ct.c_size_t
        self.object_size=self.lib.bridge_object_size()
        self.lib.bridge_offsets.argtypes=[ct.POINTER(ct.c_size_t)]
        offsets=(ct.c_size_t*18)(); self.lib.bridge_offsets(offsets)
        self.offsets=dict(zip(FIELD_NAMES,map(int,offsets)))
        self.lib.bridge_expand.argtypes=[i8,f64,u8]
        self.lib.bridge_expand.restype=ct.c_int
        self.lib.bridge_reconstruct.argtypes=[i8,i8,i8,f64,u16,u8]
        self.lib.bridge_reconstruct.restype=ct.c_int
        if mode=='numpy':
            self.lib.falcon_inner_FFT.argtypes=[f64,ct.c_uint]
            self.lib.falcon_inner_FFT.restype=None
            x=np.zeros(N,dtype=np.float64);x[1]=1.
            self.lib.falcon_inner_FFT(self.ptr(x,ct.c_double),9)
            roots=x[:N//2]+1j*x[N//2:]
            # Recover only the exact combinatorial permutation of the odd roots.
            # Actual NumPy evaluations do not call the original FFT.
            self.root_indices=(np.rint((np.angle(roots)*N/np.pi-1)/2).astype(int)%N)
            assert len(np.unique(self.root_indices))==N//2
            self.twist=np.exp(1j*np.pi*np.arange(N)/N)

    @staticmethod
    def ptr(array,ctype):
        return array.ctypes.data_as(ct.POINTER(ctype))

    def expand(self,coefficients):
        coefficients=np.ascontiguousarray(coefficients,dtype=np.int8).reshape(4,N)
        if self.mode=='numpy':
            return self._numpy_expand(coefficients)
        caches=np.empty((14,N),dtype=np.float64)
        raw=np.empty(self.object_size,dtype=np.uint8)
        status=self.lib.bridge_expand(self.ptr(coefficients,ct.c_int8),
            self.ptr(caches,ct.c_double),self.ptr(raw,ct.c_uint8))
        if status!=1: raise RuntimeError(f'bridge_expand failed: {status}')
        return {'coefficients':coefficients.copy(),'caches':caches,'object':raw}

    def _numpy_expand(self,coefficients):
        # NumPy FFT uses a distinct arithmetic path. Positive DFT and an input
        # twist evaluate X^512+1 roots, then permute to the reference layout.
        all_values=np.fft.ifft(coefficients.astype(float)*self.twist[None,:],axis=1)*N
        basis=all_values[:,self.root_indices]
        f,g,F,G=basis
        D1=f.real*f.real+f.imag*f.imag+g.real*g.real+g.imag*g.imag
        mu=(F*np.conj(f)+G*np.conj(g))/D1
        w2F=F-mu*f;w2G=G-mu*g
        D2=w2F.real*w2F.real+w2F.imag*w2F.imag+w2G.real*w2G.real+w2G.imag*w2G.imag
        beta1F=np.conj(f)/D1;beta1G=np.conj(g)/D1
        beta2F=np.conj(w2F)/D2;beta2G=np.conj(w2G)/D2
        values=[f,g,F,G,f.copy(),g.copy(),w2F,w2G,beta1F,beta1G,beta2F,beta2G]
        caches=np.empty((14,N),dtype=np.float64)
        for index,value in enumerate(values):
            caches[index,:N//2]=value.real
            caches[index,N//2:]=value.imag
        r2=1.32**2;S=r2*1.15**2*12289
        for index,D in [(12,D1),(13,D2)]:
            caches[index,:N//2]=np.sqrt(S/D-r2)
            caches[index,N//2:]=0.
        raw=np.concatenate([coefficients.view(np.uint8).ravel(),caches.view(np.uint8).ravel()])
        assert len(raw)==self.object_size
        return {'coefficients':coefficients.copy(),'caches':caches,'object':raw}

    def reconstruct(self,f,g):
        f=np.ascontiguousarray(f,dtype=np.int8).reshape(N)
        g=np.ascontiguousarray(g,dtype=np.int8).reshape(N)
        coefficients=np.empty((4,N),dtype=np.int8)
        caches=np.empty((14,N),dtype=np.float64)
        hint=np.empty(N,dtype=np.uint16)
        raw=np.empty(self.object_size,dtype=np.uint8)
        status=self.lib.bridge_reconstruct(self.ptr(f,ct.c_int8),self.ptr(g,ct.c_int8),
            self.ptr(coefficients,ct.c_int8),self.ptr(caches,ct.c_double),
            self.ptr(hint,ct.c_uint16),self.ptr(raw,ct.c_uint8))
        if status==0: return None
        if status!=1: raise RuntimeError(f'bridge_reconstruct failed: {status}')
        if self.mode=='numpy':
            answer=self._numpy_expand(coefficients)
            answer['public_hint']=hint
            return answer
        return {'coefficients':coefficients,'caches':caches,'public_hint':hint,'object':raw}
