#!/usr/bin/env python3
"""Build a wrapper around pinned upstream ANT-RAG and export genuine fixtures."""
from pathlib import Path
import argparse, hashlib, json, platform, subprocess
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
CACHES = ['b10','b11','b20','b21','GSO_b10','GSO_b11','GSO_b20','GSO_b21',
          'beta10','beta11','beta20','beta21','sigma1','sigma2']
def main():
    p=argparse.ArgumentParser()
    p.add_argument('--count',type=int,default=240)
    p.add_argument('--seed',default='antrag-coldboot-20261202-v1')
    p.add_argument('--output',type=Path,default=ROOT/'data/keys.npz')
    a=p.parse_args()
    vendor=ROOT/'vendor/antrag'
    manifest_path=ROOT/'vendor/SOURCE_VERSION.json'
    if manifest_path.exists():
        manifest=json.loads(manifest_path.read_text())
        for name,digest in manifest['sha256'].items():
            if hashlib.sha256((vendor/name).read_bytes()).hexdigest()!=digest:
                raise RuntimeError('Pinned upstream source modified: '+name)
        commit=manifest['commit']
    else:
        commit=subprocess.check_output(['git','-C',str(vendor),'rev-parse','HEAD'],text=True).strip()
    binary=ROOT/'build/generate_keys'
    binary.parent.mkdir(exist_ok=True)
    # No source changes to upstream. The wrapper seeds its existing PRNG.
    srcs=[str(x) for x in vendor.glob('*.c') if x.name not in {'main.c','benchmarks.c','cpucycles.c'}]
    command=['gcc','-O2','-std=gnu11','-fno-strict-aliasing','-I',str(vendor),
             str(ROOT/'src/generate_keys.c'),*srcs,'-lm','-o',str(binary)]
    subprocess.run(command,check=True)
    a.output.parent.mkdir(parents=True,exist_ok=True)
    raw=a.output.with_suffix('.bin')
    subprocess.run([str(binary),str(raw.with_suffix('')),str(a.count),a.seed],check=True)
    dtype=np.dtype([(k,'i1',(512,)) for k in ['f','g','F','G']]+
                   [(k,'<f8',(512,)) for k in CACHES]+
                   [('h','<u2',(512,)),('trials','<i4')])
    assert dtype.itemsize == 59392+1024+4
    records=np.fromfile(raw,dtype=dtype)
    assert len(records)==a.count
    arrays={k:records[k].copy() for k in dtype.names}
    arrays.update(n=np.int64(512),q=np.int64(12289),alpha=np.float64(1.15))
    np.savez_compressed(a.output,**arrays)
    meta={'repository':'https://github.com/mti/antrag',
          'commit':commit,
          'seed':a.seed,'count':a.count,'n':512,'q':12289,'alpha':1.15,
          'raw_layout':'2048 int8 bytes; 14*512 little-endian float64; 512 little-endian uint16 h; little-endian int32 trials',
          'secret_key_bytes':59392,'cache_order':CACHES,
          'seed_rule':'SHAKE256(UTF8(seed) || uint32_le(key_index)), initialized into upstream PRNG',
          'compiler':subprocess.check_output(['gcc','--version'],text=True).splitlines()[0],
          'command':command,'platform':platform.platform(),
          'npz_sha256':hashlib.sha256(a.output.read_bytes()).hexdigest(),
          'raw_sha256':hashlib.sha256(raw.read_bytes()).hexdigest()}
    a.output.with_suffix('.metadata.json').write_text(json.dumps(meta,indent=2)+'\n')
    print(json.dumps(meta,indent=2))
if __name__=='__main__': main()
