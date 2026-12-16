"""Synthetic scalar fixtures only; no observations, keys or recovery are used."""
import contextlib
import csv
import importlib.util
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest


SPEC = importlib.util.spec_from_file_location("compare_metrics", Path(__file__).resolve().parents[1] / "compare_metrics.py")
metrics = importlib.util.module_from_spec(SPEC)
sys.modules[SPEC.name] = metrics
SPEC.loader.exec_module(metrics)


def row(key=20, setting=0, method="integer_reference", *, status="completed", exact=True, wall=2):
    r = dict.fromkeys(metrics.FIELDNAMES, "")
    r.update(case_id=f"antrag512-k{key:03d}-s{setting}", key_id=str(key), p01="0.001",
             p10=str(metrics.RATES[setting]), method=method, status=status,
             stopping_reason="synthetic_unit_fixture")
    if status == "not_run":
        return r
    r.update(exact_fg=str(exact).lower() if status == "completed" else "",
             wall_seconds=str(wall), time_limit_seconds="10",
             integer_observation_sha256="a" * 64, public_key_sha256="b" * 64,
             extra_observation_sha256="c" * 64 if method == "joint_primary_fft" else "",
             model_id="synthetic-model", environment_id="synthetic-environment",
             implementation_id=f"synthetic-{method}", timing_scope="end_to_end")
    return r


class ScalarComparisonTests(unittest.TestCase):
    def test_empty_template_is_incomplete_not_zero_success(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source = root / "empty.csv"
            with source.open("w", newline="", encoding="utf-8") as f:
                csv.writer(f).writerow(metrics.FIELDNAMES)
            with contextlib.redirect_stdout(io.StringIO()):
                code = metrics.main(["--input", str(source), "--output-dir", str(root / "out"), "--require-complete"])
            report = json.loads((root / "out/summary.json").read_text())
            self.assertEqual(code, 2)
            self.assertEqual(report["status"], "incomplete")
            self.assertEqual(report["missing_rows"], 600)
            self.assertTrue(all(g["success_rate"] is None for g in report["groups"]))
            self.assertTrue(all(p["n11"] is None for p in report["paired"]))
            self.assertEqual(report["success_by_time"], [])

    def test_duplicate_or_mismatched_inputs_rejected(self):
        with self.assertRaisesRegex(metrics.ValidationError, "duplicate"):
            metrics.validate_records([row(), row()])
        second = row(method="joint_primary_fft")
        second["integer_observation_sha256"] = "d" * 64
        with self.assertRaisesRegex(metrics.ValidationError, "hashes differ"):
            metrics.validate_records([row(), second])

    def test_component_timer_and_context_changes_rejected(self):
        component = row()
        component["timing_scope"] = "sum_of_internal_timers"
        with self.assertRaisesRegex(metrics.ValidationError, "end_to_end"):
            metrics.validate_records([component])
        other = row(method="joint_primary_fft")
        other["environment_id"] = "different-machine"
        with self.assertRaisesRegex(metrics.ValidationError, "environment_id"):
            metrics.validate_records([row(), other])

    def test_missing_and_not_run_do_not_become_failures(self):
        rows = metrics.validate_records([row(), row(method="joint_primary_fft", status="not_run")])
        report = metrics.summarize(rows)
        joint = report["groups"][1]
        self.assertEqual(joint["not_run"], 1)
        self.assertEqual(joint["measured_cases"], 0)
        self.assertEqual(joint["missing_rows"], 99)
        self.assertEqual(joint["timeouts"], 0)
        self.assertIsNone(joint["success_rate"])
        self.assertEqual(report["success_by_time"], [])

    def test_complete_pairs_keep_timeouts_and_wrong_outputs_in_denominator(self):
        keys = (20, 21, 22, 23)
        rows = []
        for setting in range(3):
            rows.extend([
                row(20, setting, exact=True, wall=1),
                row(20, setting, "joint_primary_fft", exact=True, wall=2),
                row(21, setting, exact=True, wall=2),
                row(21, setting, "joint_primary_fft", exact=False, wall=1),
                row(22, setting, status="timeout", wall=10.2),
                row(22, setting, "joint_primary_fft", exact=True, wall=3),
                row(23, setting, status="error", wall=1),
                row(23, setting, "joint_primary_fft", status="timeout", wall=10),
            ])
        report = metrics.summarize(metrics.validate_records(rows, expected_keys=keys), expected_keys=keys)
        self.assertTrue(report["comparison_complete"])
        pair = report["paired"][0]
        self.assertEqual([pair[k] for k in ("n11", "n10", "n01", "n00")], [1, 1, 1, 1])
        self.assertEqual(pair["mcnemar_p_two_sided"], 1)
        for group in report["groups"]:
            self.assertEqual(group["success_rate"], .5)
            self.assertEqual(group["all_measured_wall_seconds"]["n"], 4)
            self.assertEqual(group["successful_wall_seconds_conditional"]["n"], 2)
        final_points = [p for p in report["success_by_time"] if p["time_seconds"] == 10]
        self.assertEqual(len(final_points), 6)
        self.assertTrue(all(p["expected_cases"] == 4 and p["success_fraction"] == .5 for p in final_points))
        self.assertAlmostEqual(metrics.exact_mcnemar(20, 0), 2 / (2 ** 20))

    def test_invalid_numbers_statuses_and_trusted_counts_rejected(self):
        for field, value in (("wall_seconds", "NaN"), ("time_limit_seconds", "0"),
                             ("time_limit_seconds", "1e-1000"), ("wall_seconds", "1e-1000"),
                             ("wall_seconds", "11"), ("exact_fg", "unknown")):
            invalid = row()
            invalid[field] = value
            with self.subTest(field=field, value=value), self.assertRaises(metrics.ValidationError):
                metrics.validate_records([invalid])
        invalid = row()
        invalid.update(trusted_total="4", trusted_wrong="5")
        with self.assertRaisesRegex(metrics.ValidationError, "trusted"):
            metrics.validate_records([invalid])
        invalid = row(status="timeout", wall=5)
        with self.assertRaisesRegex(metrics.ValidationError, "timeout"):
            metrics.validate_records([invalid])


if __name__ == "__main__":
    unittest.main()
