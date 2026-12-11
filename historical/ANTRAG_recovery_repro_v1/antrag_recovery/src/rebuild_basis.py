#!/usr/bin/env python3
"""Validate full secret key rebuild from known f,g, never from stored F,G."""
from pathlib import Path
import json, subprocess
import numpy as np
from verify_keys import negamul
from generate_keys import CACHES
ROOT=Path(__file__).resolve().parents[1]
def main():
    vendor=ROOT/'vendor/antrag';build=ROOT/'build';build.mkdir(exist_ok=True)
    srcs=[str(x) for x in vendor.glob('*.c') if x.name not in
          {'main.c','benchmarks.c','cpucycles.c','keygen.c'}]
    command=['gcc','-O2','-std=gnu11','-fno-strict-aliasing','-I',str(vendor),
             str(ROOT/'src/rebuild_basis.c'),*srcs,'-lm','-o',str(build/'rebuild_basis')]
    subprocess.run(command,check=True)
    archive=np.load(ROOT/'data/keys.npz'); data={k:archive[k] for k in archive.files}
    # Held-out split. Only f,g are passed to C, not ground-truth F,G or any caches.
    start,stop=100,200
    fg=np.stack([data['f'][start:stop],data['g'][start:stop]],axis=1)
    input_path=build/'rebuild_input_fg.bin';output_path=build/'rebuild_output.bin'
    fg.tofile(input_path)
    subprocess.run([str(build/'rebuild_basis'),str(input_path),str(output_path)],check=True)
    dtype=np.dtype([(k,'i1',(512,)) for k in ['f','g','F','G']]+
                   [(k,'<f8',(512,)) for k in CACHES]+
                   [('h','<u2',(512,)),('signature_verified','<i4')])
    out=np.fromfile(output_path,dtype=dtype);assert len(out)==stop-start
    count=stop-start; q=12289
    ntru_ok=0
    for row in out:
        delta=negamul(row['f'],row['G'])-negamul(row['g'],row['F'])
        ntru_ok+=int(delta[0]==q and np.all(delta[1:]==0))
    r={'keys':count,'split':[start,stop],'input_to_rebuilder':'f,g only; no F,G/cache input',
       'ntru_identity':ntru_ok,'valid_signatures':int(out['signature_verified'].sum()),
       'public_keys_identical':int(np.all(out['h']==data['h'][start:stop],axis=1).sum()),
       'F_G_identical':int((np.all(out['F']==data['F'][start:stop],axis=1)&
                           np.all(out['G']==data['G'][start:stop],axis=1)).sum()),
       'cache_bitwise_identical_keys':int(np.logical_and.reduce([
           np.all(out[k].view(np.uint64)==data[k][start:stop].view(np.uint64),axis=1)
           for k in CACHES]).sum()),
       'compiler_command':command,
       'scope':'Conditional on exact f,g recovery; this is not an additional cold-boot success-rate experiment.'}
    assert all(r[k]==count for k in ['ntru_identity','valid_signatures','public_keys_identical','F_G_identical','cache_bitwise_identical_keys'])
    (ROOT/'data/rebuild_verification.json').write_text(json.dumps(r,indent=2)+'\n')
    print(json.dumps(r,indent=2))
if __name__=='__main__':main()
