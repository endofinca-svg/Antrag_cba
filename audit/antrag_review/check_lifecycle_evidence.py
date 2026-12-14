#!/usr/bin/env python3
"""Check saved Stage-4 evidence and reject incomplete public JSON transcripts.

This performs no key generation or signing. Negative controls only change the
already-public boolean event records in memory; original records stay intact.
"""

import argparse
from copy import deepcopy
import json
from pathlib import Path

from run_baseline import sha256, utc_now, write_json
from run_lifecycle import validate_transcript


HERE = Path(__file__).resolve().parent


def encode(rows):
    return "\n".join(json.dumps(row, separators=(",", ":")) for row in rows) + "\n"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--evidence", type=Path, default=HERE / "lifecycle")
    parser.add_argument("--output", type=Path, default=HERE / "lifecycle_validation_results.json")
    args = parser.parse_args()
    evidence, output = args.evidence.resolve(), args.output.resolve()
    if output.exists():
        parser.error("output exists; choose a new path")
    result = {"schema_version": 1, "checked_at_utc": utc_now(),
              "checker_sha256": sha256(Path(__file__)), "status": "running",
              "scope": "Saved evidence identity and public-transcript parser checks; no cryptographic rerun.",
              "errors": [], "controls": []}
    try:
        artifacts = json.loads((evidence / "artifacts.json").read_text())
        identities = {}
        for name, expected in artifacts["files"].items():
            path = evidence / name
            if path.parent != evidence:
                raise ValueError("invalid artifact name")
            identities[name] = {"sha256": sha256(path), "size_bytes": path.stat().st_size}
            if identities[name] != expected:
                raise ValueError("saved artifact differs: " + name)
        result["artifact_identity"] = identities
        summary = json.loads((evidence / "checks.json").read_text())
        result["input_identity"] = {name: sha256(HERE / name)
                                    for name in summary["input_sha256"]}
        if summary["status"] != "passed" or result["input_identity"] != summary["input_sha256"]:
            raise ValueError("run status or audit input identity differs")
        protocol = json.loads((HERE / "lifecycle_protocol.json").read_text())
        result["runs"] = {}
        for run in protocol["runs"]:
            name = run["name"]
            text = (evidence / (name + ".jsonl")).read_text()
            validated = validate_transcript(text, run["keys"], run["signatures_per_key"], protocol)
            if validated != summary["runs"][name]["validation"]:
                raise ValueError("saved summary differs from transcript: " + name)
            result["runs"][name] = validated

        original = [json.loads(line) for line in (evidence / "cohort.jsonl").read_text().splitlines()]

        def rejected(name, text):
            try:
                validate_transcript(text, 10, 3, protocol)
            except (ValueError, KeyError, TypeError) as error:
                result["controls"].append({"name": name, "rejected": True,
                                           "reason": str(error)})
            else:
                result["controls"].append({"name": name, "rejected": False})

        rows = deepcopy(original)
        del rows[3]
        rejected("missing_after_sign_event", encode(rows))
        rows = deepcopy(original)
        del rows[3]["unchanged_from_before_sign"]["integer"]
        rejected("missing_integer_group", encode(rows))
        rows = deepcopy(original)
        rows[3]["checks"]["gso"] = False
        rejected("failed_relation_with_success_summary", encode(rows))
        rows = deepcopy(original)
        rows[3]["unchanged_from_before_sign"]["integer"] = False
        rejected("changed_integer_group_with_success_summary", encode(rows))
        rows = deepcopy(original)
        rows[4]["signature_verified"] = False
        rejected("failed_verification_with_success_summary", encode(rows))
        rows = deepcopy(original)
        rows[2], rows[3] = rows[3], rows[2]
        rejected("events_in_wrong_order", encode(rows))
        rows = deepcopy(original)
        rows[3]["checks"]["gso"] = 1
        rejected("numeric_one_instead_of_boolean", encode(rows))
        rows = deepcopy(original)
        rows[3]["checks"]["gso"] = float("nan")
        rejected("nonfinite_json_value", encode(rows))
        rows = deepcopy(original)
        rows[-1]["signature_count"] -= 1
        rejected("incorrect_summary_count", encode(rows))
        rows = deepcopy(original)
        rows[1]["unique_integer_key_so_far"] = False
        rejected("repeated_key_flag", encode(rows))
        rows = deepcopy(original)
        rows[0]["abs_tolerance"] *= 100
        rejected("altered_predeclared_tolerance", encode(rows))
        rejected("duplicate_json_member", encode(original).replace(
            '"passed":true', '"passed":false,"passed":true', 1))
        rows = deepcopy(original)
        rows[3]["unexpected_field"] = "unexpected"
        rejected("unexpected_output_field", encode(rows))
        if not all(row["rejected"] for row in result["controls"]):
            raise ValueError("a negative transcript control was incorrectly accepted")
        result["status"] = "passed"
    except Exception as error:
        result["status"] = "failed"
        result["errors"].append(type(error).__name__ + ": " + str(error))
    output.parent.mkdir(parents=True, exist_ok=True)
    write_json(output, result)
    print(result["status"].upper() + ": " + str(output))
    return 0 if result["status"] == "passed" else 1


if __name__ == "__main__":
    raise SystemExit(main())
