"""Snapshot actual upstream buffers; then corrupt bytes in a separate stage."""
from pathlib import Path
import argparse,hashlib,json
import numpy as np
from adapters import Falcon,Mitaka,negacyclic
ROOT=Path(__file__).resolve().parent
def corrupt(raw,p01,p10,seed):
    raw=np.asarray(raw,np.uint8).ravel();bits=np.unpackbits(raw,bitorder='little')
    rng=np.random.default_rng(seed);mask=rng.random(len(bits))<np.where(bits,p10,p01)
    return np.packbits(bits^mask,bitorder='little')
def run(count=20):
    (ROOT/'inputs').mkdir(exist_ok=True);(ROOT/'evaluation_only').mkdir(exist_ok=True)
    f=Falcon();m=Mitaka();catalog=[];audits=[]
    for scheme,adapter in [('falcon',f),('mitaka',m)]:
        for sample in range(count):
            if scheme=='falcon':
                seed=hashlib.sha256(f'falcon-transfer-v1-key-{sample}'.encode()).digest()
                clean=adapter.snapshot(seed);key_id=sample
            else:
                clean=adapter.snapshot();key_id=0
            target=ROOT/f'evaluation_only/{scheme}_key_{key_id:03}.npz'
            if not target.exists():np.savez_compressed(target,**clean)
            c=clean['coefficients'];h=clean['public_h']
            d=negacyclic(c[0],c[3])-negacyclic(c[1],c[2])
            assert d[0]==12289 and not np.any(d[1:])
            assert not np.any((negacyclic(h,c[0])-c[1])%12289)
            if sample==0:
                B=adapter.get_matrix()
                words=adapter.basis_words(clean['expanded_storage'])
                expected=np.array([adapter.fft(c[0])*(-1 if scheme=='falcon' else 1),adapter.fft(c[1])])
                assert np.array_equal(words,expected.view(np.uint64))
                integer=adapter.unpack_integer(clean['integer_storage'])
                if scheme=='falcon':
                    assert np.array_equal(integer,c[:2].astype(int)&((1<<adapter.fg_bits)-1))
                    assert np.array_equal(clean['expansion_workspace'][:4*512],c.astype(np.int8).view(np.uint8).ravel())
                else:assert np.array_equal(integer,c[:2].astype(np.float64).view(np.uint64))
                solved=f.solve(c[0],c[1]);assert solved is not None
                rebuilt=adapter.expand(solved[0]);flags=adapter.sign_check(rebuilt,h);assert flags==7
                audits.append(dict(scheme=scheme,n=512,fpr_bytes=adapter.fpr_size,
                    integer_storage_bytes=len(clean['integer_storage']),expanded_storage_bytes=len(clean['expanded_storage']),
                    fft_mapping_bit_exact=True,integer_mapping_exact=True,
                    orthogonality_error=float(np.max(np.abs(B.T@B-np.eye(512)))),
                    original_ntru_exact=True,original_public_relation=True,
                    reconstructed_sign_flags=flags,original_FG_reproduced=bool(np.array_equal(solved[0],c))))
            for rate_index,p10 in enumerate([.01,.05,.1]):
                p01=.001;scheme_id=0 if scheme=='falcon' else 1
                noisy_exp=corrupt(clean['expanded_storage'],p01,p10,np.random.SeedSequence([26012008,scheme_id,sample,0]))
                noisy_int=corrupt(clean['integer_storage'],p01,p10,np.random.SeedSequence([26012008,scheme_id,sample,1]))
                for mode in ['integer_fft','fft_only']:
                    case=f'{scheme}_512_s{sample:03}_r{rate_index}_{mode}'
                    obs=dict(expanded_storage=noisy_exp,public_h=h)
                    if mode=='integer_fft':obs['integer_storage']=noisy_int
                    np.savez_compressed(ROOT/f'inputs/{case}.npz',**obs)
                    catalog.append(dict(case=case,scheme=scheme,n=512,mode=mode,p01=p01,p10=p10,
                                        sample=sample,evaluation_key=key_id))
    (ROOT/'catalog.json').write_text(json.dumps(catalog,indent=2))
    (ROOT/'storage_probe_512.json').write_text(json.dumps(audits,indent=2))
    print(json.dumps({'cases':len(catalog),'falcon_distinct_keys':count,'mitaka_distinct_keys':1,'mitaka_noise_replicates':count,'probes':audits},indent=2))
if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--count',type=int,default=20);a=p.parse_args();run(a.count)
