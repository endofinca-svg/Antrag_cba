"""Build original source through an expansion/reconstruction wrapper."""
import argparse
import json
from pathlib import Path
import shutil
import subprocess

ROOT = Path(__file__).resolve().parent
SOURCE = ROOT/'bridge_source'
SOURCE_ORIGINAL = ROOT.parent/'antrag_real_key_test/generation/source'
SOURCES = ['fft.c', 'fpr.c', 'poly.c', 'falcon_keygen.c', 'vrfy.c',
           'codec.c', 'common.c', 'rng.c', 'shake.c', 'randombytes.c']
CONFIGS = {
    'native': ['-O3', '-march=native'],
    'strict': ['-O3', '-march=x86-64', '-ffp-contract=off', '-mno-fma'],
    'x87': ['-O3', '-march=x86-64', '-mfpmath=387', '-ffp-contract=off'],
}


def build(mode='native'):
    if not SOURCE.exists():
        shutil.copytree(SOURCE_ORIGINAL, SOURCE)
    command = ['cc', '-std=gnu11', *CONFIGS[mode], '-shared', '-fPIC',
               '-I', str(SOURCE), str(ROOT/'bridge.c')]
    command += [str(SOURCE/name) for name in SOURCES]
    command += ['-lm', '-o', str(ROOT/f'libbridge_{mode}.so')]
    subprocess.run(command, check=True)
    return command


if __name__ == '__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('--mode', choices=CONFIGS, action='append')
    args=parser.parse_args()
    commands={mode:build(mode) for mode in args.mode or ['native','strict']}
    (ROOT/'bridge_build.json').write_text(json.dumps(commands, indent=2))
