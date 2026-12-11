"""Mitaka adapter with fresh coefficient inputs in the actual double format."""
import ctypes as ct
import numpy as np
from adapters import Mitaka,bind,ptr,F64,U8,U16

class FreshMitaka(Mitaka):
    def __init__(self,n=512):
        super().__init__(n)
        self._expand=bind(self.lib,'ma_expand',[F64,U8],None)
        self._set_key=bind(self.lib,'ma_set_key',[F64,U16],None)

    def snapshot_new(self,coefficients,public_h):
        coeff=np.ascontiguousarray(coefficients,np.int64)
        raw=np.ascontiguousarray(coeff,np.float64)
        assert np.array_equal(raw.astype(np.int64),coeff)
        h=np.ascontiguousarray(public_h,np.uint16)
        self._set_key(ptr(raw,F64),ptr(h,U16))
        exported=np.empty((4,self.n),np.float64)
        obj=np.zeros(self.object_size,np.uint8)
        exported_h=np.empty(self.n,np.uint16)
        self._snap(ptr(exported,F64),ptr(obj,U8),ptr(exported_h,U16))
        assert np.array_equal(exported,raw) and np.array_equal(exported_h,h)
        return dict(coefficients=coeff,public_h=h,integer_storage=exported.view(np.uint8).ravel().copy(),
                    expanded_storage=obj)

    def expand(self,coefficients):
        c=np.ascontiguousarray(coefficients,np.float64)
        assert np.all(c==np.rint(c)) and np.all(np.abs(c)<2**53)
        obj=np.zeros(self.object_size,np.uint8)
        self._expand(ptr(c,F64),ptr(obj,U8))
        return obj
