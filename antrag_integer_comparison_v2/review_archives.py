"""Recount scalar archives only. Never imports or calls a recovery implementation."""
from __future__ import annotations

import csv
import hashlib
import io
import json
import math
from pathlib import Path
import statistics as st

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
P10 = (0.01, 0.05, 0.10)
N = 512


def require(condition, message):
    if not condition:
        raise ValueError(message)


def load_sources():
    manifest = json.loads((HERE / "source_manifest.json").read_text(encoding="utf-8"))
    sources, provenance = {}, []
    for item in manifest["sources"]:
        path = ROOT / item["path"]
        raw = path.read_bytes()
        digest = hashlib.sha1(b"blob " + str(len(raw)).encode() + b"\0" + raw).hexdigest()
        require(digest == item["git_blob_sha1"], f"source changed: {item['path']}")
        sources[path.name] = list(csv.DictReader(io.StringIO(raw.decode("utf-8-sig"))))
        provenance.append({**item, "bytes": len(raw), "sha256": hashlib.sha256(raw).hexdigest(),
                           "git_blob_verified": True})
    return manifest, sources, provenance


def integer(text, field):
    value = int(text)
    require(str(value) == text, f"noncanonical integer in {field}")
    return value


def finite(text, field):
    value = float(text)
    require(math.isfinite(value), f"nonfinite value in {field}")
    return value


def validate_counts(sources):
    paired, main = {}, {}
    for r in sources["paired_counts.csv"]:
        setting = integer(r["setting"], "setting")
        key = integer(r["key_index"], "key_index")
        ident = (setting, key, r["polynomial"])
        require(ident not in paired, f"duplicate paired row {ident}")
        require(setting in range(3) and key in range(20) and r["polynomial"] in ("f", "g"),
                f"out-of-scope paired row {ident}")
        require(float(r["p01"]) == .001 and float(r["p10"]) == P10[setting], "paired noise rate")
        errors = [integer(r[c], c) for c in ("raw_errors", "map_errors", "joint_errors")]
        iterations = integer(r["iterations"], "iterations")
        seconds = finite(r["internal_seconds"], "internal_seconds")
        require(all(0 <= x <= N for x in errors) and iterations >= 0 and seconds > 0,
                f"invalid paired measurements {ident}")
        paired[ident] = (*errors, iterations, seconds)
    require(set(paired) == {(s, k, p) for s in range(3) for k in range(20) for p in ("f", "g")},
            "incomplete paired coverage")
    for r in sources["main_counts.csv"]:
        setting = integer(r["setting"], "setting")
        key = integer(r["key_index"], "key_index")
        ident = (setting, key)
        require(ident not in main, f"duplicate main row {ident}")
        require(setting in range(3) and key in range(20, 120), f"out-of-scope main row {ident}")
        require(float(r["p01"]) == .001 and float(r["p10"]) == P10[setting], "main noise rate")
        flips, changed, joint, four, iterations = [integer(r[c], c) for c in (
            "fg_bit_flips", "fg_changed_coefficients", "joint_fg_exact", "public_four_exact", "iterations_sum")]
        seconds = finite(r["internal_seconds_sum"], "internal_seconds_sum")
        require(0 <= changed <= 2*N and changed <= flips <= 8*changed, f"invalid damage counts {ident}")
        require(joint in (0, 1) and four in (0, 1) and iterations >= 0 and seconds > 0,
                f"invalid main measurements {ident}")
        main[ident] = (flips, changed, joint, four, iterations, seconds)
    require(set(main) == {(s, k) for s in range(3) for k in range(20, 120)}, "incomplete main coverage")
    return paired, main


def mcnemar(wins, losses):
    n = wins + losses
    return min(1.0, 2 * sum(math.comb(n, i) for i in range(min(wins, losses) + 1)) / 2**n)


def timing(cohort, p10, iterations, seconds):
    return dict(cohort=cohort, p01=.001, p10=p10, pairs=len(seconds),
                mean_iterations_per_poly=st.mean(iterations)/2,
                mean_internal_s_per_poly=st.mean(seconds)/2, mean_sum_s=st.mean(seconds),
                median_sum_s=st.median(seconds), p95_sum_s=st.quantiles(seconds, n=100, method="inclusive")[94])


def summarize(paired, main):
    comparisons, larger, timers = [], [], []
    for s, p10 in enumerate(P10):
        pairs = [tuple(map(sum, zip(paired[s, k, "f"], paired[s, k, "g"]))) for k in range(20)]
        raw, point, joint, iterations, seconds = map(list, zip(*pairs))
        row = dict(p01=.001, p10=p10, pairs=20)
        for name, errors in (("raw", raw), ("map", point), ("joint", joint)):
            row.update({f"{name}_errors_total": sum(errors),
                        f"{name}_coef_accuracy": 1-sum(errors)/(2*N*20),
                        f"{name}_exact_pairs": errors.count(0)})
        wins = sum(a > 0 and b == 0 for a, b in zip(point, joint))
        losses = sum(a == 0 and b > 0 for a, b in zip(point, joint))
        row.update(map_errors_min=min(point), map_errors_median=st.median(point),
                   map_errors_mean=st.mean(point), map_errors_max=max(point),
                   joint_only_success=wins, map_only_success=losses,
                   mcnemar_p_two_sided=mcnemar(wins, losses))
        comparisons.append(row)
        timers.append(timing("paired20", p10, iterations, seconds))
        flips, changed, fg, four, iterations, seconds = map(list, zip(*(main[s, k] for k in range(20, 120))))
        larger.append(dict(p01=.001, p10=p10, pairs=100, mean_fg_flipped_bits=st.mean(flips),
                           observed_fg_bit_error_fraction=st.mean(flips)/(16*N),
                           mean_fg_changed_coefficients=st.mean(changed), raw_exact_pairs=changed.count(0),
                           joint_exact_pairs=sum(fg), public_exact_four=sum(four)))
        timers.append(timing("main100", p10, iterations, seconds))
    return comparisons, larger, timers


def check_summary(actual, archived, identity):
    key = lambda r: tuple(r[c] if c == "cohort" else float(r[c]) for c in identity)
    a = {key(r): r for r in actual}
    b = {key(r): r for r in archived}
    require(len(a) == len(actual) and len(b) == len(archived) and set(a) == set(b), "summary identity mismatch")
    for ident, row in a.items():
        require(set(row) == set(b[ident]), f"summary fields mismatch {ident}")
        for field, value in row.items():
            old = b[ident][field]
            if isinstance(value, str):
                require(value == old, f"summary mismatch {ident} {field}")
            else:
                require(math.isclose(value, float(old), rel_tol=1e-10, abs_tol=1e-9),
                        f"summary mismatch {ident} {field}")


def write_csv(path, rows, fields=None):
    if fields is None:
        fields = list(rows[0])
    with path.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=fields, lineterminator="\n")
        writer.writeheader()
        for row in rows:
            writer.writerow({k: format(v, ".12g") if isinstance(v, float) else v for k, v in row.items()})


def main():
    manifest, sources, provenance = load_sources()
    paired, main_rows = validate_counts(sources)
    comparisons, larger, timers = summarize(paired, main_rows)
    check_summary(comparisons, sources["comparison.csv"], ("p01", "p10"))
    check_summary(larger, sources["main_summary.csv"], ("p01", "p10"))
    check_summary(timers, sources["times.csv"], ("cohort", "p01", "p10"))
    output = HERE / "results"
    output.mkdir(exist_ok=True)
    write_csv(output / "historical_paired_summary.csv", comparisons)
    write_csv(output / "historical_main_summary.csv", larger)
    write_csv(output / "historical_timing_summary.csv", timers)
    cases = [dict(case_id=f"antrag512-k{k:03d}-s{s}", key_id=k, setting=s, p01=.001, p10=p10,
                  source_commit=manifest["source_commit"], source_scalar_file="antrag_integer_baseline_review/main_counts.csv",
                  integer_observation_sha256="", public_key_sha256="", extra_observation_sha256="",
                  observation_identity_status="not_recorded_in_scalar_archive")
             for s, p10 in enumerate(P10) for k in range(20, 120)]
    write_csv(HERE / "case_manifest.csv", cases)
    evidence = dict(schema_version=1, status="historical_scalars_recounted",
                    comparison_status="incomplete_no_new_measurements", new_recovery_executions=0,
                    scope="Recomputed from five scalar CSVs; not an independent validation of private-key outputs or input isolation.",
                    source_commit=manifest["source_commit"], review_date=manifest["review_date"],
                    source_files=provenance, source_summaries_match=True,
                    historical_paired=dict(polynomial_rows=len(paired), cases=60, distinct_keys=20, rates=3),
                    historical_main=dict(case_rows=len(main_rows), distinct_keys=100, rates=3),
                    new_primary_comparison=dict(scope="initial_delivery_snapshot; external comparison metrics are not loaded by this archive reviewer",
                        expected_cases=300, expected_method_records=600,
                        measured_integer_reference_records=0, measured_joint_end_to_end_records=0,
                        success_rate_integer_reference=None, success_rate_joint_end_to_end=None,
                        speedup=None),
                    input_identity="No per-case observation hashes in the scalar archives; blank manifest hashes are not proof of pairing.",
                    historical_timing_scope="Sum of two internal polynomial timers; not end-to-end latency; no cross-cohort speed ratio.",
                    comparisons=comparisons, main_summary=larger, internal_timing_summary=timers)
    (output / "archived_evidence.json").write_text(json.dumps(evidence, indent=2, ensure_ascii=False)+"\n", encoding="utf-8")
    report = ["# Antrag-512 补充比较：归档证据与当前缺口", "",
              "**状态：评估层已补充；新的恢复比较尚未执行。**", "",
              f"归档来源固定于 `{manifest['source_commit']}`。本次仅处理五份标量 CSV，校验 Git blob 与覆盖范围，并重新计算三份原汇总；不读取私钥数组，不调用恢复器。", "",
              "## 已完成的核查", "",
              "- 120 条历史多项式记录：20 把 × 三档 × f/g。", "- 300 条主实验标量记录：100 把 × 三档。",
              "- 两批分别统计；来源文件身份及三个原汇总全部匹配。",
              "- 该核查止于标量归档，并未从原始密钥或大体积恢复产物重新证明正确性。", "",
              "## 历史 20 把配对结果", "",
              "| p10（p01 固定 0.1%） | 原样系数正确率 | MAP 系数正确率 | MAP 平均错数/对 | MAP 整对正确 | 联合整对正确 |",
              "|---:|---:|---:|---:|---:|---:|"]
    for row in comparisons:
        report.append(f"| {row['p10']:.0%} | {row['raw_coef_accuracy']:.4%} | {row['map_coef_accuracy']:.4%} | {row['map_errors_mean']:.2f} | {row['map_exact_pairs']}/20 | {row['joint_exact_pairs']}/20 |")
    report += ["", "这是既有逐系数 MAP 与历史联合方法的比较，不能替代新的完整整数参考方法。三档复用同一批密钥。", "",
               "## 历史 100 把主实验", "",
               "| p10 | 原样整对正确 | 联合 f/g 正确 | public 分支四整数正确 | 单独整数 MAP | 强整数参考 |",
               "|---:|---:|---:|---:|---|---|"]
    for row in larger:
        report.append(f"| {row['p10']:.0%} | {row['raw_exact_pairs']}/100 | {row['joint_exact_pairs']}/100 | {row['public_exact_four']}/100 | 未记录 | 未测量 |")
    report += ["", "历史内部计时单列在 `results/historical_timing_summary.csv`。它们不是端到端时间，不能与后续新测完整时间相除计算加速比。", "",
               "## 新主比较当前没有结果", "",
               "| 项目 | 当前状态 |", "|---|---|",
               "| integer_reference 的新完整测量 | 0 条；未执行 |",
               "| joint_primary_fft 的统一端到端测量 | 0 条；未执行 |",
               "| 新主比较的成功率及加速比 | 未知；不填 0%，不填 100%，不推断加速 |",
               "| 固定环境、资源预算、参考实现版本 | 尚待明确；协议保持草案 |",
               "| 300 个案例的观测哈希 | 标量归档未提供，manifest 中留空 |", "",
               "以上新测数量描述本版本初始交付的状态。归档重计数器不加载外部新测量；之后导入的测量应以 `results/new_comparison/summary.json` 为准，不应被本归档快照覆盖或取代。", "",
               "`case_manifest.csv` 仅标识案例，不能用它宣称两份实际观测已经核对相同。结果校验器核对提交方声明的哈希和标量记录；它不独立验证输入隔离、真值比较或恢复器行为。", "",
               "## 论文可用结论", "",
               "现有记录支持指定仿真条件下的联合恢复可行性，以及它与单次局部 MAP 的差异。相对于合理整数参考方法的实际增量尚未建立。固定 n=512 的历史时长也不构成渐近复杂度优势的证据。", "",
               "后续标量结果若齐全，可由 `compare_metrics.py` 汇总；缺失测量必须保留为 incomplete。工具及其单元测试不产生任何密钥恢复实验。", ""]
    (HERE / "report.md").write_text("\n".join(report), encoding="utf-8")
    print("PASS: 5 source blobs; 120 historical polynomial rows; 300 historical main cases; 3 source summaries.")
    print("NEW COMPARISON: incomplete; 0 new recovery executions; no speedup claim.")


if __name__ == "__main__":
    main()
