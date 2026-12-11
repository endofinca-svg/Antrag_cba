"""Read-only integrity and independent algebra/ground-truth checks."""
from pathlib import Path
import argparse,hashlib,json
import numpy as np
ROOT=Path(__file__).resolve().parent
def read(p):return json.loads((ROOT/p).read_text())
def conv(a,b):
    d=np.convolve(np.asarray(a,np.int64),np.asarray(b,np.int64));v=d[:512].copy();v[:511]-=d[512:];return v
def algebra(c,h):
    d=conv(c[0],c[3])-conv(c[1],c[2]);assert d[0]==12289 and not np.any(d[1:])
    assert not np.any((conv(h,c[0])-c[1])%12289)
    assert not np.any((conv(h,c[2])-c[3])%12289)
def check():
    result={};manifest=ROOT/'MANIFEST.sha256.json'
    if manifest.exists():
        hashes=json.loads(manifest.read_text())
        bad=[name for name,digest in hashes.items() if not (ROOT/name).exists() or hashlib.sha256((ROOT/name).read_bytes()).hexdigest()!=digest]
        assert not bad,bad[:10];result['sha256_files']=len(hashes)
    counts={}
    for scheme in ['mitaka','falcon']:
        p=ROOT/f'{scheme}_512';catalog=json.loads((p/'catalog.json').read_text());assert len(catalog)==300
        distinct=set()
        for e in catalog:
            idx=e.get('sample',e.get('key_id'));distinct.add(idx)
            name=f'mitaka_key_{idx:03}.npz' if scheme=='mitaka' else f'key_{idx:03}.npz'
            with np.load(p/'evaluation_only'/name) as z:c=z['coefficients'];h=z['public_h'];exp=z['expanded_storage']
            r=json.loads((p/'results'/f"{e['case']}.json").read_text());assert r['status']=='accepted'
            with np.load(p/'results'/f"{e['case']}_recovered.npz") as z:
                rc=z['coefficients'];re=z['expanded_storage']
            assert np.array_equal(rc,c);assert np.array_equal(re,exp);algebra(rc,h)
            assert r['trace'][-1]['verification']['signature_flags']==7
            with np.load(p/'inputs'/f"{e['case']}.npz") as z:
                assert set(z.files)=={'integer_storage','expanded_storage','public_h'}
        assert len(distinct)==100;counts[scheme]=len(catalog)
    a=read('antrag_512/structure_main_results.json')['samples'];assert len(a)==300
    with np.load(ROOT/'antrag_512/data/real_keys.npz') as z:
        for r in a:
            for method in ['public','structure']:
                c=np.asarray(r['methods'][method]['coefficient_estimate'],np.int64)
                assert np.array_equal(c,z['coefficients'][r['key']]);algebra(c,z['public_hint'][r['key']])
    assert len({r['key'] for r in a})==100;counts['antrag']=len(a)
    signatures=read('antrag_512/structure_main_sign_check.json')['checks']
    assert len(signatures)==600
    assert all(all(s[k] for k in ['verified','changed_message_rejected','oversized_signature_rejected']) for s in signatures)
    assert all(r['methods'][m]['object_exact'] for r in a for m in ['public','structure'])
    result.update(main_cases_checked=sum(counts.values()),counts=counts,exact_four_and_public_relations=True,
                  antrag_saved_signature_checks=600,
                  note='Saved outputs and signatures checked; fresh signing/re-expansion is performed by the smoke/reproduction commands')
    print(json.dumps(result,indent=2))
if __name__=='__main__':check()
