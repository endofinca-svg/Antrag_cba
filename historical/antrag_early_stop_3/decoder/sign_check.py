"""Run original signing and verification on reconstructed local test objects.

This is a post-decoding functional check. It accepts no ground-truth secret key.
Use only finite, validated reconstructed objects: the unchanged reference signer
has an unbounded rejection loop and is not designed for arbitrary corrupt input.
"""
import argparse
import ctypes as ct
import hashlib
import json
from pathlib import Path
import subprocess

import numpy as np
from threadpoolctl import threadpool_limits

ROOT=Path(__file__).resolve().parent
SOURCE=ROOT/'bridge_source'
SOURCES=['sign.c','fft.c','fpr.c','poly.c','normaldist.c','samplerZ.c',
         'fips202.c','rng.c','shake.c','randombytes.c']
FIXED_MESSAGE=hashlib.sha256(b'Antrag expanded-key recovery functional check v1').digest()


def build():
    command=['cc','-std=gnu11','-O3','-march=native','-shared','-fPIC',
             '-Wl,-Bsymbolic','-I',str(SOURCE),str(ROOT/'sign_check.c')]
    command += [str(SOURCE/name) for name in SOURCES]
    command += ['-lm','-o',str(ROOT/'libsign_check.so')]
    subprocess.run(command,check=True)
    (ROOT/'sign_check_build.json').write_text(json.dumps({'command':command,
        'source_sha256':{name:hashlib.sha256((SOURCE/name).read_bytes()).hexdigest()
                         for name in SOURCES},
        'wrapper_sha256':hashlib.sha256((ROOT/'sign_check.c').read_bytes()).hexdigest()},indent=2))


class SignCheck:
    def __init__(self):
        lib=ROOT/'libsign_check.so'
        if not lib.exists():build()
        self.lib=ct.CDLL(str(lib))
        for name in ['object','signature','message']:
            fun=getattr(self.lib,'sign_check_'+name+'_size');fun.restype=ct.c_size_t
            setattr(self,name+'_size',int(fun()))
        self.lib.sign_check_record.argtypes=[ct.POINTER(ct.c_uint8),ct.c_size_t,
            ct.POINTER(ct.c_uint16),ct.POINTER(ct.c_uint8),ct.c_size_t,
            ct.POINTER(ct.c_uint8),ct.c_size_t,ct.POINTER(ct.c_uint8),ct.POINTER(ct.c_double)]
        self.lib.sign_check_record.restype=ct.c_int

    @staticmethod
    def ptr(array,ctype):return array.ctypes.data_as(ct.POINTER(ctype))

    def check(self,object_bytes,public_hint,seed=None,message=FIXED_MESSAGE):
        obj=np.ascontiguousarray(object_bytes,dtype=np.uint8).reshape(-1)
        hint=np.ascontiguousarray(public_hint,dtype=np.uint16).reshape(512)
        msg=np.frombuffer(message,dtype=np.uint8).copy()
        if len(obj)!=self.object_size or len(msg)!=self.message_size:
            raise ValueError('wrong object or message size')
        if seed is None:
            seed=hashlib.sha384(b'Antrag-local-sign-check-default-seed').digest()
        seed=np.frombuffer(seed,dtype=np.uint8).copy()
        sig=np.empty(self.signature_size,dtype=np.uint8);norm=ct.c_double()
        flags=self.lib.sign_check_record(self.ptr(obj,ct.c_uint8),len(obj),
            self.ptr(hint,ct.c_uint16),self.ptr(msg,ct.c_uint8),len(msg),
            self.ptr(seed,ct.c_uint8),len(seed),self.ptr(sig,ct.c_uint8),ct.byref(norm))
        if flags<0:raise RuntimeError(f'signature wrapper error {flags}')
        return {'verified':bool(flags&1),'changed_message_rejected':bool(flags&2),
                'oversized_signature_rejected':bool(flags&4),
                'signature_sha256':hashlib.sha256(sig).hexdigest(),
                'signature_norm_squared':float(norm.value),
                'object_sha256':hashlib.sha256(obj).hexdigest()}


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--results',type=Path)
    parser.add_argument('--output',type=Path,default=ROOT/'sign_check_results.json')
    parser.add_argument('--build-only',action='store_true')
    args=parser.parse_args()
    build()
    if args.build_only:return
    if args.results is None:parser.error('--results is required unless --build-only is used')
    result_bytes=args.results.read_bytes()
    result=json.loads(result_bytes)
    # Public data only, used to validate recovered objects, not to reconstruct them.
    public=np.load(ROOT/'data/real_keys.npz')['public_hint']
    from full_key import FullKey
    checks=[]
    with threadpool_limits(limits=1):
        bridge=FullKey('native');signer=SignCheck()
        for row in result['samples']:
            for method in ['public','structure']:
                decoded=row['methods'][method]
                if not decoded.get('accepted'):continue
                if not decoded.get('usable'):
                    checks.append({'scenario':row['scenario'],'setting':row['setting'],
                                   'key':row['key'],'method':method,'skipped':'algebraic checks failed'})
                    continue
                # Expand the stored recovered estimate, never the original secret.
                basis=np.asarray(decoded['coefficient_estimate'],dtype=np.int8)
                rebuilt=bridge.expand(basis)
                seed=hashlib.sha384(f"Antrag check {row['scenario']} {row['setting']} {row['key']} {method}".encode()).digest()
                check=signer.check(rebuilt['object'],public[row['key']],seed)
                checks.append({'scenario':row['scenario'],'setting':row['setting'],
                               'key':row['key'],'method':method,**check})
    output={'source_result':str(args.results),'source_result_sha256':hashlib.sha256(result_bytes).hexdigest(),
            'message_hex':FIXED_MESSAGE.hex(),'checks':checks,
            'attempted':sum('verified' in x for x in checks),
            'verified':sum(x.get('verified',False) for x in checks),
            'changed_message_rejected':sum(x.get('changed_message_rejected',False) for x in checks),
            'oversized_signature_rejected':sum(x.get('oversized_signature_rejected',False) for x in checks),
            'note':'Post-decoding original sign/verify; only public h is loaded from the source dataset.'}
    args.output.write_text(json.dumps(output,indent=2))
    print(json.dumps({k:v for k,v in output.items() if k!='checks'},indent=2))


if __name__=='__main__':main()
