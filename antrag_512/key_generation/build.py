"""Build the unchanged key generation sources plus a seed/export adapter."""
from pathlib import Path
import subprocess

ROOT = Path(__file__).resolve().parent
SOURCES = ['fft.c', 'fpr.c', 'poly.c', 'keygen.c', 'falcon_keygen.c',
           'vrfy.c', 'codec.c', 'common.c', 'rng.c', 'shake.c', 'randombytes.c']
COMMAND = ['cc', '-std=gnu11', '-O3', '-march=native', '-shared', '-fPIC',
           '-I', str(ROOT/'source'), str(ROOT/'adapter.c')]
COMMAND += [str(ROOT/'source'/name) for name in SOURCES]
COMMAND += ['-lm', '-o', str(ROOT/'libantrag_full.so')]

if __name__ == '__main__':
    subprocess.run(COMMAND, check=True)
