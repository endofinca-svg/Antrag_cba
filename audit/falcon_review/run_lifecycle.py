#!/usr/bin/env python3
"""Record public API events in one Falcon test window; do not inspect key content."""

import argparse
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import platform
import re
import shlex
import shutil
import sys
import tempfile

import run_baseline as base


ROOT = Path(__file__).resolve().parents[2]
REVIEW = ROOT / "audit/falcon_review"


def observed_manifest(work, original, protocol):
    """Describe the authorized source copy, not the upstream source tree."""
    records, tree = [], []
    names = [row["filename"] for row in original["files"]] + protocol["observer"]["files"]
    original_rows = {row["filename"]: row for row in original["files"]}
    for name in sorted(names):
        path = work / name
        info = base.identity(path)
        if name == "test_falcon.c":
            if info["sha256"] != protocol["temporary_copy_patch"]["expected_patched_sha256"]:
                raise RuntimeError("Patched caller differs from the registered patch result")
        elif name in original_rows:
            if info["sha256"] != original_rows[name]["sha256"]:
                raise RuntimeError("Unexpected upstream change in build copy: " + name)
        elif info != base.identity(REVIEW / name):
            raise RuntimeError("Observer input copy differs: " + name)
        blob = base.git_hash("blob", path.read_bytes())
        records.append({"filename": name, **info, "git_blob_sha": blob})
        tree.append(b"100644 " + name.encode() + b"\0" + bytes.fromhex(blob))
    return {"scope": "17 unchanged upstream files, one patched test caller, two observer files",
            "materialized_snapshot": {"git_tree_sha": base.git_hash("tree", b"".join(tree))},
            "files": records}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, help="New evidence directory; never overwrite a previous run")
    args = parser.parse_args()
    output = (args.output or REVIEW / "results" / ("events-" + datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ"))).resolve()
    output.mkdir(parents=True, exist_ok=False)
    protocol_path = REVIEW / "lifecycle_protocol.json"
    protocol = json.loads(protocol_path.read_text())
    baseline_protocol_path = REVIEW / protocol["baseline_protocol"]
    baseline_protocol = json.loads(baseline_protocol_path.read_text())
    manifest = json.loads((REVIEW / "SOURCE.json").read_text())
    baseline_result = json.loads((REVIEW / protocol["baseline_result"]).read_text())
    inventory = json.loads((REVIEW / "representation_inventory.json").read_text())
    source = ROOT / protocol["source_directory"]
    config = baseline_protocol["build"]
    object_names = [stem + ".o" for stem in config["object_stems"]] + ["lifecycle_probe.o"]
    artifact_names = object_names + ["test_falcon"]
    env = dict(os.environ)
    for key in base.REMOVED_BUILD_ENV:
        env.pop(key, None)
    env["LC_ALL"] = "C"
    env["FALCON_AUDIT_EVENTS_PATH"] = str(output / "events.jsonl")
    inputs = ["run_lifecycle.py", "run_baseline.py", "lifecycle_protocol.json", "baseline_protocol.json",
              "SOURCE.json", "lifecycle_probe.h", "lifecycle_probe.c", "lifecycle_observer.patch",
              "representation_inventory.json", "baseline/result.json", "baseline/run.log"]
    result = {
        "schema_version": 1, "status": "running", "started_at_utc": base.utc_now(),
        "scope": protocol["scope"], "stage2_complete": False,
        "public_event_check": "running", "content_integrity_check": "not_executed",
        "post_signing_integer_retention": "not_checked", "integer_float_joint_presence": "not_checked",
        "secret_content_reads_by_observer": False, "secret_fingerprints_computed_by_observer": False,
        "input_files": {str((REVIEW / name).relative_to(ROOT)): base.identity(REVIEW / name) for name in inputs},
        "content_status_matrix": {row["id"]: row["runtime_integrity"] for row in inventory["representations"]},
        "checks": {}, "source_checks": {}, "commands": {}, "artifacts": {}, "failures": [],
        "test_program_executions": 0,
    }
    base.write_json(output / "result.json", result)
    environment = {"platform": platform.platform(), "machine": platform.machine(),
                   "python": sys.version, "libc": platform.libc_ver(),
                   "compiler_path": shutil.which(config["compiler"], path=env.get("PATH")),
                   "child_environment_policy": {"locale": "C", "removed_variable_names": list(base.REMOVED_BUILD_ENV)},
                   "tools": {}, "effective_macros": {}}
    temporary, prepared = None, None
    try:
        for name, command in {
            "compiler": [config["compiler"], "--version"],
            "compiler_target": [config["compiler"], "-dumpmachine"],
            "make": ["make", "--version"], "linker": ["ld", "--version"],
            "patch": ["patch", "--version"],
        }.items():
            environment["tools"][name] = base.capture(command, ROOT, env)
        result["git_head"] = base.capture(["git", "rev-parse", "HEAD"], ROOT, env)
        git_tree = base.capture(["git", "ls-tree", "HEAD", "--", protocol["source_directory"]], ROOT, env)
        result["git_source_tree"] = git_tree
        result["checks"]["original_git_tree_matches"] = git_tree["returncode"] == 0 and git_tree["output"] == (
            "040000 tree " + protocol["source_tree_sha"] + "\t" + protocol["source_directory"])
        result["checks"]["baseline_evidence_matches"] = baseline_result["status"] == "passed" and (
            base.identity(REVIEW / "baseline/run.log") == baseline_result["evidence_files"]["run.log"])
        result["checks"]["content_matrix_is_unmeasured"] = all(
            state == "not_checked" for row in result["content_status_matrix"].values() for state in row.values())
        result["source_checks"]["original_before"] = base.inspect_sources(source, manifest)
        result["checks"]["original_source_before"] = result["source_checks"]["original_before"]["passed"]
        if not all(result["checks"].values()):
            raise RuntimeError("Source, baseline, or scope gate failed")
        temporary = tempfile.TemporaryDirectory(prefix="falcon-public-events-")
        work = Path(temporary.name)
        for row in manifest["files"]:
            shutil.copyfile(source / row["filename"], work / row["filename"])
        result["source_checks"]["copy_before_patch"] = base.inspect_sources(work, manifest)
        result["checks"]["original_copy_matches"] = result["source_checks"]["copy_before_patch"]["passed"]
        if not result["checks"]["original_copy_matches"]:
            raise RuntimeError("Original copy verification failed")
        print("Verified 18 original files. Applying public-event patch to the temporary test caller only.", flush=True)
        patch = base.run_logged(["patch", "--batch", "--forward", "-p1", "-i", str(REVIEW / "lifecycle_observer.patch")],
                                work, env, output / "patch.log", 30)
        result["commands"]["patch"] = patch
        result["checks"]["patch_applied"] = base.succeeded(patch)
        if not result["checks"]["patch_applied"]:
            raise RuntimeError("Registered patch failed")
        for name in protocol["observer"]["files"]:
            shutil.copyfile(REVIEW / name, work / name)
        prepared = observed_manifest(work, manifest, protocol)
        base.write_json(output / "observer_source_manifest.json", prepared)
        result["source_checks"]["observer_before"] = base.inspect_sources(work, prepared)
        result["checks"]["only_authorized_observer_changes"] = result["source_checks"]["observer_before"]["passed"]
        if not result["checks"]["only_authorized_observer_changes"]:
            raise RuntimeError("Unexpected observer source entries")
        preprocess = [config["compiler"], *config["cflags"], "-dM", "-E", "test_falcon.c"]
        processed = base.run_logged(preprocess, work, env, output / "compiler_macros.log", 60)
        result["commands"]["preprocess"] = processed
        macros = dict(re.findall(r"^#define (\w+) (.*)$", (output / "compiler_macros.log").read_text(), re.MULTILINE))
        wanted = set(baseline_protocol["expected_effective_macros"]) | {"FALCON_LE", "FALCON_UNALIGNED"}
        environment["effective_macros"] = {name: macros.get(name) for name in sorted(wanted)}
        result["checks"]["effective_configuration_matches_baseline"] = base.succeeded(processed) and all(
            macros.get(name) == value for name, value in baseline_protocol["expected_effective_macros"].items())
        base.write_json(output / "environment.json", environment)
        if not result["checks"]["effective_configuration_matches_baseline"]:
            raise RuntimeError("Compiler configuration differs from the baseline protocol")
        observer_compile = [config["compiler"], *config["cflags"], "-c", "-o", "lifecycle_probe.o", "lifecycle_probe.c"]
        compiled_probe = base.run_logged(observer_compile, work, env, output / "observer_build.log", 60)
        result["commands"]["observer_compile"] = compiled_probe
        result["checks"]["observer_compiled"] = base.succeeded(compiled_probe)
        if not result["checks"]["observer_compiled"]:
            raise RuntimeError("Public-event observer compilation failed")
        print("Building original suite plus public-event observer with the recorded GCC configuration.", flush=True)
        build_command = ["make", "CC=gcc", "LD=gcc", "LIBS=-lm", "OBJ=" + " ".join(object_names[1:]), "test_falcon"]
        built = base.run_logged(build_command, work, env, output / "build.log", config["timeout_seconds"])
        result["commands"]["build"] = built
        result["checks"]["build_succeeded"] = base.succeeded(built)
        commands = [shlex.split(line) for line in (output / "build.log").read_text().splitlines()
                    if line.startswith(config["compiler"] + " ")]
        expected_commands = [[config["compiler"], *config["cflags"], "-c", "-o", stem + ".o", stem + ".c"]
                             for stem in config["object_stems"]]
        expected_commands.append([config["compiler"], *config["ldflags"], "-o", "test_falcon", *object_names, *config["libs"]])
        result["actual_build_commands"] = [observer_compile, *commands]
        result["checks"]["actual_build_commands_match"] = commands == expected_commands
        if not result["checks"]["build_succeeded"] or not result["checks"]["actual_build_commands_match"]:
            raise RuntimeError("Build command gate failed")
        for name in artifact_names:
            path = work / name
            if path.is_file() and not path.is_symlink():
                result["artifacts"][name] = base.identity(path)
        result["checks"]["all_artifacts_recorded"] = set(result["artifacts"]) == set(artifact_names)
        if not result["checks"]["all_artifacts_recorded"]:
            raise RuntimeError("Missing observer-build artifacts")
        print("Running the full original test sequence once; observing only K/B/S/V public events.", flush=True)

        def record_start():
            result["test_program_executions"] += 1
            base.write_json(output / "result.json", result)

        ran = base.run_logged(baseline_protocol["run"]["command"], work, env, output / "run.log",
                              baseline_protocol["run"]["timeout_seconds"], on_start=record_start)
        result["commands"]["run"] = ran
        result["checks"]["test_process_succeeded"] = base.succeeded(ran)
        result["test_output"] = base.assess_output((output / "run.log").read_text(), baseline_protocol)
        for name in ("all_13_suites_completed", "external_api_complete_line_matches",
                     "floating_point_block_digest_matches", "both_nist_kats_passed"):
            result["checks"][name] = result["test_output"][name]
        result["checks"]["original_output_matches_baseline"] = (
            (output / "run.log").read_bytes() == (REVIEW / "baseline/run.log").read_bytes())
        events_file = output / "events.jsonl"
        if events_file.is_file() and not events_file.is_symlink():
            result["public_events"] = [json.loads(line) for line in events_file.read_text().splitlines()]
        else:
            result["public_events"] = []
        result["checks"]["exact_selected_public_events"] = result["public_events"] == protocol["expected_events"]
    except Exception as exc:
        result["failures"].append(type(exc).__name__ + ": " + str(exc))
    finally:
        result["source_checks"]["original_after"] = base.inspect_sources(source, manifest)
        result["checks"]["original_source_after"] = result["source_checks"]["original_after"]["passed"]
        if temporary is not None:
            if prepared is not None:
                result["source_checks"]["observer_after"] = base.inspect_sources(Path(temporary.name), prepared, artifact_names)
                result["checks"]["observer_sources_unchanged_during_run"] = result["source_checks"]["observer_after"]["passed"]
            temporary.cleanup()
        base.write_json(output / "environment.json", environment)
        result["checks"]["audit_inputs_unchanged"] = all(
            base.identity(ROOT / name) == info for name, info in result["input_files"].items())
        result["failures"].extend(name for name, passed in result["checks"].items() if not passed)
        if result["test_program_executions"] != 1 or "run" not in result["commands"]:
            result["failures"].append("full_test_program_not_run_once")
        result["evidence_files"] = {path.name: base.identity(path) for path in sorted(output.iterdir())
                                    if path.is_file() and path.name != "result.json"}
        result["public_event_check"] = "passed" if not result["failures"] else "failed"
        result["status"] = "partial" if not result["failures"] else "failed"
        result["finished_at_utc"] = base.utc_now()
        base.write_json(output / "result.json", result)
    print(json.dumps({"status": result["status"], "public_event_check": result["public_event_check"],
                      "content_integrity_check": result["content_integrity_check"],
                      "test_program_executions": result["test_program_executions"],
                      "output": str(output), "failures": result["failures"]}, ensure_ascii=False), flush=True)
    return 0 if result["public_event_check"] == "passed" else 1


if __name__ == "__main__":
    sys.exit(main())
