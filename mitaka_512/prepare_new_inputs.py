"""Convert every new Sage key to C precomputed-array format and corrupt storage."""
from pathlib import Path
import argparse
import ctypes as ct
import hashlib
import json
import os
import subprocess
import numpy as np
from fresh_adapter import FreshMitaka
from adapters import Falcon,negacyclic,ptr,U16,U8

ROOT=Path(__file__).resolve().parent

def corrupt(raw,p01,p10,seed):
    raw=np.asarray(raw,np.uint8).ravel()
    bits=np.unpackbits(raw,bitorder='little')
    rng=np.random.default_rng(int(seed,16))
    mask=rng.random(len(bits))<np.where(bits,p10,p01)
    noisy=np.packbits(bits^mask,bitorder='little')
    n0=int(np.count_nonzero(bits==0));n1=len(bits)-n0
    return noisy,dict(bits=len(bits),zero_bits=n0,one_bits=n1,
                      flips_01=int(np.count_nonzero(mask&(bits==0))),
                      flips_10=int(np.count_nonzero(mask&(bits==1))))

def c_array(name,values):
    values=list(map(int,values))
    lines=[', '.join(str(x) for x in values[i:i+16]) for i in range(0,len(values),16)]
    return f'double {name}[512] = {{\n  '+',\n  '.join(lines)+'\n};\n'

def run(count):
    for d in ['inputs','evaluation_only','c_keys','noise_metadata','build/c_keys']:(ROOT/d).mkdir(exist_ok=True,parents=True)
    adapter=FreshMitaka();solver=Falcon();catalog=[];audits=[]
    B=adapter.get_matrix()
    orth=float(np.max(np.abs(B.T@B-np.eye(512))))
    assert orth<1e-12
    for i in range(count):
        record=json.loads((ROOT/'generation'/f'key_{i:03d}.json').read_text())
        c=np.asarray(record['coefficients'],np.int64);h=np.asarray(record['public_h'],np.uint16)
        ctext='/* Fresh Sage Mitaka-512 key '+str(i)+'. Research test data. */\n'
        for name,a in zip(['b10','b11','b20','b21','h'],[*c,h]):ctext+=c_array('precomp_'+name,a)
        cpath=ROOT/'c_keys'/f'key_{i:03d}.c';cpath.write_text(ctext)
        library=ROOT/'build/c_keys'/f'key_{i:03d}.so'
        subprocess.run(['cc','-O2','-shared','-fPIC',str(cpath),'-o',str(library)],check=True,capture_output=True)
        compiled=ct.CDLL(str(library))
        from_C=np.array([np.ctypeslib.as_array((ct.c_double*512).in_dll(compiled,'precomp_'+name))
                         for name in ['b10','b11','b20','b21']])
        from_C_h=np.ctypeslib.as_array((ct.c_double*512).in_dll(compiled,'precomp_h')).copy()
        assert np.array_equal(from_C,c) and np.array_equal(from_C_h,h)
        clean=adapter.snapshot_new(from_C,from_C_h)
        det=negacyclic(c[0],c[3])-negacyclic(c[1],c[2])
        assert det[0]==12289 and not np.any(det[1:])
        assert not np.any((negacyclic(h,c[0])-c[1])%12289)
        assert np.array_equal(clean['integer_storage'].view(np.float64).reshape(4,512),c)
        basis=clean['expanded_storage'][:4*512*8].view(np.float64).reshape(4,512)
        assert all(np.array_equal(adapter.fft(c[k]).view(np.uint64),basis[k].view(np.uint64)) for k in range(4))
        objwords=clean['expanded_storage'].view(np.uint64).reshape(14,512)
        assert np.array_equal(objwords[:2],objwords[4:6])
        assert np.all(np.isfinite(clean['expanded_storage'].view(np.float64)))
        flags=adapter.sign_check(clean['expanded_storage'],h)
        assert flags==7,(i,'original signature validation',flags)
        # Diagnostic only, never filters this batch or populates the decoder.
        old=solver.solve(c[0],c[1])
        old_works=old is not None
        old_exact=bool(old_works and np.array_equal(old[0],c))
        np.savez_compressed(ROOT/'evaluation_only'/f'mitaka_key_{i:03d}.npz',**clean)
        seedpath=ROOT/'noise_metadata'/f'seeds_{i:03d}.json'
        if seedpath.exists():seeds=json.loads(seedpath.read_text())
        else:
            seeds={name:os.urandom(16).hex() for name in ['integer','expanded']}
            seedpath.write_text(json.dumps(seeds,indent=2))
        for ri,p10 in enumerate([.01,.05,.1]):
            p01=.001
            ni,ai=corrupt(clean['integer_storage'],p01,p10,seeds['integer'])
            nf,af=corrupt(clean['expanded_storage'],p01,p10,seeds['expanded'])
            case=f'mitaka_512_k{i:03d}_r{ri}_integer_fft'
            inputpath=ROOT/'inputs'/f'{case}.npz'
            if inputpath.exists():
                with np.load(inputpath) as existing:
                    assert np.array_equal(existing['integer_storage'],ni)
                    assert np.array_equal(existing['expanded_storage'],nf)
                    assert np.array_equal(existing['public_h'],h)
            else:
                np.savez_compressed(inputpath,integer_storage=ni,expanded_storage=nf,public_h=h)
            entry=dict(case=case,scheme='mitaka',n=512,mode='integer_fft',p01=p01,p10=p10,
                       sample=i,evaluation_key=i)
            catalog.append(entry)
            (ROOT/'noise_metadata'/f'{case}.json').write_text(json.dumps(dict(integer=ai,expanded=af),indent=2))
        audits.append(dict(key_id=i,exact_ntru=True,exact_public_relation=True,
                           C_source_compiled_and_arrays_checked=True,
                           exact_integer_export=True,four_fft_blocks_bit_exact=True,
                           first_row_gso_copy_exact=True,all_cache_finite=True,
                           original_signature_flags=flags,quality=record['quality'],
                           original_falcon_completion_works=old_works,
                           original_falcon_completion_exact_four=old_exact,
                           fg_parities=[int(a.sum()%2) for a in c[:2]],
                           coefficient_max_abs=record['coefficient_max_abs'],
                           fg_sha256=hashlib.sha256(c[:2].tobytes()).hexdigest()))
        print(json.dumps(audits[-1]),flush=True)
    assert len({a['fg_sha256'] for a in audits})==count
    (ROOT/'catalog.json').write_text(json.dumps(catalog,indent=2))
    (ROOT/'input_audit.json').write_text(json.dumps(dict(distinct_keys=count,cases=len(catalog),
        orthogonality_max_error=orth,paired_uniform_noise_across_rates=True,
        C_layout='four double[512] integer-valued arrays; 14 double[512] expanded arrays',
        observations_consumed='first two integer arrays and first two FFT arrays; intact public key',
        keys=audits),indent=2))

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--count',type=int,default=100)
    run(p.parse_args().count)
