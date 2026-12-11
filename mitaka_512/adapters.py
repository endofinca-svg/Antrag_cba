"""Bindings to actual upstream storage and numerical routines."""
from pathlib import Path
import ctypes as ct
import math
import os
import numpy as np
from build import build_falcon,build_mitaka
ROOT=Path(__file__).resolve().parent
U8=ct.POINTER(ct.c_uint8);I8=ct.POINTER(ct.c_int8);U16=ct.POINTER(ct.c_uint16)
F64=ct.POINTER(ct.c_double)
def ptr(a,t): return a.ctypes.data_as(t)
def bind(lib,name,args,ret):
    f=getattr(lib,name);f.argtypes=args;f.restype=ret;return f
def negacyclic(a,b):
    a=np.asarray(a,dtype=np.int64);b=np.asarray(b,dtype=np.int64);n=len(a)
    c=np.convolve(a,b);v=c[:n].copy();v[:n-1]-=c[n:];return v
def center(a): return (np.asarray(a,dtype=np.int64)+6144)%12289-6144
def quiet_c_call(fun,*args):
    libc=ct.CDLL(None);libc.fflush(None)
    saved=os.dup(1);sink=os.open(os.devnull,os.O_WRONLY)
    try:
        os.dup2(sink,1)
        return fun(*args)
    finally:
        libc.fflush(None);os.dup2(saved,1);os.close(saved);os.close(sink)

class Falcon:
    def __init__(self,n=512,emulated=False):
        self.n=n;self.logn=n.bit_length()-1;self.lib=ct.CDLL(str(build_falcon(emulated)))
        for name in ['sk','pk','exp','tmp']:
            setattr(self,name+'_size',bind(self.lib,f'fa_{name}_size',[ct.c_uint],ct.c_size_t)(self.logn))
        self.fpr_size=bind(self.lib,'fa_fpr_size',[],ct.c_size_t)()
        self.native=bool(bind(self.lib,'fa_native',[],ct.c_int)())
        self.fg_bits=bind(self.lib,'fa_fg_bits',[ct.c_uint],ct.c_int)(self.logn)
        self.offset=8
        self._gen=bind(self.lib,'fa_generate',[ct.c_uint,U8,ct.c_size_t,U8,U8,U8,U8,I8,U16],ct.c_int)
        self._fft=bind(self.lib,'fa_fft',[F64,ct.c_uint,ct.c_int],None)
        self._solve=bind(self.lib,'fa_solve',[ct.c_uint,I8,I8,I8,U16],ct.c_int)
        self._expand=bind(self.lib,'fa_expand',[ct.c_uint,I8,U8],ct.c_int)
        self._sign=bind(self.lib,'fa_sign_check',[ct.c_uint,U8,U16],ct.c_int)
        self.matrix=None
    def snapshot(self,seed):
        seed=np.frombuffer(seed,dtype=np.uint8).copy()
        sk=np.zeros(self.sk_size,np.uint8);pk=np.zeros(self.pk_size,np.uint8)
        obj=np.zeros(self.exp_size,np.uint8);tmp=np.zeros(self.tmp_size,np.uint8)
        c=np.empty((4,self.n),np.int8);h=np.empty(self.n,np.uint16)
        status=self._gen(self.logn,ptr(seed,U8),len(seed),ptr(sk,U8),ptr(pk,U8),ptr(obj,U8),ptr(tmp,U8),ptr(c,I8),ptr(h,U16))
        if status: raise RuntimeError(('Falcon snapshot',status))
        off=bind(self.lib,'fa_payload_offset',[U8],ct.c_size_t)(ptr(obj,U8))
        assert off==self.offset
        return dict(coefficients=c,public_h=h,integer_storage=sk,expanded_storage=obj,
                    expansion_workspace=tmp,encoded_public_key=pk)
    def fft(self,a,inverse=False):
        a=np.array(a,np.float64,copy=True);self._fft(ptr(a,F64),self.logn,int(inverse));return a
    def basis_words(self,expanded):
        words=np.asarray(expanded,np.uint8)[self.offset:self.offset+32*self.n].view(np.uint64).reshape(4,self.n)
        # Unknowns are f,g; preserve the stored sign in -FFT(f) rather than
        # flipping the noisy sign bit under an asymmetric bit channel.
        return np.array([words[1],words[0]])
    def unpack_integer(self,storage):
        bits=np.unpackbits(np.asarray(storage,np.uint8)[1:],bitorder='big')
        v=bits[:2*self.n*self.fg_bits].reshape(2,self.n,self.fg_bits)
        weights=2**np.arange(self.fg_bits-1,-1,-1)
        return (v@weights).astype(np.uint64)
    def solve(self,f,g):
        f=np.ascontiguousarray(f,np.int8);g=np.ascontiguousarray(g,np.int8)
        c=np.empty((4,self.n),np.int8);h=np.empty(self.n,np.uint16)
        r=self._solve(self.logn,ptr(f,I8),ptr(g,I8),ptr(c,I8),ptr(h,U16))
        return None if r!=1 else (c,h)
    def expand(self,c):
        c=np.ascontiguousarray(c,np.int8);obj=np.zeros(self.exp_size,np.uint8)
        r=self._expand(self.logn,ptr(c,I8),ptr(obj,U8))
        return None if r else obj
    def sign_check(self,obj,h):
        return self._sign(self.logn,ptr(np.ascontiguousarray(obj,np.uint8),U8),ptr(np.ascontiguousarray(h,np.uint16),U16))
    def get_matrix(self):
        if self.matrix is None:
            self.matrix=np.column_stack([self.fft(a) for a in np.eye(self.n)])/math.sqrt(self.n/2)
        return self.matrix

class Mitaka:
    names=['b10','b11','b20','b21','GSO_b10','GSO_b11','GSO_b20','GSO_b21',
           'beta10','beta11','beta20','beta21','sigma1','sigma2']
    def __init__(self,n=512):
        self.n=n;self.lib=ct.CDLL(str(build_mitaka(n)));self.offset=0
        self.object_size=bind(self.lib,'ma_object_size',[],ct.c_size_t)()
        self.fpr_size=bind(self.lib,'ma_fpr_size',[],ct.c_size_t)()
        self.sigma_square=bind(self.lib,'ma_sigma_square',[],ct.c_double)()
        offsets=(ct.c_size_t*14)();bind(self.lib,'ma_offsets',[ct.POINTER(ct.c_size_t)],None)(offsets)
        self.offsets=dict(zip(self.names,map(int,offsets)))
        self._snap=bind(self.lib,'ma_snapshot',[F64,U8,U16],None)
        self._fft=bind(self.lib,'ma_fft',[F64,ct.c_int],None)
        self._expand=bind(self.lib,'ma_expand',[I8,U8],None)
        self._sign=bind(self.lib,'ma_sign_check',[U8,U16],ct.c_int)
        self.matrix=None
    def snapshot(self):
        raw=np.empty((4,self.n),np.float64);obj=np.zeros(self.object_size,np.uint8);h=np.empty(self.n,np.uint16)
        self._snap(ptr(raw,F64),ptr(obj,U8),ptr(h,U16))
        assert np.all(raw==np.rint(raw))
        # Reference arrays are recorded in their actual 64-bit double encoding.
        return dict(coefficients=raw.astype(np.int16),public_h=h,integer_storage=raw.view(np.uint8).ravel().copy(),
                    expanded_storage=obj)
    def fft(self,a,inverse=False):
        a=np.array(a,np.float64,copy=True);self._fft(ptr(a,F64),int(inverse));return a
    def basis_words(self,obj):
        return np.asarray(obj,np.uint8)[:16*self.n].view(np.uint64).reshape(2,self.n).copy()
    def unpack_integer(self,storage):
        return np.asarray(storage,np.uint8)[:16*self.n].view(np.uint64).reshape(2,self.n).copy()
    def expand(self,c):
        c=np.ascontiguousarray(c,np.int8);obj=np.zeros(self.object_size,np.uint8)
        self._expand(ptr(c,I8),ptr(obj,U8));return obj
    def sign_check(self,obj,h):
        return quiet_c_call(self._sign,ptr(np.ascontiguousarray(obj,np.uint8),U8),ptr(np.ascontiguousarray(h,np.uint16),U16))
    def get_matrix(self):
        if self.matrix is None:
            self.matrix=np.column_stack([self.fft(a) for a in np.eye(self.n)])/math.sqrt(self.n/2)
        return self.matrix
