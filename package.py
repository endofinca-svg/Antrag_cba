"""Create a SHA-256 manifest and a verified ZIP from this self-contained bundle."""
from pathlib import Path
import argparse,hashlib,json,zipfile
ROOT=Path(__file__).resolve().parent

def main():
    p=argparse.ArgumentParser();p.add_argument('--output',type=Path,default=ROOT.parent/(ROOT.name+'.zip'));a=p.parse_args()
    output=a.output.resolve()
    if output.is_relative_to(ROOT):p.error('ZIP output must be outside the packaged directory')
    paths=[f for f in sorted(ROOT.rglob('*')) if f.is_file() and f.name!='MANIFEST.sha256.json'
           and not any(x in f.relative_to(ROOT).parts for x in ['__pycache__','runtime','.git']) and f.suffix!='.pyc']
    manifest={str(f.relative_to(ROOT)):hashlib.sha256(f.read_bytes()).hexdigest() for f in paths}
    mf=ROOT/'MANIFEST.sha256.json';mf.write_text(json.dumps(manifest,indent=2)+'\n')
    with zipfile.ZipFile(output,'w',compression=zipfile.ZIP_DEFLATED,compresslevel=6,allowZip64=True) as z:
        for f in paths+[mf]:z.write(f,str(Path(ROOT.name)/f.relative_to(ROOT)))
    with zipfile.ZipFile(output) as z:
        assert z.testzip() is None
        for name,digest in manifest.items():assert hashlib.sha256(z.read(ROOT.name+'/'+name)).hexdigest()==digest,name
        assert len(z.namelist())==len(manifest)+1
    receipt={'archive':str(output),'files':len(manifest)+1,'size_bytes':output.stat().st_size,
             'sha256':hashlib.sha256(output.read_bytes()).hexdigest(),'zip_crc_valid':True,'all_entry_hashes_match':True}
    print(json.dumps(receipt,indent=2))
if __name__=='__main__':main()
