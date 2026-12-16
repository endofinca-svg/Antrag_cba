"""Validate and summarize scalar comparison records; never run a recovery method.

The input contains identifiers, declarations, Boolean outcomes and timings only.
Input hashes and information permissions are supplied declarations: this program
does not read underlying observations, keys, candidates or decoder outputs.
"""
from __future__ import annotations

import argparse
import csv
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
import hashlib
import io
import json
import math
from pathlib import Path
import re
import statistics
import sys
from typing import Iterable


FIELDNAMES = (
    "case_id", "key_id", "p01", "p10", "method", "status", "exact_fg",
    "wall_seconds", "time_limit_seconds", "integer_observation_sha256",
    "public_key_sha256", "extra_observation_sha256", "model_id",
    "environment_id", "implementation_id", "timing_scope", "stopping_reason",
    "trusted_total", "trusted_wrong",
)
METHODS = ("integer_reference", "joint_primary_fft")
KEY_IDS = tuple(range(20, 120))
RATES = (Decimal("0.01"), Decimal("0.05"), Decimal("0.10"))
STATUSES = {"completed", "timeout", "error", "not_run"}
HASH = re.compile(r"[0-9a-fA-F]{64}\Z")
MEASUREMENT_FIELDS = (
    "exact_fg", "wall_seconds", "time_limit_seconds",
    "integer_observation_sha256", "public_key_sha256", "extra_observation_sha256",
    "model_id", "environment_id", "implementation_id", "timing_scope",
    "trusted_total", "trusted_wrong",
)


class ValidationError(ValueError):
    """A scalar file is unsuitable for the registered comparison."""


@dataclass(frozen=True)
class Record:
    case_id: str
    key_id: int
    rate_index: int
    method: str
    status: str
    stopping_reason: str
    exact_fg: bool | None = None
    wall_seconds: float | None = None
    time_limit_seconds: float | None = None
    integer_observation_sha256: str = ""
    public_key_sha256: str = ""
    extra_observation_sha256: str = ""
    model_id: str = ""
    environment_id: str = ""
    implementation_id: str = ""
    timing_scope: str = ""
    trusted_total: int | None = None
    trusted_wrong: int | None = None

    @property
    def measured(self) -> bool:
        return self.status != "not_run"

    @property
    def success(self) -> bool:
        return self.status == "completed" and self.exact_fg is True


def require(condition: bool, message: str) -> None:
    if not condition:
        raise ValidationError(message)


def number(value: str, field: str) -> Decimal:
    try:
        result = Decimal(value)
    except InvalidOperation as exc:
        raise ValidationError(f"{field}: invalid number") from exc
    require(result.is_finite(), f"{field}: number must be finite")
    return result


def integer(value: str, field: str) -> int:
    require(bool(re.fullmatch(r"[0-9]+", value)), f"{field}: expected nonnegative integer")
    return int(value)


def checked_hash(value: str, field: str) -> str:
    require(bool(HASH.fullmatch(value)), f"{field}: expected a 64-digit SHA-256 declaration")
    return value.lower()


def validate_records(raw_rows: Iterable[dict[str, str]], *,
                     expected_keys: Iterable[int] = KEY_IDS) -> list[Record]:
    """Validate scalar declarations. Custom key scopes are only for unit fixtures."""
    key_ids = tuple(expected_keys)
    require(bool(key_ids) and len(set(key_ids)) == len(key_ids), "invalid expected key scope")
    records: list[Record] = []
    seen: set[tuple[str, str]] = set()
    for line, raw in enumerate(raw_rows, start=2):
        prefix = f"row {line}"
        require(set(raw) == set(FIELDNAMES), f"{prefix}: columns differ from the schema")
        require(all(isinstance(v, str) for v in raw.values()), f"{prefix}: missing or extra cells")
        r = {name: raw[name].strip() for name in FIELDNAMES}
        key = integer(r["key_id"], f"{prefix} key_id")
        require(key in key_ids, f"{prefix}: key outside the expected scope")
        require(number(r["p01"], "p01") == Decimal("0.001"), f"{prefix}: wrong p01")
        p10 = number(r["p10"], "p10")
        require(p10 in RATES, f"{prefix}: wrong p10")
        setting = RATES.index(p10)
        require(r["case_id"] == f"antrag512-k{key:03d}-s{setting}", f"{prefix}: case_id mismatch")
        require(r["method"] in METHODS, f"{prefix}: unknown method")
        require(r["status"] in STATUSES, f"{prefix}: unknown status")
        require(bool(r["stopping_reason"]), f"{prefix}: stopping_reason is required")
        identity = (r["case_id"], r["method"])
        require(identity not in seen, f"{prefix}: duplicate case and method")
        seen.add(identity)
        common = dict(case_id=r["case_id"], key_id=key, rate_index=setting,
                      method=r["method"], status=r["status"],
                      stopping_reason=r["stopping_reason"])
        if r["status"] == "not_run":
            require(all(not r[name] for name in MEASUREMENT_FIELDS),
                    f"{prefix}: not_run rows must not contain measurement declarations")
            records.append(Record(**common))
            continue

        wall_decimal = number(r["wall_seconds"], f"{prefix} wall_seconds")
        cap_decimal = number(r["time_limit_seconds"], f"{prefix} time_limit_seconds")
        require(wall_decimal >= 0 and cap_decimal > 0, f"{prefix}: invalid time or budget")
        wall, cap = float(wall_decimal), float(cap_decimal)
        require(math.isfinite(wall) and math.isfinite(cap) and cap > 0,
                f"{prefix}: time out of range")
        require(wall_decimal == 0 or wall > 0, f"{prefix}: wall time underflows supported precision")
        exact = None
        if r["status"] == "completed":
            require(r["exact_fg"] in {"true", "false"}, f"{prefix}: completed needs true/false exact_fg")
            exact = r["exact_fg"] == "true"
            require(wall_decimal <= cap_decimal, f"{prefix}: completed after declared budget")
        else:
            require(not r["exact_fg"], f"{prefix}: no exact_fg claim without a completed output")
            if r["status"] == "timeout":
                require(wall_decimal >= cap_decimal, f"{prefix}: timeout before declared time limit")
        require(r["timing_scope"] == "end_to_end", f"{prefix}: timing_scope must be end_to_end")
        for field in ("model_id", "environment_id", "implementation_id"):
            require(bool(r[field]), f"{prefix}: missing {field}")
        int_hash = checked_hash(r["integer_observation_sha256"], f"{prefix} integer_observation_sha256")
        pub_hash = checked_hash(r["public_key_sha256"], f"{prefix} public_key_sha256")
        if r["method"] == "joint_primary_fft":
            extra_hash = checked_hash(r["extra_observation_sha256"], f"{prefix} extra_observation_sha256")
        else:
            require(not r["extra_observation_sha256"], f"{prefix}: integer method cannot declare extra observations")
            extra_hash = ""
        require(bool(r["trusted_total"]) == bool(r["trusted_wrong"]),
                f"{prefix}: trusted counts must both be provided or both be blank")
        trusted_total = trusted_wrong = None
        if r["trusted_total"]:
            trusted_total = integer(r["trusted_total"], "trusted_total")
            trusted_wrong = integer(r["trusted_wrong"], "trusted_wrong")
            require(0 <= trusted_wrong <= trusted_total <= 1024, f"{prefix}: invalid trusted counts")
        records.append(Record(
            **common, exact_fg=exact, wall_seconds=wall, time_limit_seconds=cap,
            integer_observation_sha256=int_hash, public_key_sha256=pub_hash,
            extra_observation_sha256=extra_hash, model_id=r["model_id"],
            environment_id=r["environment_id"], implementation_id=r["implementation_id"],
            timing_scope=r["timing_scope"], trusted_total=trusted_total, trusted_wrong=trusted_wrong,
        ))

    measured = [r for r in records if r.measured]
    for field in ("model_id", "environment_id", "time_limit_seconds"):
        require(len({getattr(r, field) for r in measured}) <= 1,
                f"inconsistent {field}: a comparison must use one declared context")
    for method in METHODS:
        require(len({r.implementation_id for r in measured if r.method == method}) <= 1,
                f"implementation_id changes within method {method}")
    by_case: dict[str, list[Record]] = {}
    by_key: dict[int, set[str]] = {}
    for r in measured:
        by_case.setdefault(r.case_id, []).append(r)
        by_key.setdefault(r.key_id, set()).add(r.public_key_sha256)
    require(all(len(values) == 1 for values in by_key.values()),
            "public_key_sha256 differs for the same key")
    for case_id, pair in by_case.items():
        require(len({r.integer_observation_sha256 for r in pair}) == 1,
                f"{case_id}: paired integer observation hashes differ")
    return records


def read_records(path: Path) -> tuple[list[Record], str]:
    data = path.read_bytes()
    reader = csv.DictReader(io.StringIO(data.decode("utf-8-sig"), newline=""))
    require(reader.fieldnames == list(FIELDNAMES), "CSV header must exactly match the documented schema")
    return validate_records(reader), hashlib.sha256(data).hexdigest()


def quantile(values: list[float], p: float) -> float | None:
    if not values:
        return None
    ordered = sorted(values)
    index = p * (len(ordered) - 1)
    low = math.floor(index)
    high = math.ceil(index)
    fraction = index - low
    return (1 - fraction) * ordered[low] + fraction * ordered[high]


def times(values: list[float]) -> dict:
    return {"n": len(values), "mean": statistics.mean(values) if values else None,
            "median": quantile(values, .5), "p95": quantile(values, .95)}


def exact_mcnemar(n10: int, n01: int) -> float:
    discordant = n10 + n01
    return min(1.0, 2 * sum(math.comb(discordant, i)
                            for i in range(min(n10, n01) + 1)) / (2 ** discordant))


def summarize(records: list[Record], *, expected_keys: Iterable[int] = KEY_IDS) -> dict:
    """Keep missing data distinct from observed failures; all rates stay paired."""
    keys = tuple(expected_keys)
    require(bool(keys) and len(set(keys)) == len(keys), "invalid expected key scope")
    require(all(r.key_id in keys for r in records), "record outside summary scope")
    expected_per_group = len(keys)
    groups = []
    for setting, p10 in enumerate(RATES):
        for method in METHODS:
            provided = [r for r in records if r.rate_index == setting and r.method == method]
            measured = [r for r in provided if r.measured]
            correct = [r for r in measured if r.success]
            complete = len(measured) == expected_per_group
            trusted = [r for r in measured if r.trusted_total is not None]
            nonempty = [r for r in trusted if r.trusted_total > 0]
            all_correct = sum(r.trusted_wrong == 0 for r in nonempty)
            groups.append({
                "p01": .001, "p10": float(p10), "method": method,
                "expected_cases": expected_per_group, "provided_cases": len(provided),
                "measured_cases": len(measured), "missing_rows": expected_per_group - len(provided),
                "not_run": sum(r.status == "not_run" for r in provided),
                "completed": sum(r.status == "completed" for r in measured),
                "wrong_completed": sum(r.status == "completed" and not r.success for r in measured),
                "timeouts": sum(r.status == "timeout" for r in measured),
                "errors": sum(r.status == "error" for r in measured),
                "observed_successes": len(correct), "complete": complete,
                "success_rate": len(correct) / expected_per_group if complete else None,
                "all_measured_wall_seconds": times([r.wall_seconds for r in measured]),
                "successful_wall_seconds_conditional": times([r.wall_seconds for r in correct]),
                "trusted_diagnostics": {
                    "rows_with_counts": len(trusted), "nonempty_sets": len(nonempty),
                    "empty_sets": len(trusted) - len(nonempty),
                    "all_correct_nonempty_sets": all_correct,
                    "all_correct_nonempty_rate": all_correct / len(nonempty) if nonempty else None,
                    "mean_trusted_total": statistics.mean(r.trusted_total for r in trusted) if trusted else None,
                    "mean_unfixed": statistics.mean(1024 - r.trusted_total for r in trusted) if trusted else None,
                    "observed_wrong_total": sum(r.trusted_wrong for r in trusted) if trusted else None,
                },
            })

    pairs = []
    curve = []
    measured_lookup = {(r.rate_index, r.key_id, r.method): r for r in records if r.measured}
    for setting, p10 in enumerate(RATES):
        matched = [(measured_lookup[setting, key, METHODS[0]],
                    measured_lookup[setting, key, METHODS[1]]) for key in keys
                   if all((setting, key, m) in measured_lookup for m in METHODS)]
        complete = len(matched) == expected_per_group
        pair = {"p01": .001, "p10": float(p10), "expected_pairs": expected_per_group,
                "measured_pairs": len(matched), "comparison_complete": complete,
                "n11": None, "n10": None, "n01": None, "n00": None,
                "mcnemar_p_two_sided": None}
        if complete:
            pair.update(n11=sum(a.success and b.success for a, b in matched),
                        n10=sum(a.success and not b.success for a, b in matched),
                        n01=sum(not a.success and b.success for a, b in matched),
                        n00=sum(not a.success and not b.success for a, b in matched))
            pair["mcnemar_p_two_sided"] = exact_mcnemar(pair["n10"], pair["n01"])
            cap = matched[0][0].time_limit_seconds
            thresholds = sorted({0.0, cap} | {r.wall_seconds for rs in matched for r in rs if r.success})
            for t in thresholds:
                for index, method in enumerate(METHODS):
                    count = sum(rs[index].success and rs[index].wall_seconds <= t for rs in matched)
                    curve.append({"p01": .001, "p10": float(p10), "time_seconds": t,
                                  "method": method, "successful_cases": count,
                                  "expected_cases": expected_per_group,
                                  "success_fraction": count / expected_per_group})
        pairs.append(pair)

    measured = [r for r in records if r.measured]
    complete = all(g["complete"] for g in groups)
    context = None
    if measured:
        first = measured[0]
        context = {"model_id": first.model_id, "environment_id": first.environment_id,
                   "time_limit_seconds": first.time_limit_seconds, "timing_scope": "end_to_end",
                   "implementations": {m: next((r.implementation_id for r in measured if r.method == m), None)
                                       for m in METHODS}}
    return {
        "schema_version": 1, "analysis_type": "scalar_metrics_only",
        "status": "complete" if complete else "incomplete", "comparison_complete": complete,
        "new_recovery_experiments_run_by_this_tool": False,
        "expected_records": len(keys) * len(RATES) * len(METHODS),
        "provided_records": len(records), "measured_records": len(measured),
        "not_run_records": len(records) - len(measured),
        "missing_rows": len(keys) * len(RATES) * len(METHODS) - len(records),
        "measurement_context": context, "groups": groups, "paired": pairs,
        "success_by_time": curve,
        "interpretation": {
            "n10": "integer_reference succeeds; joint_primary_fft does not",
            "n01": "joint_primary_fft succeeds; integer_reference does not",
            "missing_results": "Missing and not_run entries are not observed failures; their rates remain null.",
            "timing": "All measured wall times include errors and timeouts. Successful-only times are conditional diagnostics.",
            "curve": "Only fully measured pairs at a rate are plotted, with all expected cases in the denominator.",
            "verification": "Complete means coverage and scalar declaration consistency only. Hashes, information permissions and outcomes are submitted declarations; underlying data and recovery methods are not independently checked.",
            "independence": "The three rates reuse keys; they are not independent sets of keys.",
        },
    }


def write_csv(path: Path, fields: tuple[str, ...], rows: list[dict]) -> None:
    with path.open("w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=fields, lineterminator="\n")
        writer.writeheader()
        for row in rows:
            writer.writerow({k: str(v).lower() if isinstance(v, bool) else v for k, v in row.items()})


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", required=True, type=Path, help="19-column scalar metric CSV")
    parser.add_argument("--output-dir", required=True, type=Path)
    parser.add_argument("--require-complete", action="store_true",
                        help="return 2 if validated records do not cover the full comparison")
    args = parser.parse_args(argv)
    try:
        records, fingerprint = read_records(args.input)
        result = summarize(records)
        result["input_file"] = args.input.name
        result["input_sha256"] = fingerprint
        args.output_dir.mkdir(parents=True, exist_ok=True)
        (args.output_dir / "summary.json").write_text(
            json.dumps(result, indent=2, ensure_ascii=False, allow_nan=False) + "\n", encoding="utf-8")
        write_csv(args.output_dir / "paired_summary.csv",
                  ("p01", "p10", "expected_pairs", "measured_pairs", "comparison_complete",
                   "n11", "n10", "n01", "n00", "mcnemar_p_two_sided"), result["paired"])
        write_csv(args.output_dir / "success_by_time.csv",
                  ("p01", "p10", "time_seconds", "method", "successful_cases", "expected_cases", "success_fraction"),
                  result["success_by_time"])
    except (OSError, UnicodeError, csv.Error, ValueError, OverflowError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1
    print(f"{result['status']}: {result['measured_records']}/{result['expected_records']} measured records")
    return 2 if args.require_complete and not result["comparison_complete"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
