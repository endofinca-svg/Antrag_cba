"""Generate fresh test keys and exercise the three upstream signature APIs."""

import argparse
import json
from pathlib import Path
import shutil
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parent
ANTRAG = ROOT / "antrag_512/key_generation/source"
FALCON = ROOT / "falcon_512/vendor/falcon"
MITAKA = ROOT / "mitaka_512/vendor/mitaka"
VALIDATION = ROOT / "validation"
ANTRAG_MITAKA_CHECK = VALIDATION / "sign_verify_antrag_mitaka.c"


def compile_and_run(work, source, check, names, *flags):
    binary = work / "sign_verify"
    subprocess.run(
        ["cc", "-std=gnu11", "-O2", "-ffp-contract=off", *flags,
         "-I", source, check, *(source / f"{name}.c" for name in names),
         "-lm", "-o", binary],
        check=True,
    )
    subprocess.run([binary], check=True, stdout=subprocess.DEVNULL)


def check_antrag(work):
    sources = ("codec", "common", "falcon_keygen", "fft", "fips202", "fpr",
               "keygen", "normaldist", "poly", "randombytes", "rng",
               "samplerZ", "shake", "sign", "vrfy")
    compile_and_run(work, ANTRAG, ANTRAG_MITAKA_CHECK, sources)


def check_falcon(work):
    sources = ("codec", "common", "falcon", "fft", "fpr", "keygen", "rng",
               "shake", "sign", "vrfy")
    compile_and_run(work, FALCON, VALIDATION / "sign_verify_falcon.c", sources)


def check_mitaka(work, sage_command):
    # Run the existing Sage key generator with an empty output directory.
    generator = work / "keygen_batch.py"
    shutil.copyfile(ROOT / "mitaka_512/keygen_batch.py", generator)
    (work / "vendor").symlink_to(MITAKA.parent, target_is_directory=True)
    subprocess.run(
        [*sage_command, generator, "--count", "1", "--workers", "1"],
        check=True,
        stdout=subprocess.DEVNULL,
    )
    key = json.loads((work / "generation/key_000.json").read_text())

    # Configure a temporary build for degree 512 and install the fresh basis
    # and public key in the upstream C implementation's precomputation arrays.
    source = shutil.copytree(MITAKA / "mitaka_c", work / "mitaka_c")
    param = source / "param.h"
    parameters = param.read_bytes()
    default_degree = b"#define MITAKA_D 1024"
    if default_degree not in parameters:
        raise RuntimeError("Unexpected upstream Mitaka parameter header")
    param.write_bytes(parameters.replace(default_degree, b"#define MITAKA_D 512", 1))

    precomp = source / "precomp.c"
    original = precomp.read_bytes()
    declarations = ['#include "param.h"', '#include "poly.h"']
    for name, values in zip(
        ("b10", "b11", "b20", "b21", "h"), (*key["coefficients"], key["public_h"])
    ):
        initializer = ", ".join(str(value) for value in values)
        declarations.append(f"double precomp_{name}[MITAKA_D] = {{{initializer}}};")
    functions = original[original.index(b"void load_B("):]
    precomp.write_bytes(("\n".join(declarations) + "\n\n").encode() + functions)

    sources = ("fft", "fips202", "fpr", "normaldist", "poly", "precomp",
               "randombytes", "rng", "samplerZ", "sign")
    compile_and_run(work, source, ANTRAG_MITAKA_CHECK, sources, "-DSMOKE_MITAKA")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--scheme", choices=("all", "antrag", "mitaka", "falcon"), default="all")
    parser.add_argument("--sage-python", help="Path to a Python executable with SageMath installed")
    args = parser.parse_args()

    sage_command = None
    if args.scheme in ("all", "mitaka"):
        local_sage_python = ROOT / "mitaka_512/runtime/sage/bin/python"
        if args.sage_python:
            sage_command = [args.sage_python]
        elif local_sage_python.is_file():
            sage_command = [local_sage_python]
        elif shutil.which("sage"):
            sage_command = ["sage", "-python"]
        else:
            parser.error("Mitaka needs SageMath. Put sage on PATH or pass --sage-python.")

    checks = {"antrag": check_antrag, "mitaka": check_mitaka, "falcon": check_falcon}
    selected = checks if args.scheme == "all" else (args.scheme,)
    for scheme in selected:
        print(f"Checking {scheme}-512", flush=True)
        with tempfile.TemporaryDirectory(prefix=f"ntru-{scheme}-") as directory:
            work = Path(directory)
            if scheme == "mitaka":
                check_mitaka(work, sage_command)
            else:
                checks[scheme](work)
        print(f"PASS {scheme}-512: fresh key, valid signature, modified message rejected", flush=True)


if __name__ == "__main__":
    main()
