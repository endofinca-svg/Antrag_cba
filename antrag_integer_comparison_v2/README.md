# Antrag-512 整数参考与联合方法：评估协议 v2

**当前状态：`analysis_only` / `comparison_incomplete`。新增密钥恢复运行 0 次，新增整数参考测量 0 条。**

本目录提供归档标量记录复核、后续配对结果的格式与校验工具。它没有实现或调用恢复器，也没有完成新的整数参考与联合方法比较。仅有表头的结果模板表示缺少测量；缺失结果的成功率必须为 `null`，不能写成 0%。

来源固定为仓库提交 [`7a1d53c`](https://github.com/endofinca-svg/Antrag_cba/tree/7a1d53ce492ff9d716971acfd457ae089e876a62)。原 `antrag_integer_baseline_review/` 的历史记录保留。

## 本目录能够核验什么

| 内容 | 当前范围 |
|---|---|
| 历史 20 把配对记录 | 重算原样整数、局部 MAP、联合估计的标量统计 |
| 原主实验 100 把记录 | 重算原样受损程度与已保存成功标志；没有同批强整数参考结果 |
| 历史时间 | 保留为组件内部计时，不当作新的完整流程成本 |
| 新比较 | 只有协议草稿、空模板和统计校验工具，尚无测量 |

归档复核只读取相邻目录的五份 CSV：`paired_counts.csv`、`main_counts.csv`、`comparison.csv`、`main_summary.csv` 和 `times.csv`。本次已核对五个来源 Git blob，确认 120 条历史多项式记录与 300 条主案例覆盖，并重算三个原汇总一致。`source_manifest.json` 固定这些来源。

这项核验只到标量记录为止，**并未从包含私钥或输出系数的大型原始 JSON 独立重验恢复正确性**。

## 比较范围

固定使用 key 20–119 的 100 把密钥和三档非对称噪声：`p01=0.001`，`p10=0.01 / 0.05 / 0.10`。这批数据已经被研究过，是固定评估集，不能重新称为从未查看过的新留出集。旧 key 0–19 的结果单列为历史证据。

- `integer_reference`：受损整数 `f,g`、完整公钥及相同的先验和通道信息。具体参考实现尚未选定。
- `joint_primary_fft`：增加配套主 FFT 观测，对应已有 `public` 分支的信息范围；主比较不额外加入 GSO 或受损 `F,G`。

两组以原始 `f,g` 的 1,024 个系数全部正确为主终点。公钥检查、功能有效性及四整数原样一致是不同指标。完整协议和 CSV 字段见 [protocol.md](protocol.md)，配置草稿见 [protocol.json](protocol.json)。

## 只运行离线统计

在本目录执行归档标量复核：

```bash
python3 review_archives.py
```

输出 `report.md`、`case_manifest.csv`，以及 `results/archived_evidence.json`、`results/historical_paired_summary.csv`、`results/historical_main_summary.csv` 和 `results/historical_timing_summary.csv`。最后一份仍然是历史内部计时。案例清单是评估索引；观测指纹留空并标注 `not_recorded_in_scalar_archive`，不代表已经取得了新的指纹或测量。

检查空模板：

```bash
python3 compare_metrics.py --input results_template.csv --output-dir results/new_comparison --require-complete
```

**此命令应返回退出码 2**：模板合法，但缺少全部新比较测量。输出为 `summary.json`、`paired_summary.csv` 和 `success_by_time.csv`；其中 `summary.json` 的 `status` 为 `incomplete`，`comparison_complete` 为 `false`，不能产生有效的新成功率或加速比。退出码 1 表示输入无效；不加 `--require-complete` 时，合法但不完整的数据可按退出码 0 完成检查，仍须查看完整性状态。

验证统计工具：

```bash
python3 -m unittest discover -s tests -v
```

测试中的虚构标量记录只验证统计和校验行为，不是密钥恢复实验结果。

## 接收后续标量结果时

使用 [results_template.csv](results_template.csv) 的固定表头。每条记录对应一个案例和一个方法。工具只检查记录的格式、覆盖、配对一致性和统计口径；输入指纹、实现标识以及 `exact_fg` 都是提交结果方提供的声明，**这些检查不能独立证明恢复正确性或信息访问隔离**。

完整计时必须标为 `end_to_end`。历史 `seconds_static`、`seconds_iterative` 或两个组件时间之和不能作为新完整计时提交。未运行与失败分开统计，超时和错误保留在已测案例的分母中。

## 尚缺的证据

1. 适用且说明清楚的整数参考实现及其版本。
2. 预先固定的完整时间预算与环境说明。
3. 同案例的真实整数、公钥和配套 FFT 观测指纹。
4. 两组在统一条件下的 600 条实际测量记录。

因此，协议仍是 `draft`，不能标为已冻结或实验完成。当前结果只支持归档统计复核；联合方案的相对优势、同信息条件下的算法优势，以及渐近复杂度优势均未由本目录建立。
