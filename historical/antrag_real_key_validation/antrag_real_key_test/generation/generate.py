"""Generate actual Antrag-512 keygen_full outputs and verify algebra/cache data."""
import argparse
import ctypes as ct
import hashlib
import json
import os
from pathlib import Path
import platform
import subprocess
import time

import numpy as np

from build import COMMAND

ROOT = Path(__file__).resolve().parent
CACHE_NAMES = ['b10', 'b11', 'b20', 'b21', 'GSO_b10', 'GSO_b11', 'GSO_b20', 'GSO_b21',
               'beta10', 'beta11', 'beta20', 'beta21', 'sigma1', 'sigma2']


def load_library():
    lib = ct.CDLL(str(ROOT/'libantrag_full.so'))
    lib.generate_record.argtypes = [ct.POINTER(ct.c_uint8), ct.c_size_t,
        ct.POINTER(ct.c_int8), ct.POINTER(ct.c_double), ct.POINTER(ct.c_uint16), ct.POINTER(ct.c_double)]
    lib.generate_record.restype = ct.c_int
    lib.experiment_dimension.restype = ct.c_uint
    lib.experiment_modulus.restype = ct.c_uint
    lib.experiment_secret_key_size.restype = ct.c_size_t
    lib.falcon_inner_FFT.argtypes = [ct.POINTER(ct.c_double), ct.c_uint]
    lib.falcon_inner_FFT.restype = None
    lib.falcon_inner_iFFT.argtypes = [ct.POINTER(ct.c_double), ct.c_uint]
    lib.falcon_inner_iFFT.restype = None
    return lib


def negacyclic(a,b):
    full = np.convolve(a.astype(np.int64),b.astype(np.int64))
    out=full[:512].copy()
    out[:511]-=full[512:]
    return out


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--keys',type=int,default=120)
    parser.add_argument('--reuse-seeds',action='store_true',
                        help='Require and reuse the saved seed_material.npy; draw no new randomness')
    args=parser.parse_args()
    if not (ROOT/'libantrag_full.so').exists():
        subprocess.run(COMMAND,check=True)
    lib=load_library()
    assert lib.experiment_dimension()==512 and lib.experiment_modulus()==12289
    seeds_path=ROOT/'seed_material.npy'
    if seeds_path.exists():
        if not args.reuse_seeds:
            raise ValueError('Saved seed_material.npy exists. Use --reuse-seeds to reproduce it; existing seeds are protected.')
        seeds=np.load(seeds_path)
        assert seeds.shape==(args.keys,48), 'seed count differs from saved experiment'
    else:
        if args.reuse_seeds:
            raise ValueError('--reuse-seeds requires an existing seed_material.npy')
        seeds=np.frombuffer(os.urandom(args.keys*48),dtype=np.uint8).copy().reshape(args.keys,48)
        np.save(seeds_path,seeds)
    coeff=np.empty((args.keys,4,512),dtype=np.int8)
    cache=np.empty((args.keys,14,512),dtype=np.float64)
    hint=np.empty((args.keys,512),dtype=np.uint16)
    h_fft=np.empty((args.keys,512),dtype=np.float64)
    trials=np.empty(args.keys,dtype=np.int32)
    timings=[]
    energy_min=[]
    energy_max=[]
    started=time.monotonic()
    checks={'ntru_identity':0,'public_relation':0,'fft_cache_bit_exact':0,
            'first_row_gso_copy':0,'odd_coefficient_sums':0,'finite_caches':0,'spectral_bounds':0}
    for k in range(args.keys):
        before=time.monotonic()
        trials[k]=lib.generate_record(seeds[k].ctypes.data_as(ct.POINTER(ct.c_uint8)),48,
            coeff[k].ctypes.data_as(ct.POINTER(ct.c_int8)),cache[k].ctypes.data_as(ct.POINTER(ct.c_double)),
            hint[k].ctypes.data_as(ct.POINTER(ct.c_uint16)),h_fft[k].ctypes.data_as(ct.POINTER(ct.c_double)))
        timings.append(time.monotonic()-before)
        assert trials[k]>0
        f,g,F,G=coeff[k]
        lhs=negacyclic(f,G)-negacyclic(g,F)
        expected=np.zeros(512,dtype=np.int64);expected[0]=12289
        assert np.array_equal(lhs,expected)
        checks['ntru_identity']+=1
        assert np.all((negacyclic(hint[k],f)-g)%12289==0)
        checks['public_relation']+=1
        for j in range(4):
            values=coeff[k,j].astype(np.float64)
            lib.falcon_inner_FFT(values.ctypes.data_as(ct.POINTER(ct.c_double)),9)
            assert np.array_equal(values.view(np.uint64),cache[k,j].view(np.uint64))
        checks['fft_cache_bit_exact']+=1
        assert np.array_equal(cache[k,0:2].view(np.uint64),cache[k,4:6].view(np.uint64))
        checks['first_row_gso_copy']+=1
        assert f.astype(int).sum()%2==1 and g.astype(int).sum()%2==1
        checks['odd_coefficient_sums']+=1
        assert np.isfinite(cache[k]).all() and np.isfinite(h_fft[k]).all()
        checks['finite_caches']+=1
        energy=np.sum(cache[k,:2,:256]**2+cache[k,:2,256:]**2,axis=0)
        assert energy.min()>=12289/1.15**2-1e-8 and energy.max()<=12289*1.15**2+1e-8
        checks['spectral_bounds']+=1
        energy_min.append(float(energy.min()));energy_max.append(float(energy.max()))
        print(json.dumps({'key':k,'trials':int(trials[k]),'seconds':timings[-1],
                          'coefficient_std':float(coeff[k,:2].std()),'energy_min':energy_min[-1],'energy_max':energy_max[-1]}),flush=True)
    np.savez_compressed(ROOT/'real_keys.npz',coefficients=coeff,caches=cache,public_hint=hint,
                        public_fft=h_fft,trials=trials,seeds=seeds,cache_names=np.array(CACHE_NAMES),
                        f=coeff[:,0],g=coeff[:,1],F=coeff[:,2],G=coeff[:,3],b10=cache[:,0],b11=cache[:,1])
    metadata={'count':args.keys,'dimension':512,'modulus':12289,'alpha':1.15,
              'xi':1/3,'key_generation':'unmodified keygen_full from mti/antrag sources',
              'randomness':'48 independent os.urandom bytes per key, saved; adapter initializes original SHAKE and original PRNG; original randombytes is unchanged',
              'source_files_unchanged':True,'build_command':COMMAND,'compiler':subprocess.check_output(['cc','--version'],text=True).splitlines()[0],
              'platform':platform.platform(),'secret_key_size':int(lib.experiment_secret_key_size()),
              'total_seconds':time.monotonic()-started,'mean_keygen_seconds':float(np.mean(timings)),
              'mean_fg_trials':float(np.mean(trials)),'min_fg_trials':int(trials.min()),'max_fg_trials':int(trials.max()),
              'checks_passed':checks,'fg_mean':float(coeff[:,:2].mean()),'fg_std':float(coeff[:,:2].std()),
              'fg_min':int(coeff[:,:2].min()),'fg_max':int(coeff[:,:2].max()),
              'minimum_spectral_energy':min(energy_min),'maximum_spectral_energy':max(energy_max),
              'source_sha256':{p.name:hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted((ROOT/'source').iterdir())},
              'adapter_sha256':hashlib.sha256((ROOT/'adapter.c').read_bytes()).hexdigest(),
              'seed_material_sha256':hashlib.sha256(seeds_path.read_bytes()).hexdigest(),
              'key_data_sha256':hashlib.sha256((ROOT/'real_keys.npz').read_bytes()).hexdigest()}
    (ROOT/'generation_metadata.json').write_text(json.dumps(metadata,indent=2))
    print(json.dumps({'complete':args.keys,'metadata':metadata}),flush=True)


if __name__=='__main__':
    main()
