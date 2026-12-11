#!/usr/bin/env python3
"""Package reproducible inputs, code, reports and per-key measurements."""
from pathlib import Path
import hashlib,json,zipfile
ROOT=Path(__file__).resolve().parents[1]

def included(p):
    r=p.relative_to(ROOT)
    if any(x in {'.git','__pycache__','build','smoke','tmp'} for x in r.parts):return False
    if p.suffix in {'.bin','.pyc','.o','.nbc','.nbi'}:return False
    if p.name in {'rendered_report.html'} or p.suffix=='.zip':return False
    if p.name.startswith('smoke_'):return False
    if p.name=='float_estimates.npz':return False
    if p.name.startswith('float_codec_') and p.name.endswith('_estimates.npz'):return False
    if p.name.startswith('float_joint_') and p.name.endswith('_estimates.npz'):
        return p.name in {'float_joint_test_estimates.npz','float_joint_confirm_estimates.npz'}
    return True

def main():
    assert (ROOT/'ANTRAG_recovery_report_v1.pdf').stat().st_size>100000
    files=sorted(p for p in ROOT.rglob('*') if p.is_file() and included(p) and p.name!='MANIFEST.sha256')
    manifest=''.join(hashlib.sha256(p.read_bytes()).hexdigest()+'  '+str(p.relative_to(ROOT))+'\n' for p in files)
    (ROOT/'MANIFEST.sha256').write_text(manifest)
    files.append(ROOT/'MANIFEST.sha256')
    target=ROOT.parent/'ANTRAG_recovery_repro_v1.zip'
    with zipfile.ZipFile(target,'w',compression=zipfile.ZIP_DEFLATED,compresslevel=7) as z:
        for p in files:
            z.write(p,arcname='antrag_recovery/'+str(p.relative_to(ROOT)),compress_type=zipfile.ZIP_STORED if p.suffix=='.npz' else zipfile.ZIP_DEFLATED)
    with zipfile.ZipFile(target) as z:
        assert z.testzip() is None
        for line in manifest.splitlines():
            expected,name=line.split('  ',1)
            assert hashlib.sha256(z.read('antrag_recovery/'+name)).hexdigest()==expected
    print(json.dumps({'archive':str(target),'files':len(files),'bytes':target.stat().st_size,
                     'sha256':hashlib.sha256(target.read_bytes()).hexdigest(),'all_archive_hashes_verified':True},indent=2))
if __name__=='__main__':main()
