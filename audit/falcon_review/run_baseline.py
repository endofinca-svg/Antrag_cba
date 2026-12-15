#!/usr/bin/env python3
"""Run the unchanged Falcon test suite in a disposable source copy."""

import argparse
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import platform
import re
import shlex
import shutil
import signal
import subprocess
import sys
import tempfile
import time


ROOT = Path(__file__).resolve().parents[2]
REVIEW = ROOT / "audit/falcon_review"
REMOVED_BUILD_ENV = (
    "MAKEFLAGS", "MFLAGS", "GNUMAKEFLAGS", "MAKEOVERRIDES", "MAKEFILES",
    "CC", "CFLAGS", "CPPFLAGS", "LD", "LDFLAGS", "LIBS",
    "CPATH", "C_INCLUDE_PATH", "CPLUS_INCLUDE_PATH", "OBJC_INCLUDE_PATH",
    "LIBRARY_PATH", "COMPILER_PATH", "GCC_EXEC_PREFIX", "LD_PRELOAD",
    "LD_LIBRARY_PATH", "DEPENDENCIES_OUTPUT", "SUNPRO_DEPENDENCIES",
)


def utc_now():
    return datetime.now(timezone.utc).isoformat()


def write_json(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def identity(path):
    data = path.read_bytes()
    return {"size_bytes": len(data), "sha256": hashlib.sha256(data).hexdigest()}


def git_hash(kind, data):
    header = kind.encode() + b" " + str(len(data)).encode() + b"\0"
    return hashlib.sha1(header + data).hexdigest()


def inspect_sources(directory, manifest, allowed_extra=()):
    records, failures, tree = [], [], []
    expected = {row["filename"] for row in manifest["files"]}
    actual = {str(p.relative_to(directory)) for p in directory.rglob("*")}
    if not expected <= actual or actual - expected - set(allowed_extra):
        failures.append("source_entry_set_mismatch")
    for row in sorted(manifest["files"], key=lambda item: item["filename"].encode()):
        path = directory / row["filename"]
        regular = path.is_file() and not path.is_symlink()
        record = {"filename": row["filename"], "regular_file": regular}
        if regular:
            data = path.read_bytes()
            blob = git_hash("blob", data)
            record.update(identity(path))
            record["git_blob_sha"] = blob
            record["matches_manifest"] = (
                len(data) == row["size_bytes"]
                and blob == row["git_blob_sha"]
                and record["sha256"] == row["sha256"]
            )
            tree.append(b"100644 " + row["filename"].encode() + b"\0" + bytes.fromhex(blob))
        else:
            record["matches_manifest"] = False
        if not record["matches_manifest"]:
            failures.append("source_file_mismatch:" + row["filename"])
        records.append(record)
    tree_sha = git_hash("tree", b"".join(tree))
    if tree_sha != manifest["materialized_snapshot"]["git_tree_sha"]:
        failures.append("source_tree_mismatch")
    if directory.is_symlink() or not directory.is_dir():
        failures.append("source_directory_not_regular")
    return {"passed": not failures, "source_tree_sha": tree_sha,
            "file_count": len(records), "files": records, "failures": failures}


def capture(command, cwd, env):
    proc = subprocess.run(command, cwd=cwd, env=env, text=True,
                          stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                          timeout=30, check=False)
    return {"command": command, "returncode": proc.returncode, "output": proc.stdout.strip()}


def run_logged(command, cwd, env, log_path, timeout, on_start=None):
    started, start = utc_now(), time.monotonic()
    timed_out = False
    with log_path.open("xb") as log:
        proc = subprocess.Popen(command, cwd=cwd, env=env, stdout=log,
                                stderr=subprocess.STDOUT, start_new_session=True)
        try:
            if on_start is not None:
                on_start()
            returncode = proc.wait(timeout=timeout)
        except subprocess.TimeoutExpired:
            timed_out = True
            os.killpg(proc.pid, signal.SIGKILL)
            returncode = proc.wait()
        except BaseException:
            if proc.poll() is None:
                os.killpg(proc.pid, signal.SIGKILL)
                proc.wait()
            raise
    return {"command": command, "cwd": str(cwd), "started_at_utc": started,
            "finished_at_utc": utc_now(), "duration_seconds": round(time.monotonic() - start, 6),
            "returncode": returncode, "timed_out": timed_out,
            "signal": -returncode if returncode < 0 else None,
            "timeout_seconds": timeout, "log": log_path.name}


def succeeded(record):
    return record["returncode"] == 0 and not record["timed_out"]


def assess_output(log, protocol):
    lines = log.splitlines()
    run = protocol["run"]
    suites = []
    for label in run["suite_labels"]:
        found = [line for line in lines if line.startswith(label)]
        suites.append({"label": label, "line_count": len(found),
                       "completed": len(found) == 1 and found[0].endswith("done.")})
    api_line = "Test external API: " + "".join(
        f"[{logn}]" + "." * run["external_api_rounds_per_logn"]
        for logn in run["external_api_logn_values"]
    ) + "done."
    kats = {}
    for degree, digest in run["kat_expected_digests"].items():
        expected = (f"Test NIST KAT ({degree}): " + "." * run["kat_rounds_per_degree"]
                    + " " + digest + " done.")
        kats[degree] = {"expected_digest": digest, "complete_line_matches": lines.count(expected) == 1,
                        "skipped": any(line.startswith(f"Test NIST KAT ({degree}):")
                                       and "skipped" in line for line in lines)}
    fp = [line for line in lines if line.startswith("Test floating-point (block):")]
    return {"suites": suites, "all_13_suites_completed": all(row["completed"] for row in suites),
            "external_api_complete_line_matches": lines.count(api_line) == 1,
            "floating_point_block_digest_matches": len(fp) == 1 and fp[0].endswith(
                " " + run["floating_point_block_digest"] + " done."),
            "nist_kat": kats,
            "both_nist_kats_passed": all(row["complete_line_matches"] and not row["skipped"]
                                         for row in kats.values())}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, help="New evidence directory; existing directories are refused")
    args = parser.parse_args()
    output = (args.output or REVIEW / "results" / ("baseline-" + datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ"))).resolve()
    output.mkdir(parents=True, exist_ok=False)
    protocol_path, manifest_path = REVIEW / "baseline_protocol.json", REVIEW / "SOURCE.json"
    protocol = json.loads(protocol_path.read_text(encoding="utf-8"))
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    source = ROOT / protocol["source_directory"]
    build = protocol["build"]
    object_names = [stem + ".o" for stem in build["object_stems"]]
    artifact_names = object_names + ["test_falcon"]
    env = dict(os.environ)
    removed = [key for key in REMOVED_BUILD_ENV if key in env]
    for key in REMOVED_BUILD_ENV:
        env.pop(key, None)
    env["LC_ALL"] = "C"
    result = {"schema_version": 1, "status": "running", "started_at_utc": utc_now(),
              "scope": protocol["scope"], "input_files": {}, "checks": {},
              "commands": {}, "source_checks": {}, "artifacts": {}, "failures": [],
              "test_program_executions": 0,
              "lifecycle_observation": "not_run", "memory_observation": "not_run"}
    for path in (Path(__file__).resolve(), protocol_path, manifest_path):
        result["input_files"][str(path.relative_to(ROOT))] = identity(path)
    write_json(output / "result.json", result)
    environment = {"platform": platform.platform(), "machine": platform.machine(),
                   "python": sys.version, "libc": platform.libc_ver(),
                   "compiler_path": shutil.which(build["compiler"], path=env.get("PATH")),
                   "make_path": shutil.which("make", path=env.get("PATH")),
                   "child_environment_policy": {"locale": "C", "removed_variable_names": list(REMOVED_BUILD_ENV),
                                                "variables_present_and_removed": removed},
                   "tools": {}, "effective_macros": {}}
    temporary = None
    try:
        for name, command in {
            "compiler": [build["compiler"], "--version"],
            "compiler_target": [build["compiler"], "-dumpmachine"],
            "make": ["make", "--version"],
            "linker": ["ld", "--version"],
        }.items():
            environment["tools"][name] = capture(command, ROOT, env)
        result["git_head"] = capture(["git", "rev-parse", "HEAD"], ROOT, env)
        git_tree = capture(["git", "ls-tree", "HEAD", "--", protocol["source_directory"]], ROOT, env)
        result["git_source_tree"] = git_tree
        result["checks"]["git_source_tree_matches"] = git_tree["returncode"] == 0 and git_tree["output"] == (
            "040000 tree " + protocol["source_tree_sha"] + "\t" + protocol["source_directory"])
        result["source_checks"]["original_before"] = inspect_sources(source, manifest)
        result["checks"]["original_source_before"] = result["source_checks"]["original_before"]["passed"]
        if not all(result["checks"].values()):
            raise RuntimeError("Original source identity gate failed")
        temporary = tempfile.TemporaryDirectory(prefix="falcon-baseline-")
        work = Path(temporary.name)
        for row in manifest["files"]:
            shutil.copyfile(source / row["filename"], work / row["filename"])
        result["source_checks"]["build_copy_before"] = inspect_sources(work, manifest)
        result["checks"]["build_copy_before"] = result["source_checks"]["build_copy_before"]["passed"]
        if not result["checks"]["build_copy_before"]:
            raise RuntimeError("Build-copy source identity gate failed")
        print("Source identity verified: 18 unchanged files. Inspecting compiler configuration.", flush=True)
        preprocess = [build["compiler"], *build["cflags"], "-dM", "-E", "test_falcon.c"]
        config = run_logged(preprocess, work, env, output / "compiler_macros.log", 60)
        result["commands"]["preprocess"] = config
        macro_text = (output / "compiler_macros.log").read_text(encoding="utf-8", errors="replace")
        macros = dict(re.findall(r"^#define (\w+) (.*)$", macro_text, re.MULTILINE))
        wanted = set(protocol["expected_effective_macros"]) | {
            "FALCON_LE", "FALCON_UNALIGNED", "FALCON_ASM_CORTEXM4", "FALCON_FPU",
            "__GNUC__", "__GNUC_MINOR__", "__GNUC_PATCHLEVEL__"}
        environment["effective_macros"] = {key: macros.get(key) for key in sorted(wanted)}
        result["checks"]["effective_configuration_matches"] = succeeded(config) and all(
            macros.get(key) == value for key, value in protocol["expected_effective_macros"].items())
        write_json(output / "environment.json", environment)
        if not result["checks"]["effective_configuration_matches"]:
            raise RuntimeError("Effective compiler configuration gate failed")
        print("Building original test_falcon with GCC and original -O3 options.", flush=True)
        compiled = run_logged(build["command"], work, env, output / "build.log", build["timeout_seconds"])
        result["commands"]["build"] = compiled
        result["checks"]["build_succeeded"] = succeeded(compiled)
        build_lines = (output / "build.log").read_text(encoding="utf-8", errors="replace").splitlines()
        actual_commands = [shlex.split(line) for line in build_lines if line.startswith(build["compiler"] + " ")]
        expected_commands = [[build["compiler"], *build["cflags"], "-c", "-o", stem + ".o", stem + ".c"]
                             for stem in build["object_stems"]]
        expected_commands.append([build["compiler"], *build["ldflags"], "-o", "test_falcon",
                                  *object_names, *build["libs"]])
        result["checks"]["actual_build_commands_match"] = actual_commands == expected_commands
        result["actual_build_commands"] = actual_commands
        if not result["checks"]["build_succeeded"] or not result["checks"]["actual_build_commands_match"]:
            raise RuntimeError("Build or actual-command gate failed")
        for name in artifact_names:
            path = work / name
            if path.is_file() and not path.is_symlink():
                result["artifacts"][name] = identity(path)
        result["checks"]["all_build_artifacts_recorded"] = set(result["artifacts"]) == set(artifact_names)
        if not result["checks"]["all_build_artifacts_recorded"]:
            raise RuntimeError("Missing executable or object artifact")
        print("Running complete original test_falcon once; full output is being saved.", flush=True)
        def record_test_started():
            result["test_program_executions"] += 1
            write_json(output / "result.json", result)

        executed = run_logged(protocol["run"]["command"], work, env, output / "run.log",
                              protocol["run"]["timeout_seconds"], on_start=record_test_started)
        result["commands"]["run"] = executed
        result["checks"]["test_process_succeeded"] = succeeded(executed)
        output_checks = assess_output((output / "run.log").read_text(encoding="utf-8", errors="replace"), protocol)
        result["test_output"] = output_checks
        for key in ("all_13_suites_completed", "external_api_complete_line_matches",
                    "floating_point_block_digest_matches", "both_nist_kats_passed"):
            result["checks"][key] = output_checks[key]
        result["selected_route"] = {
            "functional_completion_confirmed": succeeded(executed) and output_checks["external_api_complete_line_matches"],
            "logn": 9, "rounds_in_original_external_api_test": 12,
            "dynamic_sign_api_calls_in_these_rounds": 36, "tree_sign_api_calls_in_these_rounds": 36,
            "counts_are_source_derived_conditional_on_test_completion": True,
            "retention_claim": "not_tested"}
    except Exception as exc:
        result["failures"].append(type(exc).__name__ + ": " + str(exc))
    finally:
        result["source_checks"]["original_after"] = inspect_sources(source, manifest)
        result["checks"]["original_source_after"] = result["source_checks"]["original_after"]["passed"]
        if temporary is not None:
            result["source_checks"]["build_copy_after"] = inspect_sources(Path(temporary.name), manifest, artifact_names)
            result["checks"]["build_copy_after"] = result["source_checks"]["build_copy_after"]["passed"]
            temporary.cleanup()
        write_json(output / "environment.json", environment)
        result["failures"].extend(key for key, value in result["checks"].items() if not value)
        if result["test_program_executions"] != 1 or "run" not in result["commands"]:
            result["failures"].append("complete_test_program_not_run")
        result["evidence_files"] = {path.name: identity(path) for path in sorted(output.iterdir())
                                    if path.is_file() and path.name != "result.json"}
        result["status"] = "passed" if not result["failures"] else "failed"
        result["finished_at_utc"] = utc_now()
        write_json(output / "result.json", result)
    print(json.dumps({"status": result["status"], "test_program_executions": result["test_program_executions"],
                      "output": str(output), "failures": result["failures"]}, ensure_ascii=False), flush=True)
    return 0 if result["status"] == "passed" else 1


if __name__ == "__main__":
    sys.exit(main())
