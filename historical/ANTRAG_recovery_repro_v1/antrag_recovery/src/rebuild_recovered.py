#!/usr/bin/env python3
"""Rebuild and sign from actual decoder outputs; truth is only used after rebuild."""
from pathlib import Path
import argparse,hashlib,json,subprocess
import numpy as np
from generate_keys import CACHES
from verify_keys import negamul
ROOT=Path(__file__).resolve().parents[1]

def build_rebuilder():
    vendor=ROOT/'vendor/antrag';build=ROOT/'build';build.mkdir(exist_ok=True)
    source=[str(x) for x in vendor.glob('*.c') if x.name not in
            {'main.c','benchmarks.c','cpucycles.c','keygen.c'}]
    exe=build/'rebuild_basis'
    subprocess.run(['gcc','-O2','-std=gnu11','-fno-strict-aliasing','-I',str(vendor),
                    str(ROOT/'src/rebuild_basis.c'),*source,'-lm','-o',str(exe)],check=True)
    return exe

def validate_candidate(candidate,h,q=12289,alpha=1.15):
    # Only candidate, public key and public parameters; no original secret values.
    if not np.all(np.isfinite(candidate)) or not np.all(candidate==np.rint(candidate)):
        return 'noninteger'
    if not np.all((candidate>=-128)&(candidate<=127)):
        return 'out_of_int8_range'
    n=len(candidate)//2;f=candidate[:n].astype(np.int64);g=candidate[n:].astype(np.int64)
    if not np.all((negamul(h,f)-g)%q==0):return 'public_relation_failed'
    twist=np.exp(-1j*np.pi*np.arange(n)/n)
    s=np.abs(np.fft.fft(f*twist))**2+np.abs(np.fft.fft(g*twist))**2
    if not np.all((s>=q/alpha**2-1e-7)&(s<=q*alpha**2+1e-7)):
        return 'annulus_failed'
    return 'accepted'

def process_group(exe,dataset,keys,candidates,tag):
    public=dataset['h'];accepted=[];statuses={}
    for key,candidate in zip(keys,candidates):
        status=validate_candidate(candidate,public[key]);statuses[status]=statuses.get(status,0)+1
        if status=='accepted':accepted.append((int(key),candidate.astype(np.int8)))
    result={'group':tag,'tested_candidates':len(keys),'accepted_candidates':len(accepted),
            'prebuilder_statuses':statuses,'ntru_exact':0,'public_key_identical':0,
            'valid_signatures':0,'exact_fg':0,'original_FG':0,'all_caches_bitwise_identical':0,
            'accepted_keys':[k for k,_ in accepted]}
    if not accepted:return result
    source=ROOT/'build'/f'recovered_{tag}_fg.bin';target=source.with_name(source.stem+'_rebuilt.bin')
    np.array([c for _,c in accepted],dtype=np.int8).tofile(source)
    subprocess.run([str(exe),str(source),str(target)],check=True)
    dtype=np.dtype([(k,'i1',(512,)) for k in ['f','g','F','G']]+
                   [(k,'<f8',(512,)) for k in CACHES]+
                   [('h','<u2',(512,)),('signature_verified','<i4')])
    output=np.fromfile(target,dtype=dtype);assert len(output)==len(accepted)
    for (key,candidate),row in zip(accepted,output):
        determinant=negamul(row['f'],row['G'])-negamul(row['g'],row['F'])
        result['ntru_exact']+=int(determinant[0]==12289 and np.all(determinant[1:]==0))
        result['public_key_identical']+=int(np.array_equal(row['h'],public[key]))
        result['valid_signatures']+=int(row['signature_verified']==1)
        # Secret-label comparisons begin only after candidate selection and C rebuild.
        result['exact_fg']+=int(np.array_equal(candidate,np.concatenate([dataset['f'][key],dataset['g'][key]])))
        result['original_FG']+=int(np.array_equal(row['F'],dataset['F'][key]) and np.array_equal(row['G'],dataset['G'][key]))
        result['all_caches_bitwise_identical']+=int(all(np.array_equal(row[k].view(np.uint64),dataset[k][key].view(np.uint64)) for k in CACHES))
    assert result['ntru_exact']==result['accepted_candidates']
    assert result['public_key_identical']==result['accepted_candidates']
    assert result['valid_signatures']==result['accepted_candidates']
    return result

def load(path):
    with np.load(path) as z:return {k:z[k] for k in z.files}

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--include-hints',action='store_true',help='Also process available original/confirm spectral-hint decoder outputs.')
    a=p.parse_args();exe=build_rebuilder();groups=[];sources=[]
    main_data=load(ROOT/'data/keys.npz');confirm_data=load(ROOT/'data/confirm_keys.npz')
    for name,data,start in [('test',main_data,100),('confirm',confirm_data,0)]:
        path=ROOT/'results'/f'float_joint_{name}_estimates.npz';pred=load(path)
        sources.append({'path':str(path.relative_to(ROOT)),'sha256':hashlib.sha256(path.read_bytes()).hexdigest()})
        for p10 in [.01,.05,.10]:
            tag=f'p{p10:g}';f=pred[tag+'_candidate_f'];g=pred[tag+'_candidate_g']
            result=process_group(exe,data,np.arange(start,start+len(f)),np.concatenate([f,g],axis=1),f'float_{name}_{tag}')
            result.update(method='float_joint',dataset=name,p10=p10,p01=.001)
            groups.append(result);print(json.dumps(result),flush=True)
    if a.include_hints:
        hints=[('hints_spectral',main_data)]
        if (ROOT/'results/hints_confirm_full_candidates.npz').exists():
            hints.append(('hints_confirm_full',confirm_data))
        else:
            hints.extend([('hints_confirm',confirm_data),('hints_confirm_tail',confirm_data)])
        for prefix,data in hints:
            path=ROOT/'results'/f'{prefix}_candidates.npz'
            if not path.exists():continue
            pred=load(path);sources.append({'path':str(path.relative_to(ROOT)),'sha256':hashlib.sha256(path.read_bytes()).hexdigest()})
            for p10 in sorted(set(pred['p10'])):
                for mode in sorted(set(pred['mode'])):
                    mask=(pred['p10']==p10)&(pred['mode']==mode)
                    if not mask.any():continue
                    result=process_group(exe,data,pred['key'][mask],pred['candidate'][mask],f'{prefix}_{mode}_p{p10:g}')
                    result.update(method=prefix,mode=str(mode),p10=float(p10),p01=float(pred['p01'][mask][0]))
                    groups.append(result);print(json.dumps(result),flush=True)
    payload={'scope':'Actual decoder outputs pass public/range/annular checks, then f,g only go to upstream NTRU rebuild and signing.',
             'truth_usage':'Original secret values used only after rebuild to score exact equality, never to select candidates.',
             'sources':sources,'groups':groups,
             'total_accepted':sum(x['accepted_candidates'] for x in groups),
             'total_signature_verified':sum(x['valid_signatures'] for x in groups)}
    (ROOT/'results/recovered_signing_verification.json').write_text(json.dumps(payload,indent=2)+'\n')
if __name__=='__main__':main()
