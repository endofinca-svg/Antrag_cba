"""Recount archived Antrag-512 observations. No decoder or external dependencies."""
import argparse
import csv
import io
import itertools
import json
import math
import statistics as st
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
HISTORY = ROOT / "historical/antrag_real_key_validation/antrag_real_key_test/real_holdout_results.json"
MAIN = ROOT / "antrag_512/structure_main_results.json"
TABLE = ROOT / "tables/main_900_cases.csv"
P10 = (0.01, 0.05, 0.10)
N = 512
PAIR = 2 * N


def require(ok, message):
    if not ok:
        raise ValueError(message)


def read_rows(path):
    with path.open(encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def counts():
    paired, main = {}, {}
    for r in read_rows(HERE / "paired_counts.csv"):
        s, k, poly = int(r["setting"]), int(r["key_index"]), r["polynomial"]
        require((s, k, poly) not in paired, "duplicate paired row")
        require(float(r["p01"]) == .001 and float(r["p10"]) == P10[s], "paired rate")
        v = tuple(int(r[c]) for c in ("raw_errors", "map_errors", "joint_errors",
                                       "iterations")) + (float(r["internal_seconds"]),)
        require(all(0 <= x <= N for x in v[:3]) and v[3] >= 0 and
                math.isfinite(v[4]) and v[4] > 0, "invalid paired observation")
        paired[s, k, poly] = v
    for r in read_rows(HERE / "main_counts.csv"):
        s, k = int(r["setting"]), int(r["key_index"])
        require((s, k) not in main, "duplicate main row")
        require(float(r["p01"]) == .001 and float(r["p10"]) == P10[s], "main rate")
        v = tuple(int(r[c]) for c in ("fg_bit_flips", "fg_changed_coefficients",
                                       "joint_fg_exact", "public_four_exact",
                                       "iterations_sum")) + (float(r["internal_seconds_sum"]),)
        require(0 <= v[1] <= PAIR and v[1] <= v[0] <= 8*v[1] and
                all(x in (0, 1) for x in v[2:4]) and v[4] >= 0 and
                math.isfinite(v[5]) and v[5] > 0, "invalid main observation")
        main[s, k] = v
    require(set(paired) == set(itertools.product(range(3), range(20), "fg")), "paired IDs")
    require(set(main) == set(itertools.product(range(3), range(20, 120))), "main IDs")
    return paired, main


def check_archives(paired, main):
    # Compare only scalar metadata. No estimates or stored coefficients are used.
    seen = set()
    for r in json.loads(HISTORY.read_bytes())["samples"]:
        if r["kind"] != "asym" or r["p01"] != .001 or r["p10"] not in P10:
            continue
        key = (r["setting"], r["key_index"], r["polynomial"])
        require(key not in seen and r["p10"] == P10[key[0]], "history ID/rate")
        seen.add(key)
        e = r["errors"]
        expected = (e["raw_integer"], e["integer_map"], e["iterative"], r["iterations"])
        v = paired[key]
        require(v[:4] == expected and abs(v[4]-r["seconds_iterative"]) < 1e-9, key)
    require(seen == set(paired), "history coverage")

    seen.clear()
    for r in json.loads(MAIN.read_bytes())["samples"]:
        key = (r["setting"], r["key"])
        require(key not in seen and r["scenario"] == "native_iid" and
                r["p01"] == .001 and r["p10"] == P10[key[0]], "main ID/rate")
        seen.add(key)
        fields, methods, timers = r["noise"]["fields"], r["methods"], r["diagnostic"]["base"]
        require(len(timers) == 2, "missing component time")
        expected = (sum(fields[p]["flips"] for p in "fg"),
                    PAIR-sum(fields[p]["intact_words"] for p in "fg"),
                    methods["joint64"]["fg_exact"], methods["public"]["four_exact"],
                    sum(t["iterations"] for t in timers))
        v = main[key]
        require(v[:5] == expected and abs(v[5]-sum(t["seconds"] for t in timers)) < 1e-9, key)
    require(seen == set(main), "main coverage")

    seen.clear()
    for r in read_rows(TABLE):
        if r["scheme"] != "Antrag-512":
            continue
        key = (P10.index(float(r["p10"])), int(r["key_id"]))
        require(key not in seen and float(r["p01"]) == .001 and
                r["exact_four"] == str(bool(main[key][3])), "main table mismatch")
        seen.add(key)
    require(seen == set(main), "table coverage")


def paired_test(wins, losses):
    """Two-sided exact McNemar test on discordant pairs, separately at each rate."""
    n = wins + losses
    return min(1., 2 * sum(math.comb(n, i) for i in range(min(wins, losses)+1)) / 2**n)


def timing(iterations, seconds):
    # One observation is a sum of two internal timers, not a wall-clock latency.
    return [st.mean(iterations)/2, st.mean(seconds)/2, st.mean(seconds),
            st.median(seconds), st.quantiles(seconds, n=100, method="inclusive")[94]]


def summarize(paired, main):
    comparisons, timings, larger = [], [], []
    for s, p10 in enumerate(P10):
        pairs = [tuple(map(sum, zip(paired[s, k, "f"], paired[s, k, "g"]))) for k in range(20)]
        raw, point, joint, iters, secs = map(list, zip(*pairs))
        wins = sum(a > 0 and b == 0 for a, b in zip(point, joint))
        losses = sum(a == 0 and b > 0 for a, b in zip(point, joint))
        comparisons.append([.001, p10, len(pairs), *[v for errors in (raw, point, joint)
                            for v in (sum(errors), 1-st.mean(errors)/PAIR, errors.count(0))],
                            min(point), st.median(point), st.mean(point), max(point),
                            wins, losses, paired_test(wins, losses)])
        timings.append(["paired20", .001, p10, len(pairs), *timing(iters, secs)])
        flips, changed, fg, four, iters, secs = map(list, zip(*(main[s, k] for k in range(20, 120))))
        larger.append([.001, p10, len(fg), st.mean(flips), st.mean(flips)/(8*PAIR),
                       st.mean(changed), changed.count(0), sum(fg), sum(four)])
        timings.append(["main100", .001, p10, len(fg), *timing(iters, secs)])
    return {
        "comparison.csv": ("p01,p10,pairs,raw_errors_total,raw_coef_accuracy,raw_exact_pairs,"
                           "map_errors_total,map_coef_accuracy,map_exact_pairs,"
                           "joint_errors_total,joint_coef_accuracy,joint_exact_pairs,"
                           "map_errors_min,map_errors_median,map_errors_mean,map_errors_max,"
                           "joint_only_success,map_only_success,mcnemar_p_two_sided", comparisons),
        "times.csv": ("cohort,p01,p10,pairs,mean_iterations_per_poly,mean_internal_s_per_poly,"
                      "mean_sum_s,median_sum_s,p95_sum_s", timings),
        "main_summary.csv": ("p01,p10,pairs,mean_fg_flipped_bits,observed_fg_bit_error_fraction,"
                             "mean_fg_changed_coefficients,raw_exact_pairs,joint_exact_pairs,"
                             "public_exact_four", larger),
    }


def render(header, rows):
    result = io.StringIO()
    w = csv.writer(result, lineterminator="\n")
    w.writerow(header.split(","))
    for row in rows:
        require(len(row) == len(header.split(",")), "column count")
        w.writerow(format(x, ".12g") if isinstance(x, float) else x for x in row)
    return result.getvalue().encode("utf-8")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="verify saved summaries without writing")
    parser.add_argument("--verify-archives", action="store_true", help="also check source records in the repository")
    args = parser.parse_args()
    data = counts()
    if args.verify_archives:
        check_archives(*data)
    for name, table in summarize(*data).items():
        output = HERE / name
        content = render(*table)
        if args.check:
            require(output.read_bytes().replace(b"\r\n", b"\n") == content, f"stale {name}")
        else:
            output.write_bytes(content)
    print("OK: 120 paired polynomial rows, 300 main cases, 3 rates, 3 summaries")
