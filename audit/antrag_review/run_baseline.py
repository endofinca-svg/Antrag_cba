#!/usr/bin/env python3
"""Build and run the pinned, unmodified Antrag program in a temporary copy.

Uses only the Python standard library, GCC, and make. The source directory is
never used as a build directory. The output directory must not already exist;
use --output to retain an additional run. No keys or process memory are saved.
"""

import argparse
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import platform
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import time


HERE = Path(__file__).resolve().parent
BUILD_ENVIRONMENT = (
    "CC", "CFLAGS", "CPPFLAGS", "LDFLAGS", "LDLIBS", "MAKEFLAGS", "MFLAGS",
    "MAKEOVERRIDES", "GNUMAKEFLAGS", "CPATH", "C_INCLUDE_PATH", "LIBRARY_PATH",
    "LD_LIBRARY_PATH", "LANG", "LC_ALL", "SOURCE_DATE_EPOCH",
)


def utc_now():
    return datetime.now(timezone.utc).isoformat()


def sha256(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def write_json(path, value):
    path.write_text(json.dumps(value, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def bounded_timeout(value):
    seconds = int(value)
    if not 1 <= seconds <= 600:
        raise argparse.ArgumentTypeError("timeout must be between 1 and 600 seconds")
    return seconds


def load_manifest(path):
    manifest = json.loads(path.read_text(encoding="utf-8"))
    records = manifest["files"]
    if not isinstance(records, list) or len(records) != 34:
        raise ValueError("the pinned Antrag snapshot must contain exactly 34 source files")
    seen = set()
    for entry in records:
        name = entry["path"]
        relative = PurePosixPath(name)
        if relative.is_absolute() or ".." in relative.parts or name != relative.as_posix():
            raise ValueError("invalid source path in manifest: " + repr(name))
        if name in seen or name in ("", "."):
            raise ValueError("duplicate or empty source path in manifest")
        seen.add(name)
        if not re.fullmatch(r"[0-9a-f]{40}", entry["git_blob_sha1"]):
            raise ValueError("invalid Git blob SHA for " + name)
        if not re.fullmatch(r"[0-9a-f]{64}", entry["sha256"]):
            raise ValueError("invalid SHA-256 for " + name)
        if entry["mode"] not in ("100644", "100755"):
            raise ValueError("unsupported file mode for " + name)
        if not isinstance(entry["size_bytes"], int) or entry["size_bytes"] < 0:
            raise ValueError("invalid file size for " + name)
    return manifest, records


def inspect_sources(directory, records, allowed_extra=()):
    expected = {entry["path"]: entry for entry in records}
    actual_names = set()
    irregular = []
    observations = []
    if not directory.is_dir():
        raise ValueError("source directory does not exist: " + str(directory))
    for path in directory.rglob("*"):
        name = path.relative_to(directory).as_posix()
        if path.is_symlink():
            irregular.append(name)
            actual_names.add(name)
        elif path.is_dir():
            continue
        elif path.is_file():
            actual_names.add(name)
        else:
            irregular.append(name)
            actual_names.add(name)
    for name in sorted(expected):
        path = directory / name
        if name not in actual_names or name in irregular:
            continue
        data = path.read_bytes()
        observation = {
            "path": name,
            "git_blob_sha1": hashlib.sha1(
                b"blob " + str(len(data)).encode("ascii") + b"\0" + data
            ).hexdigest(),
            "sha256": hashlib.sha256(data).hexdigest(),
            "size_bytes": len(data),
            "mode": "100755" if path.stat().st_mode & 0o111 else "100644",
        }
        observation["matches_manifest"] = all(
            observation[key] == expected[name][key]
            for key in ("git_blob_sha1", "sha256", "size_bytes", "mode")
        )
        observations.append(observation)
    missing = sorted(set(expected) - actual_names)
    extra = sorted(actual_names - set(expected) - set(allowed_extra))
    changed = [entry["path"] for entry in observations if not entry["matches_manifest"]]
    return {
        "passed": not (missing or extra or irregular or changed),
        "expected_file_count": len(expected),
        "checked_file_count": len(observations),
        "missing": missing,
        "extra": extra,
        "non_regular_or_symlink": sorted(irregular),
        "changed": changed,
        "files": observations,
    }


def probe(command):
    try:
        result = subprocess.run(command, capture_output=True, text=True, errors="replace", timeout=10)
        return {"argv": command, "exit_code": result.returncode,
                "stdout": result.stdout, "stderr": result.stderr}
    except (OSError, subprocess.TimeoutExpired) as error:
        return {"argv": command, "error": str(error)}


def environment():
    cpu = {"logical_cpu_count": os.cpu_count(), "processor": platform.processor()}
    cpuinfo = Path("/proc/cpuinfo")
    if cpuinfo.is_file():
        text = cpuinfo.read_text(encoding="utf-8", errors="replace")
        cpu["model_names"] = sorted(set(re.findall(r"^model name\s*:\s*(.+)$", text, re.MULTILINE)))
        features = re.findall(r"^(?:flags|Features)\s*:\s*(.+)$", text, re.MULTILINE)
        cpu["feature_flags"] = sorted({flag for row in features for flag in row.split()})
    return {
        "recorded_at_utc": utc_now(),
        "system": platform.system(), "release": platform.release(),
        "machine": platform.machine(), "libc": list(platform.libc_ver()),
        "python": sys.version, "python_executable": sys.executable,
        "cpu": cpu,
        "gcc_executable": shutil.which("gcc"), "make_executable": shutil.which("make"),
        "gcc_version": probe(["gcc", "--version"]),
        "gcc_target": probe(["gcc", "-dumpmachine"]),
        "make_version": probe(["make", "--version"]),
        "build_environment": {name: os.environ[name] for name in BUILD_ENVIRONMENT if name in os.environ},
        "environment_policy": "Inherited environment; no compiler or linker flags are overridden by this runner.",
    }


def run_logged(command, directory, logfile, timeout):
    record = {"argv": command, "cwd": str(directory), "started_at_utc": utc_now(),
              "timeout_seconds": timeout, "log": logfile.name, "timed_out": False}
    started = time.monotonic()
    with logfile.open("wb") as output:
        process = subprocess.Popen(command, cwd=directory, stdout=output, stderr=subprocess.STDOUT,
                                   start_new_session=(os.name == "posix"))
        try:
            record["exit_code"] = process.wait(timeout=timeout)
        except subprocess.TimeoutExpired:
            record["timed_out"] = True
            if os.name == "posix":
                os.killpg(process.pid, signal.SIGKILL)
            else:
                process.kill()
            record["exit_code"] = process.wait()
        except BaseException:
            if os.name == "posix":
                os.killpg(process.pid, signal.SIGKILL)
            else:
                process.kill()
            process.wait()
            raise
    record["elapsed_seconds"] = round(time.monotonic() - started, 6)
    record["finished_at_utc"] = utc_now()
    record["log_sha256"] = sha256(logfile)
    return record


def integer_define(source, name):
    matches = re.findall(r"^\s*#\s*define\s+" + re.escape(name) + r"\s+([0-9]+)\s*$",
                         source, re.MULTILINE)
    if len(matches) != 1 or int(matches[0]) <= 0:
        raise ValueError("expected one positive integer definition of " + name)
    return int(matches[0])


def check_signatures(text, expected):
    matches = re.findall(r"^\s*(\d+)/(\d+) correct signatures\. \(([^)]+)\)\.", text, re.MULTILINE)
    observations = [{"verified": int(a), "attempted": int(b), "label": label}
                    for a, b, label in matches]
    passed = (len(observations) == 1 and observations[0] ==
              {"verified": expected, "attempted": expected, "label": "ok"} and "ERROR!" not in text)
    return {"passed": passed, "expected_signatures": expected, "observations": observations,
            "error_marker_present": "ERROR!" in text,
            "correctness_keys": 1,
            "scope": "The correctness loop signs repeatedly with one freshly generated key pair. "
                     "Later key-generation benchmarks are not per-key signature correctness trials."}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, default=HERE.parent / "antrag")
    parser.add_argument("--manifest", type=Path, default=HERE / "SOURCE.json")
    parser.add_argument("--output", type=Path, default=HERE / "results")
    parser.add_argument("--build-timeout", type=bounded_timeout, default=120)
    parser.add_argument("--timeout", type=bounded_timeout, default=600, help="original program timeout in seconds (1–600)")
    args = parser.parse_args()
    source, manifest_path, output = args.source.resolve(), args.manifest.resolve(), args.output.resolve()
    if output == source or source in output.parents:
        parser.error("the output directory must be outside the source directory")
    if output.exists():
        parser.error("output already exists; choose a new --output directory to preserve previous runs")
    output.mkdir(parents=True)
    summary = {
        "schema_version": 1, "status": "running", "started_at_utc": utc_now(),
        "source_directory": str(source), "manifest": str(manifest_path),
        "invocation": [sys.executable, *sys.argv], "runner_sha256": sha256(Path(__file__)),
        "purpose": "Unmodified upstream build and normal signing/verification baseline; no runtime memory or key extraction.",
        "errors": [],
    }
    write_json(output / "baseline.json", summary)
    records = None
    passed = False
    interrupted = False
    try:
        print("Checking the 34-file pinned source snapshot.", flush=True)
        manifest, records = load_manifest(manifest_path)
        summary["manifest_sha256"] = sha256(manifest_path)
        summary["source_identity"] = {key: value for key, value in manifest.items() if key != "files"}
        before = inspect_sources(source, records)
        write_json(output / "source_before.json", before)
        if not before["passed"]:
            raise RuntimeError("source snapshot differs from SOURCE.json; see source_before.json")
        main_source = (source / "main.c").read_text(encoding="utf-8")
        expected = integer_define(main_source, "SIGNVERIF_TESTS")
        summary["source_test_counts"] = {
            "SIGNVERIF_TESTS": expected, "KEYGEN_TESTS": integer_define(main_source, "KEYGEN_TESTS")}
        write_json(output / "environment.json", environment())
        with tempfile.TemporaryDirectory(prefix="antrag-baseline-") as directory:
            work = Path(directory) / "source"
            shutil.copytree(source, work, copy_function=shutil.copy2)
            copied = inspect_sources(work, records)
            summary["temporary_copy_matches_manifest"] = copied["passed"]
            if not copied["passed"]:
                raise RuntimeError("temporary source copy differs from the pinned snapshot")
            try:
                print("Building with the original Makefile in a temporary directory.", flush=True)
                summary["build"] = run_logged(["make"], work, output / "build.log", args.build_timeout)
                if summary["build"]["exit_code"] != 0 or summary["build"]["timed_out"]:
                    raise RuntimeError("original build failed or timed out; see build.log")
                binary = work / "main"
                summary["executable"] = {"name": "main", "sha256": sha256(binary), "size_bytes": binary.stat().st_size}
                print("Running the complete, unmodified original main program.", flush=True)
                summary["run"] = run_logged(["./main"], work, output / "run.log", args.timeout)
                summary["signature_check"] = check_signatures(
                    (output / "run.log").read_text(encoding="utf-8", errors="replace"), expected)
                if summary["run"]["exit_code"] != 0 or summary["run"]["timed_out"]:
                    raise RuntimeError("original program failed or timed out; see run.log")
                if not summary["signature_check"]["passed"]:
                    raise RuntimeError("signature count or success marker check failed; see run.log")
            finally:
                build_outputs = {"main"} | {entry["path"][:-2] + ".o" for entry in records if entry["path"].endswith(".c")}
                copy_after = inspect_sources(work, records, allowed_extra=build_outputs)
                write_json(output / "build_source_after.json", copy_after)
                summary["build_source_unchanged"] = copy_after["passed"]
                if not copy_after["passed"]:
                    raise RuntimeError("build-copy source changed; see build_source_after.json")
        passed = True
    except KeyboardInterrupt:
        interrupted = True
        summary["errors"].append("Interrupted by user; no successful baseline claimed.")
    except Exception as error:
        summary["errors"].append(type(error).__name__ + ": " + str(error))
    finally:
        if records is not None:
            try:
                after = inspect_sources(source, records)
                write_json(output / "source_after.json", after)
                summary["original_source_unchanged"] = after["passed"]
                if not after["passed"]:
                    passed = False
                    summary["errors"].append("Original source snapshot differs after the run; see source_after.json.")
            except Exception as error:
                passed = False
                summary["errors"].append("Post-run source check: " + str(error))
        summary["status"] = "passed" if passed else "failed"
        summary["finished_at_utc"] = utc_now()
        summary["artifacts"] = {path.name: {"sha256": sha256(path), "size_bytes": path.stat().st_size}
                                for path in sorted(output.iterdir()) if path.is_file() and path.name != "baseline.json"}
        write_json(output / "baseline.json", summary)
    print(("PASS" if passed else "FAIL") + ": " + str(output / "baseline.json"), flush=True)
    for error in summary["errors"]:
        print(error, file=sys.stderr)
    return 0 if passed else (130 if interrupted else 1)


if __name__ == "__main__":
    raise SystemExit(main())
