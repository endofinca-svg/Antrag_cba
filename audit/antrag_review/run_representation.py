#!/usr/bin/env python3
"""Check original Antrag types and public scalar encodings against NumPy.

No simulation module is imported, no key data is opened, and no signing or
recovery experiment is run. Compile the independent probe in a temporary
directory and preserve each run in a new output directory.
"""

import argparse
import ctypes
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import re
import shlex
import struct
import sys
import tempfile

from run_baseline import environment, inspect_sources, load_manifest, run_logged
from run_baseline import sha256, utc_now, write_json


HERE = Path(__file__).resolve().parent
ROOT = HERE.parent.parent
PUBLIC_DOUBLES = {
    "positive_zero": 0.0, "negative_zero": -0.0,
    "one": 1.0, "minus_one": -1.0, "half": 0.5,
}
PUBLIC_INTEGERS = (-128, -1, 0, 1, 127)


def inspect_simulation_sources(manifest):
    observations = []
    for item in manifest["files"]:
        name = item["path"]
        relative = PurePosixPath(name)
        if relative.is_absolute() or ".." in relative.parts or not name.startswith("antrag_512/"):
            raise ValueError("unexpected simulation reference path")
        path = ROOT / name
        if not path.is_file() or path.is_symlink():
            observations.append({"path": name, "passed": False, "reason": "missing or non-regular source file"})
            continue
        data = path.read_bytes()
        row = {
            "path": name,
            "git_blob_sha1": hashlib.sha1(b"blob " + str(len(data)).encode("ascii") + b"\0" + data).hexdigest(),
            "sha256": hashlib.sha256(data).hexdigest(), "size_bytes": len(data),
        }
        row["passed"] = all(row[key] == item[key] for key in ("git_blob_sha1", "sha256", "size_bytes"))
        observations.append(row)
    return {"passed": bool(observations) and all(row["passed"] for row in observations),
            "checked_file_count": len(observations), "files": observations}


def inspect_baseline():
    directory = HERE / "baseline"
    baseline = json.loads((directory / "baseline.json").read_text(encoding="utf-8"))
    files = {"baseline.json": sha256(directory / "baseline.json")}
    checks = {
        "recorded_status_passed": baseline["status"] == "passed",
        "source_manifest_matches": sha256(HERE / "SOURCE.json") == baseline["manifest_sha256"],
        "baseline_runner_matches": sha256(HERE / "run_baseline.py") == baseline["runner_sha256"],
    }
    for name, record in baseline["artifacts"].items():
        path = directory / name
        files[name] = sha256(path)
        checks["artifact:" + name] = files[name] == record["sha256"] and path.stat().st_size == record["size_bytes"]
    return {"passed": all(checks.values()), "checks": checks, "sha256": files}


def make_variable(source, name):
    matches = re.findall(r"^" + re.escape(name) + r"\s*=\s*(.*?)\s*$", source, re.MULTILINE)
    if len(matches) != 1 or "$" in matches[0]:
        raise ValueError("expected one literal Makefile assignment for " + name)
    return shlex.split(matches[0])


def compare_environment(current, previous):
    checks = {
        "system": current["system"] == previous["system"],
        "machine": current["machine"] == previous["machine"],
        "libc": current["libc"] == previous["libc"],
        "gcc_version": current["gcc_version"].get("stdout") == previous["gcc_version"].get("stdout"),
        "gcc_target": current["gcc_target"].get("stdout") == previous["gcc_target"].get("stdout"),
        "cpu_model": current["cpu"].get("model_names") == previous["cpu"].get("model_names"),
        "cpu_features_for_march_native": current["cpu"].get("feature_flags") == previous["cpu"].get("feature_flags"),
    }
    return {"all_compared_items_equal": all(checks.values()), "checks": checks,
            "note": "An environment difference is reported separately; representation results apply to the recorded current environment."}


def validate_profile(profile):
    import numpy as np

    checks = []

    def expect(name, actual, expected, category="type_and_representation"):
        checks.append({"name": name, "category": category, "actual": actual,
                       "expected": expected, "passed": actual == expected})

    expect("schema", profile["schema_version"], 1)
    expect("degree", profile["parameters"]["n"], 512)
    expect("modulus", profile["parameters"]["q"], 12289)
    n = profile["parameters"]["n"]
    types = profile["types"]
    numeric = profile["numeric_profile"]
    structure = profile["structure"]
    finfo = np.finfo(np.float64)
    iinfo = np.iinfo(np.int8)
    expect("char_bit", numeric["char_bit"], 8)
    expect("int8_min", numeric["int8_min"], int(iinfo.min))
    expect("int8_max", numeric["int8_max"], int(iinfo.max))
    expect("int8_size", types["int8_t"]["size_bytes"], np.dtype(np.int8).itemsize)
    expect("ctypes_int8_size", types["int8_t"]["size_bytes"], ctypes.sizeof(ctypes.c_int8))
    expect("ctypes_int8_alignment", types["int8_t"]["alignment_bytes"], ctypes.alignment(ctypes.c_int8))
    expect("double_size", types["double"]["size_bytes"], np.dtype(np.float64).itemsize)
    expect("ctypes_double_size", types["double"]["size_bytes"], ctypes.sizeof(ctypes.c_double))
    expect("ctypes_double_alignment", types["double"]["alignment_bytes"], ctypes.alignment(ctypes.c_double))
    expect("floating_radix", numeric["flt_radix"], 2)
    expect("floating_significand_bits", numeric["dbl_mant_dig"], int(finfo.nmant + 1))
    expect("floating_min_exp", numeric["dbl_min_exp"], int(finfo.minexp + 1))
    expect("floating_max_exp", numeric["dbl_max_exp"], int(finfo.maxexp))
    for field in ("f", "g", "F", "G", "poly_coeffs"):
        expect("array_length:" + field, profile["array_lengths"][field], n)
    expect("integer_field_count", structure["integer_field_count"], 4)
    expect("floating_field_count", structure["float_field_count"], 14)
    expect("member_type_checks", structure["member_type_checks_passed"], True)
    expect("fpr_wrapper_size", types["fpr"]["size_bytes"], types["double"]["size_bytes"])
    expect("poly_array_size", types["poly"]["size_bytes"], n * types["fpr"]["size_bytes"])
    expect("integer_members_size", structure["integer_members_bytes"], 4 * n * types["int8_t"]["size_bytes"])
    expect("floating_members_size", structure["float_members_bytes"], 14 * types["poly"]["size_bytes"])
    expect("member_sum", structure["member_bytes_sum"], structure["integer_members_bytes"] + structure["float_members_bytes"])
    expect("object_size", structure["object_bytes"], types["secret_key"]["size_bytes"])
    expect("padding_accounting", structure["total_padding_bytes"], structure["object_bytes"] - structure["member_bytes_sum"])
    # The channel format concatenates arrays without ABI padding. This checks
    # size compatibility only; it does not assert a whole-object byte mapping.
    expect("no_fpr_wrapper_padding", structure["double_wrapping_padding_bytes"], 0)
    expect("no_poly_wrapper_padding", structure["poly_array_padding_bytes"], 0)
    expect("no_outer_structure_padding", structure["total_padding_bytes"], 0)
    for name, info in types.items():
        expect("alignment_valid:" + name,
               info["alignment_bytes"] > 0 and info["size_bytes"] % info["alignment_bytes"] == 0, True)
    expect("C_and_Python_integer_byte_order", profile["encoding"]["integer_byte_order"], sys.byteorder, "byte_order")

    integer_fixtures = profile["encoding"]["integer_fixtures"]
    expect("integer_fixture_set", [row["value"] for row in integer_fixtures], list(PUBLIC_INTEGERS), "public_fixtures")
    observed_ints = {row["value"]: row["hex"] for row in integer_fixtures}
    integer_rows = []
    for value in PUBLIC_INTEGERS:
        native_hex = np.asarray([value], dtype=np.int8).tobytes().hex()
        standard_hex = struct.pack("b", value).hex()
        c_hex = observed_ints.get(value)
        expect("integer_C_numpy:" + str(value), c_hex, native_hex, "public_fixtures")
        expect("integer_numpy_struct:" + str(value), native_hex, standard_hex, "public_fixtures")
        integer_rows.append({"value": value, "C_hex": c_hex, "numpy_hex": native_hex, "struct_hex": standard_hex})

    double_fixtures = profile["encoding"]["double_fixtures"]
    expect("double_fixture_set", [row["label"] for row in double_fixtures], list(PUBLIC_DOUBLES), "public_fixtures")
    observed_doubles = {row["label"]: row["hex"] for row in double_fixtures}
    double_rows = []
    for label, value in PUBLIC_DOUBLES.items():
        native = np.asarray([value], dtype=np.float64)
        native_hex = native.tobytes().hex()
        little_hex = native.astype("<f8").tobytes().hex()
        standard_native = struct.pack("=d", value).hex()
        standard_little = struct.pack("<d", value).hex()
        c_hex = observed_doubles.get(label)
        native_word = int(native.view(np.uint64)[0])
        standard_word = int.from_bytes(bytes.fromhex(standard_little), "little")
        little_word_hex = np.asarray([native_word], dtype="<u8").tobytes().hex()
        little_word_decoded = int(np.frombuffer(bytes.fromhex(little_hex), dtype="<u8")[0])
        expect("double_C_native_numpy:" + label, c_hex, native_hex, "public_fixtures")
        expect("double_native_numpy_struct:" + label, native_hex, standard_native, "public_fixtures")
        expect("double_explicit_little_numpy_struct:" + label, little_hex, standard_little, "public_fixtures")
        expect("double_native_uint64_view:" + label, native_word, standard_word, "public_fixtures")
        expect("double_explicit_little_uint64_bytes:" + label, little_word_hex, little_hex, "public_fixtures")
        expect("double_explicit_little_uint64_view:" + label, little_word_decoded, standard_word, "public_fixtures")
        expect("double_C_direct_little_bytes:" + label, c_hex, little_hex, "current_host_direct_little_endian_compatibility")
        double_rows.append({"label": label, "C_hex": c_hex, "numpy_native_hex": native_hex,
                            "numpy_little_hex": little_hex, "struct_native_hex": standard_native,
                            "struct_little_hex": standard_little, "numpy_native_uint64": native_word,
                            "numpy_little_uint64_hex": little_word_hex,
                            "numpy_little_uint64_decoded": little_word_decoded})

    return {
        "passed": all(row["passed"] for row in checks),
        "check_count": len(checks), "checks": checks,
        "numpy_version": np.__version__, "python_byte_order": sys.byteorder,
        "numpy_dtypes": {name: {"str": np.dtype(dtype).str, "byteorder": np.dtype(dtype).byteorder,
                                "itemsize": np.dtype(dtype).itemsize}
                         for name, dtype in (("int8", np.int8), ("float64", np.float64), ("uint64", np.uint64),
                                             ("explicit_little_float64", "<f8"), ("explicit_little_uint64", "<u8"))},
        "public_integer_fixtures": integer_rows, "public_double_fixtures": double_rows,
        "scope": "Current-host type/size compatibility and the listed public scalar encodings only.",
        "not_checked": ["all possible floating encodings or NaN payloads", "existing NPZ files or key data",
                        "whole-object byte ordering or FFT slot ordering", "runtime key residency", "physical readback"],
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=HERE / "representation_results")
    args = parser.parse_args()
    output = args.output.resolve()
    source = HERE.parent / "antrag"
    if output == source or source in output.parents:
        parser.error("output must be outside the upstream source directory")
    if output.exists():
        parser.error("output already exists; choose a new --output directory")
    output.mkdir(parents=True)
    summary = {"schema_version": 1, "status": "running", "started_at_utc": utc_now(),
               "invocation": [sys.executable, *sys.argv], "errors": [],
               "scope": "Stage 3: original type metadata and public scalar encoding checks."}
    write_json(output / "checks.json", summary)
    original_records = None
    simulation_manifest = None
    baseline_before = None
    passed = False
    interrupted = False
    try:
        print("Checking pinned upstream and simulation source identities.", flush=True)
        manifest, original_records = load_manifest(HERE / "SOURCE.json")
        before = inspect_sources(source, original_records)
        simulation_manifest = json.loads((HERE / "simulation_representation.json").read_text(encoding="utf-8"))
        simulation_before = inspect_simulation_sources(simulation_manifest)
        baseline_before = inspect_baseline()
        summary["upstream_commit"] = manifest["commit"]
        summary["simulation_reference_commit"] = simulation_manifest["commit"]
        summary["input_hashes"] = {name: sha256(HERE / name) for name in
                                   ("SOURCE.json", "simulation_representation.json", "representation_probe.c",
                                    "run_representation.py", "run_baseline.py")}
        summary["baseline_reference"] = baseline_before
        if not before["passed"] or not simulation_before["passed"] or not baseline_before["passed"]:
            raise RuntimeError("input source or baseline identity check failed")
        current = environment()
        current["environment_policy"] = "Explicit compiler arguments are read from the pinned Makefile; inherited toolchain/include/library environment is recorded."
        # These can affect direct compiler invocation but were not needed by
        # the original Makefile runner's environment allowlist.
        current["additional_toolchain_environment"] = {key: os.environ[key] for key in
                                                       ("GCC_EXEC_PREFIX", "COMPILER_PATH", "CPLUS_INCLUDE_PATH", "MAKEFILES")
                                                       if key in os.environ}
        previous = json.loads((HERE / "baseline/environment.json").read_text(encoding="utf-8"))
        summary["baseline_environment_comparison"] = compare_environment(current, previous)
        write_json(output / "environment.json", current)
        makefile = (source / "Makefile").read_text(encoding="utf-8")
        compiler = make_variable(makefile, "CC")
        flags = make_variable(makefile, "CFLAGS")
        libraries = make_variable(makefile, "LDLIBS")
        if compiler != ["gcc"]:
            raise ValueError("unexpected compiler in pinned Makefile")
        summary["build_configuration"] = {"compiler": compiler, "cflags": flags, "libraries": libraries,
                                           "origin": "audit/antrag/Makefile"}
        with tempfile.TemporaryDirectory(prefix="antrag-representation-") as directory:
            work = Path(directory)
            executable = work / "representation_probe"
            command = [*compiler, *flags, "-I", str(source), str(HERE / "representation_probe.c"),
                       *libraries, "-o", str(executable)]
            print("Compiling the independent probe with the original headers and compiler flags.", flush=True)
            summary["build"] = run_logged(command, work, output / "build.log", 120)
            if summary["build"]["exit_code"] != 0 or summary["build"]["timed_out"]:
                raise RuntimeError("probe build failed; see build.log")
            summary["executable"] = {"sha256": sha256(executable), "size_bytes": executable.stat().st_size}
            summary["run"] = run_logged([str(executable)], work, output / "run.log", 30)
            if summary["run"]["exit_code"] != 0 or summary["run"]["timed_out"]:
                raise RuntimeError("probe execution failed; see run.log")
            profile = json.loads((output / "run.log").read_text(encoding="utf-8"))
            write_json(output / "profile.json", profile)
        print("Comparing type metadata and public scalar fixtures with NumPy and struct.", flush=True)
        summary["representation_validation"] = validate_profile(profile)
        if not summary["representation_validation"]["passed"]:
            raise RuntimeError("representation comparison failed; inspect actual and expected values in checks.json")
        passed = True
    except KeyboardInterrupt:
        interrupted = True
        summary["errors"].append("Interrupted; no successful result claimed.")
    except Exception as error:
        summary["errors"].append(type(error).__name__ + ": " + str(error))
    finally:
        integrity = {}
        try:
            if original_records is not None:
                integrity["upstream_before"] = before
                integrity["upstream_after"] = inspect_sources(source, original_records)
            if simulation_manifest is not None:
                integrity["simulation_before"] = simulation_before
                integrity["simulation_after"] = inspect_simulation_sources(simulation_manifest)
            if baseline_before is not None:
                integrity["baseline_before"] = baseline_before
                integrity["baseline_after"] = inspect_baseline()
                integrity["baseline_files_unchanged"] = baseline_before == integrity["baseline_after"]
            integrity["passed"] = bool(integrity) and all(
                value.get("passed", True) if isinstance(value, dict) else value
                for value in integrity.values())
            if not integrity["passed"]:
                passed = False
                summary["errors"].append("Source or baseline integrity check failed.")
        except Exception as error:
            passed = False
            integrity["passed"] = False
            summary["errors"].append("Final integrity check: " + str(error))
        write_json(output / "source_integrity.json", integrity)
        summary["source_integrity_passed"] = integrity.get("passed", False)
        summary["status"] = "passed" if passed else "failed"
        summary["finished_at_utc"] = utc_now()
        write_json(output / "checks.json", summary)
        write_json(output / "artifacts.json", {
            "schema_version": 1,
            "files": {path.name: {"sha256": sha256(path), "size_bytes": path.stat().st_size}
                      for path in sorted(output.iterdir()) if path.is_file() and path.name != "artifacts.json"},
        })
    print(("PASS" if passed else "FAIL") + ": " + str(output / "checks.json"), flush=True)
    for error in summary["errors"]:
        print(error, file=sys.stderr)
    return 0 if passed else (130 if interrupted else 1)


if __name__ == "__main__":
    raise SystemExit(main())
