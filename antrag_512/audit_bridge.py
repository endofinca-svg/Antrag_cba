"""Post-generation checks; no truth is supplied to the actual decoder."""
import hashlib
import json
from pathlib import Path
import numpy as np
from full_key import FullKey,CACHE_NAMES

ROOT=Path(__file__).resolve().parent


def relative(a,b):
    return float(np.max(np.abs(a-b)/np.maximum(1.,np.abs(b))))


def main():
    data=np.load(ROOT/'data/real_keys.npz')
    native=FullKey('native')
    outputs={mode:[] for mode in ['native','strict','x87','numpy']}
    full_counts={mode:{'reconstruct_success':0,'same_four_integer_polynomials':0,
                       'same_public_key':0,'same_all_cache_bits':0,'reconstructed_ntru_valid':0}
                 for mode in outputs}
    for mode in outputs:
        bridge=FullKey(mode)
        for index,coeff in enumerate(data['coefficients']):
            answer=bridge.reconstruct(coeff[0],coeff[1])
            assert answer is not None
            full_counts[mode]['reconstruct_success']+=1
            full_counts[mode]['same_four_integer_polynomials']+=int(np.array_equal(answer['coefficients'],coeff))
            full_counts[mode]['same_public_key']+=int(np.array_equal(answer['public_hint'],data['public_hint'][index]))
            a,b,A,B=answer['coefficients'].astype(np.int64)
            det=np.convolve(a,B)-np.convolve(b,A)
            det[:511]-=det[512:]
            expected=np.zeros(512,dtype=np.int64);expected[0]=12289
            full_counts[mode]['reconstructed_ntru_valid']+=int(np.array_equal(det[:512],expected))
            expanded=bridge.expand(coeff)
            outputs[mode].append(expanded['caches'])
            full_counts[mode]['same_all_cache_bits']+=int(np.array_equal(answer['caches'].view('u8'),data['caches'][index].view('u8')))
            own_expanded=bridge.expand(answer['coefficients'])
            assert np.array_equal(answer['caches'].view('u8'),own_expanded['caches'].view('u8')), (mode,index)
    reference=data['caches']
    comparison={}
    for mode,values in outputs.items():
        values=np.stack(values)
        outputs[mode]=values
        refwords=reference.view('u8');words=values.view('u8')
        # Identical signs here permit direct uint64 ULP distances.
        same_sign=((words>>63)==(refwords>>63))
        distance=np.maximum(words,refwords)-np.minimum(words,refwords)
        xor=words^refwords
        changedbits=np.unpackbits(xor.view('u1'),bitorder='little').sum()
        comparison[mode]={
            'changed_double_words':int(np.count_nonzero(words!=refwords)),
            'total_double_words':int(words.size),'changed_bits':int(changedbits),
            'changed_double_words_per_field':dict(zip(CACHE_NAMES,map(int,np.count_nonzero(words!=refwords,axis=(0,2))))),
            'maximum_absolute_difference':float(np.max(np.abs(values-reference))),
            'maximum_scaled_difference':relative(values,reference),
            'maximum_ulp_distance_same_sign':int(distance[same_sign].max()),
            'sign_different_words':int(np.count_nonzero(~same_sign)),
            'same_b10_GSO_b10':bool(np.array_equal(words[:,0],words[:,4])),
            'same_b11_GSO_b11':bool(np.array_equal(words[:,1],words[:,5])),
        }
    c=reference[:,:,:256]+1j*reference[:,:,256:]
    f,g,F,G=c[:,0],c[:,1],c[:,2],c[:,3]
    wF,wG=c[:,6],c[:,7]
    D1=np.abs(f)**2+np.abs(g)**2
    D2=np.abs(wF)**2+np.abs(wG)**2
    r2=1.32**2;S=r2*1.15**2*12289
    relations={
        'max_abs_beta20_plus_g_over_q':float(np.max(np.abs(c[:,10]+g/12289))),
        'max_abs_beta21_minus_f_over_q':float(np.max(np.abs(c[:,11]-f/12289))),
        'max_abs_q_beta20_plus_g':float(np.max(np.abs(12289*c[:,10]+g))),
        'max_abs_q_beta21_minus_f':float(np.max(np.abs(12289*c[:,11]-f))),
        'max_abs_w20_plus_q_beta11':float(np.max(np.abs(wF+12289*c[:,9]))),
        'max_abs_w21_minus_q_beta10':float(np.max(np.abs(wG-12289*c[:,8]))),
        'max_relative_D1D2_minus_qsquare':float(np.max(np.abs(D1*D2/12289**2-1))),
        'max_abs_ntru_at_fft':float(np.max(np.abs(f*G-g*F-12289))),
        'D1_min':float(D1.min()),'D1_max':float(D1.max()),
        'D1_bound_min':12289/1.15**2,'D1_bound_max':12289*1.15**2,
        'max_abs_sigma1_beta1_identity':float(np.max(np.abs(reference[:,12,:256]**2+r2-S*(np.abs(c[:,8])**2+np.abs(c[:,9])**2)))),
        'max_abs_sigma2_beta2_identity':float(np.max(np.abs(reference[:,13,:256]**2+r2-S*(np.abs(c[:,10])**2+np.abs(c[:,11])**2)))),
    }
    assert full_counts['native']['same_all_cache_bits']==120
    assert full_counts['native']['same_four_integer_polynomials']==120
    assert all(v['reconstructed_ntru_valid']==120 for v in full_counts.values())
    np.savez_compressed(ROOT/'alternate_caches.npz',strict=outputs['strict'],x87=outputs['x87'],numpy=outputs['numpy'])
    result={'keys':120,'object_size':native.object_size,'field_offsets':native.offsets,
            'reconstruction':full_counts,'alternate_cache_comparison_to_original':comparison,
            'relations_on_original':relations,
            'source_files_sha256':{p.name:hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted((ROOT/'bridge_source').iterdir()) if p.is_file()},
            'numpy_version':np.__version__}
    (ROOT/'bridge_audit.json').write_text(json.dumps(result,indent=2))
    print(json.dumps({k:v for k,v in result.items() if k!='source_files_sha256'},indent=2))


if __name__=='__main__':main()
