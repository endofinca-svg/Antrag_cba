from pathlib import Path
import argparse,hashlib,json,shutil,subprocess
ROOT=Path(__file__).resolve().parent
BUILD=ROOT/'build';BUILD.mkdir(exist_ok=True)

def build_falcon(emulated=False):
    name='falcon_emu' if emulated else 'falcon_native'
    out=BUILD/f'lib{name}.so';src=ROOT/'vendor/falcon'
    if not out.exists():
        flags=['-DFALCON_FPEMU=1','-DFALCON_FPNATIVE=0'] if emulated else ['-DFALCON_FPEMU=0','-DFALCON_FPNATIVE=1']
        names=['codec.c','common.c','falcon.c','fft.c','fpr.c','rng.c','shake.c','sign.c','vrfy.c']
        cmd=['cc','-O3','-shared','-fPIC','-ffp-contract=off','-DFALCON_AVX2=0','-DFALCON_FMA=0','-DFALCON_PREFIX=transfer_falcon',*flags,
             '-I',str(src),str(ROOT/'falcon_adapter.c'),*[str(src/n) for n in names],'-lm','-o',str(out)]
        subprocess.run(cmd,check=True,capture_output=True)
        (BUILD/f'{name}_build.json').write_text(json.dumps({'command':cmd,'sha256':hashlib.sha256(out.read_bytes()).hexdigest()},indent=2))
    return out

def build_mitaka(n=512):
    out=BUILD/f'libmitaka_{n}.so';src=BUILD/f'mitaka_{n}_source'
    if not out.exists():
        shutil.copytree(ROOT/'vendor/mitaka/mitaka_c',src,dirs_exist_ok=True)
        p=src/'param.h';s=p.read_text();assert '#define MITAKA_D 1024' in s
        p.write_text(s.replace('#define MITAKA_D 1024',f'#define MITAKA_D {n}'))
        # New input keys are loaded at runtime. Never embed the authors' public
        # fixed test key in the decoder library. Precomputation functions below
        # load_B are preserved byte-for-byte apart from source newline handling.
        p=src/'precomp.c';s=p.read_text();start=s.index('void load_B(')
        declarations='\n'.join(f'double precomp_{name}[MITAKA_D] = {{0}};' for name in
                               ['b10','b11','b20','b21','h'])
        p.write_text('#include "param.h"\n#include "poly.h"\n'+declarations+'\n'+s[start:])
        names=['fft.c','fpr.c','fips202.c','normaldist.c','poly.c','precomp.c','randombytes.c','rng.c','samplerZ.c']
        cmd=['cc','-O3','-shared','-fPIC','-ffp-contract=off','-I',str(src),str(ROOT/'mitaka_adapter.c'),
             *[str(src/a) for a in names],'-lm','-o',str(out)]
        r=subprocess.run(cmd,capture_output=True)
        if r.returncode: raise RuntimeError(r.stderr.decode())
        (BUILD/f'mitaka_{n}_build.json').write_text(json.dumps({'command':cmd,'only_parameter_edit':{'MITAKA_D':n},
                'sha256':hashlib.sha256(out.read_bytes()).hexdigest()},indent=2))
    return out

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--all',action='store_true');a=p.parse_args()
    print(build_falcon());print(build_mitaka())
    if a.all: print(build_falcon(True));print(build_mitaka(1024))
