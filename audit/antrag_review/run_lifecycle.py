#!/usr/bin/env python3
"""Run the Stage-4 self-generated-key lifecycle checks without key output.

Build the unmodified upstream snapshot in a temporary directory. Link an
independent observation driver with the very same original .o files except
main.o. Validate a 1x1 pilot, then a 10x3 cohort, against a strict transcript
contract. Every invocation requires a new output directory.
"""

import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import shlex
import shutil
import sys
import tempfile

from run_baseline import (check_signatures, environment, inspect_sources,
                          integer_define, load_manifest, run_logged,
                          sha256, utc_now, write_json)
from run_representation import (compare_environment, inspect_baseline,
                                inspect_simulation_sources)


HERE = Path(__file__).resolve().parent
GROUPS = ("integer", "basis_fft", "gso", "beta", "sigma")
CHECKS = ("ntru", "public_ring", "public_fft", "integer_odd_sums",
          "basis_fft", "gso", "beta", "sigma", "all_finite")
STATE_FIELDS = {"type", "case_id", "signature_id", "event", "checks",
                "unchanged_from_generated", "unchanged_from_before_sign",
                "unique_integer_key_so_far", "signature_verified", "passed"}


def require(condition, message):
    if not condition:
        raise ValueError(message)


def strict_int(actual, expected):
    return type(actual) is int and actual == expected


def literal_make_variable(text, name):
    # Horizontal whitespace only: an empty assignment must not consume the
    # following Makefile line. Original flags remain unchanged.
    values = []
    for line in text.splitlines():
        match = re.fullmatch(re.escape(name) + r"[ \t]*=[ \t]*(.*?)[ \t]*", line)
        if match:
            values.append(match.group(1))
    require(len(values) == 1 and "$" not in values[0], "nonliteral Makefile variable: " + name)
    return shlex.split(values[0])


def true_map(value, fields, where):
    require(type(value) is dict and set(value) == set(fields), where + ": wrong fields")
    require(all(value[name] is True for name in fields), where + ": not all booleans true")


def unique_object(pairs):
    value = {}
    for name, item in pairs:
        require(name not in value, "duplicate JSON object member")
        value[name] = item
    return value


def validate_transcript(text, keys, signatures, protocol):
    """Fail closed on omissions, extra output, wrong ordering or any false flag."""
    lines = text.splitlines()
    require(bool(lines), "empty transcript")
    records = [json.loads(line, object_pairs_hook=unique_object) for line in lines]
    count = keys * (1 + 3 * signatures)
    require(len(records) == count + 2, "wrong total record count")
    config = records[0]
    expected = {"type": "configuration", "schema_version": 1, "keys": keys,
                "signatures_per_key": signatures,
                "abs_tolerance": protocol["relation_tolerance"]["absolute"],
                "rel_tolerance": protocol["relation_tolerance"]["relative"],
                "fingerprint": "SHAKE256-256-per-field",
                "rng": "upstream-seed_rng-once", "n": protocol["degree"]}
    require(type(config) is dict and set(config) == set(expected), "configuration fields differ")
    require(config == expected, "configuration differs from protocol")
    for name in ("schema_version", "keys", "signatures_per_key", "n"):
        require(strict_int(config[name], expected[name]), "configuration integer type: " + name)
    for name in ("abs_tolerance", "rel_tolerance"):
        require(type(config[name]) is float, "configuration tolerance type: " + name)

    expected_events = []
    for case in range(1, keys + 1):
        expected_events.append((case, 0, "generated"))
        for call in range(1, signatures + 1):
            expected_events.extend((case, call, event) for event in
                                   ("before_sign", "after_sign", "after_verify"))
    for row, (case, call, event) in zip(records[1:-1], expected_events):
        label = f"case {case}, call {call}, {event}"
        require(type(row) is dict and set(row) == STATE_FIELDS, label + ": wrong state fields")
        require(row["type"] == "state" and row["event"] == event, label + ": wrong event")
        require(strict_int(row["case_id"], case) and strict_int(row["signature_id"], call),
                label + ": wrong indexes")
        true_map(row["checks"], CHECKS, label + " checks")
        require(row["passed"] is True, label + ": passed is not true")
        if event == "generated":
            require(row["unique_integer_key_so_far"] is True, label + ": key repetition")
            require(row["unchanged_from_generated"] is None, label + ": unexpected comparison")
        else:
            require(row["unique_integer_key_so_far"] is None, label + ": unexpected uniqueness result")
            true_map(row["unchanged_from_generated"], GROUPS, label + " versus generation")
        if event in ("after_sign", "after_verify"):
            true_map(row["unchanged_from_before_sign"], GROUPS, label + " versus before_sign")
        else:
            require(row["unchanged_from_before_sign"] is None, label + ": unexpected call comparison")
        if event == "after_verify":
            require(row["signature_verified"] is True, label + ": verification failed")
        else:
            require(row["signature_verified"] is None, label + ": unexpected verification result")

    summary = records[-1]
    expected_summary = {"type": "summary", "key_count": keys,
                        "signature_count": keys * signatures,
                        "verified_signatures": keys * signatures,
                        "events_count": count, "keys_requested": keys,
                        "signatures_requested": keys * signatures, "all_passed": True}
    require(type(summary) is dict and set(summary) == set(expected_summary), "wrong summary fields")
    require(summary == expected_summary, "summary differs from complete successful execution")
    for name in set(summary) - {"type", "all_passed"}:
        require(strict_int(summary[name], expected_summary[name]), "wrong summary integer: " + name)
    require(summary["all_passed"] is True, "summary all_passed is not true")
    return {"passed": True, "keys": keys, "signatures_per_key": signatures,
            "signatures_verified": keys * signatures, "state_records": count,
            "relation_checks_per_state": len(CHECKS),
            "relation_boolean_results": count * len(CHECKS),
            "generated_comparison_group_results": keys * signatures * 3 * len(GROUPS),
            "before_sign_comparison_group_results": keys * signatures * 2 * len(GROUPS),
            "within_process_key_non_repetition": True,
            "scope": "Boolean consistency and boundary fingerprint equality; no acquisition or recovery experiment."}


def previous_evidence():
    baseline = inspect_baseline()
    artifacts = json.loads((HERE / "representation/artifacts.json").read_text(encoding="utf-8"))
    rows = {}
    for name, info in artifacts["files"].items():
        path = HERE / "representation" / name
        require(path.parent == HERE / "representation", "invalid prior artifact name")
        rows[name] = {"sha256": sha256(path), "size_bytes": path.stat().st_size}
        require(rows[name] == info, "stage-3 artifact changed: " + name)
    prior = json.loads((HERE / "representation/checks.json").read_text())
    require(prior["status"] == "passed", "previous representation stage not passed")
    for name, expected in prior["input_hashes"].items():
        require(sha256(HERE / name) == expected, "stage-3 input changed: " + name)
    unchanged_files = ("SOURCE.json", "run_baseline.py", "run_representation.py",
                       "representation_probe.c", "representation_report.md", "source_review.md",
                       "simulation_representation.json", "representation/artifacts.json")
    return {"passed": baseline["passed"], "baseline": baseline,
            "representation_artifacts": rows,
            "reference_files": {name: sha256(HERE / name) for name in unchanged_files}}


def object_manifest(work, names):
    return {name: {"sha256": sha256(work / name), "size_bytes": (work / name).stat().st_size}
            for name in names}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=HERE / "lifecycle_results")
    args = parser.parse_args()
    output = args.output.resolve()
    source = HERE.parent / "antrag"
    if output == source or source in output.parents:
        parser.error("output must be outside the upstream source directory")
    if output.exists():
        parser.error("output already exists; choose a new --output directory")
    output.mkdir(parents=True)
    result = {"schema_version": 1, "stage": 4, "status": "running", "errors": [],
              "started_at_utc": utc_now(), "invocation": [sys.executable, *sys.argv],
              "runs": {}, "original_program_executed_this_run": False,
              "scope": "Observed self-generated-key lifecycle checks; original-build review is documented separately."}
    write_json(output / "checks.json", result)
    original_records = None
    before = previous = simulation_before = None
    simulation_manifest = None
    passed = False
    interrupted = False
    try:
        protocol = json.loads((HERE / "lifecycle_protocol.json").read_text(encoding="utf-8"))
        require(protocol["runs"] == [{"name": "pilot", "keys": 1, "signatures_per_key": 1},
                                     {"name": "cohort", "keys": 10, "signatures_per_key": 3}],
                "unexpected execution protocol")
        result["reference_commit"] = protocol["reference_commit"]
        result["input_sha256"] = {name: sha256(HERE / name) for name in
                                  ("SOURCE.json", "lifecycle_protocol.json", "lifecycle_probe.c",
                                   "run_lifecycle.py", "run_baseline.py", "run_representation.py")}
        manifest, original_records = load_manifest(HERE / "SOURCE.json")
        before = inspect_sources(source, original_records)
        previous = previous_evidence()
        simulation_manifest = json.loads((HERE / "simulation_representation.json").read_text())
        simulation_before = inspect_simulation_sources(simulation_manifest)
        require(before["passed"] and previous["passed"] and simulation_before["passed"],
                "input or previous-evidence identity check failed")
        result["upstream_commit"] = manifest["commit"]
        current_environment = environment()
        current_environment["additional_toolchain_environment"] = {
            name: os.environ[name] for name in ("GCC_EXEC_PREFIX", "COMPILER_PATH", "MAKEFILES")
            if name in os.environ}
        write_json(output / "environment.json", current_environment)
        result["baseline_environment_comparison"] = compare_environment(
            current_environment, json.loads((HERE / "baseline/environment.json").read_text()))
        makefile = (source / "Makefile").read_text()
        cc = literal_make_variable(makefile, "CC")
        cflags = literal_make_variable(makefile, "CFLAGS")
        ldflags = literal_make_variable(makefile, "LDFLAGS")
        libs = literal_make_variable(makefile, "LDLIBS")
        require(cc == ["gcc"] and cflags == ["-Wall", "-Wextra", "-march=native", "-O3"]
                and ldflags == [] and libs == ["-lm"], "pinned build configuration differs")
        result["build_configuration"] = {"compiler": cc, "cflags": cflags,
                                         "ldflags": ldflags, "libraries": libs,
                                         "observation_change": "new driver, same original object files except main.o"}
        with tempfile.TemporaryDirectory(prefix="antrag-lifecycle-") as directory:
            work = Path(directory) / "source"
            shutil.copytree(source, work, copy_function=shutil.copy2)
            require(inspect_sources(work, original_records)["passed"], "temporary source copy differs")
            print("Building the unchanged upstream program with its original Makefile.", flush=True)
            build = run_logged(["make"], work, output / "original_build.log", 120)
            result["original_build"] = build
            require(build["exit_code"] == 0 and not build["timed_out"], "original build failed")
            baseline = json.loads((HERE / "baseline/baseline.json").read_text())
            executable = work / "main"
            result["original_executable"] = {"sha256": sha256(executable),
                                              "size_bytes": executable.stat().st_size}
            identical = result["original_executable"]["sha256"] == baseline["executable"]["sha256"]
            result["original_binary_identical_to_baseline"] = identical
            if identical:
                result["original_functional_baseline"] = {
                    "method": "reuse of previously executed, byte-identical binary baseline",
                    "baseline_sha256": sha256(HERE / "baseline/baseline.json"),
                    "original_run_log_sha256": sha256(HERE / "baseline/run.log"),
                    "passed": True}
            else:
                print("Binary identity differs: rerunning the original functional baseline.", flush=True)
                original_run = run_logged(["./main"], work, output / "original_run.log", 600)
                result["original_program_executed_this_run"] = True
                expected = integer_define((source / "main.c").read_text(), "SIGNVERIF_TESTS")
                validation = check_signatures((output / "original_run.log").read_text(), expected)
                result["original_functional_baseline"] = {"method": "fresh original execution",
                                                           "run": original_run, "validation": validation,
                                                           "passed": validation["passed"]}
                require(original_run["exit_code"] == 0 and not original_run["timed_out"]
                        and validation["passed"], "fresh original functional baseline failed")
            objects = sorted(Path(row["path"]).with_suffix(".o").as_posix()
                             for row in original_records if row["path"].endswith(".c"))
            linked_objects = [name for name in objects if name != "main.o"]
            objects_before = object_manifest(work, objects)
            print("Compiling the observation driver; reusing unchanged upstream objects.", flush=True)
            compile_command = [*cc, *cflags, "-I", str(work), "-c", str(HERE / "lifecycle_probe.c"),
                               "-o", "lifecycle_probe.o"]
            result["observer_compile"] = run_logged(compile_command, work, output / "observer_compile.log", 120)
            require(result["observer_compile"]["exit_code"] == 0
                    and not result["observer_compile"]["timed_out"], "observer compile failed")
            link_command = [*cc, *cflags, *ldflags, "lifecycle_probe.o", *linked_objects,
                            *libs, "-o", "lifecycle_probe"]
            result["observer_link"] = run_logged(link_command, work, output / "observer_link.log", 120)
            require(result["observer_link"]["exit_code"] == 0
                    and not result["observer_link"]["timed_out"], "observer link failed")
            result["observer_executable"] = {"sha256": sha256(work / "lifecycle_probe"),
                                              "size_bytes": (work / "lifecycle_probe").stat().st_size}
            for run in protocol["runs"]:
                name = run["name"]
                print(f"Running {name}: {run['keys']} complete generations, "
                      f"{run['signatures_per_key']} signatures per key.", flush=True)
                command = ["./lifecycle_probe", "--keys", str(run["keys"]),
                           "--signatures", str(run["signatures_per_key"])]
                execution = run_logged(command, work, output / (name + ".jsonl"), 120)
                result["runs"][name] = {"execution": execution}
                require(execution["exit_code"] == 0 and not execution["timed_out"], name + " execution failed")
                validation = validate_transcript((output / (name + ".jsonl")).read_text(),
                                                 run["keys"], run["signatures_per_key"], protocol)
                result["runs"][name]["validation"] = validation
                write_json(output / "checks.json", result)
            objects_after = object_manifest(work, objects)
            object_record = {"all_original_objects_before": objects_before,
                             "all_original_objects_after": objects_after,
                             "observer_linked_original_objects": linked_objects,
                             "excluded_original_object": "main.o",
                             "all_objects_unchanged": objects_before == objects_after,
                             "note": "Same relocatable objects; final executables have different drivers and link relocations."}
            write_json(output / "object_identity.json", object_record)
            require(object_record["all_objects_unchanged"], "original objects changed")
            allowed = ["main", *objects, "lifecycle_probe", "lifecycle_probe.o"]
            copied_after = inspect_sources(work, original_records, allowed_extra=allowed)
            write_json(output / "build_source_after.json", copied_after)
            require(copied_after["passed"], "build-copy original source changed")
        passed = True
    except KeyboardInterrupt:
        interrupted = True
        result["errors"].append("Interrupted; no successful result claimed.")
    except Exception as error:
        result["errors"].append(type(error).__name__ + ": " + str(error))
    finally:
        integrity = {}
        try:
            if original_records is not None:
                integrity["upstream_before"] = before
                integrity["upstream_after"] = inspect_sources(source, original_records)
            if previous is not None:
                integrity["previous_evidence_before"] = previous
                integrity["previous_evidence_after"] = previous_evidence()
                integrity["previous_evidence_unchanged"] = previous == integrity["previous_evidence_after"]
            if simulation_manifest is not None:
                integrity["simulation_before"] = simulation_before
                integrity["simulation_after"] = inspect_simulation_sources(simulation_manifest)
            if "input_sha256" in result:
                integrity["audit_inputs_unchanged"] = all(
                    sha256(HERE / name) == digest for name, digest in result["input_sha256"].items())
            integrity["passed"] = bool(integrity) and all(
                (value.get("passed", True) if isinstance(value, dict) else value)
                for value in integrity.values())
            require(integrity["passed"], "input/evidence integrity failed")
        except Exception as error:
            passed = False
            integrity["passed"] = False
            result["errors"].append("Final integrity check: " + str(error))
        write_json(output / "source_integrity.json", integrity)
        result["source_integrity_passed"] = integrity.get("passed", False)
        result["status"] = "passed" if passed else "failed"
        result["finished_at_utc"] = utc_now()
        result["not_established"] = ["physical DRAM residence/remanence/readback",
                                     "continuous invariance from boundary observations alone",
                                     "statistical independence of generated keys",
                                     "exact equality without a fingerprint-collision assumption"]
        write_json(output / "checks.json", result)
        write_json(output / "artifacts.json", {
            "schema_version": 1,
            "files": {path.name: {"sha256": sha256(path), "size_bytes": path.stat().st_size}
                      for path in sorted(output.iterdir()) if path.is_file() and path.name != "artifacts.json"}})
    print(("PASS" if passed else "FAIL") + ": " + str(output / "checks.json"), flush=True)
    for error in result["errors"]:
        print(error, file=sys.stderr)
    return 0 if passed else (130 if interrupted else 1)


if __name__ == "__main__":
    raise SystemExit(main())
