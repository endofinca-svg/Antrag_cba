# Antrag-512：步骤 0–4 验收记录

本轮将 `audit/antrag` 从孤立的 gitlink 改为主仓库直接跟踪的完整源码快照，并为该快照建立原始构建、正常签名验签和静态源码审计记录。

## 当前状态

| 步骤 | 状态 | 证据 |
|---|---|---|
| 0：独立源码与固定版本 | 通过 | [`SOURCE.json`](SOURCE.json)：全部 34 个文件与固定上游逐字节一致 |
| 1：未插桩原始程序基线 | 通过 | [`baseline/baseline.json`](baseline/baseline.json)、[`build.log`](baseline/build.log)、[`run.log`](baseline/run.log) |
| 2：源码结构与生命周期 | 静态审计完成 | [`source_review.md`](source_review.md) |
| 3：编译环境下的类型与存储表示 | 通过 | [`representation_report.md`](representation_report.md)、[`representation/checks.json`](representation/checks.json) |
| 4：正常签名生命周期与状态一致性 | 观察构建检查通过；原始优化构建限定范围静态审阅完成 | [`lifecycle_report.md`](lifecycle_report.md)、[`lifecycle/checks.json`](lifecycle/checks.json)、[`lifecycle_original_review.md`](lifecycle_original_review.md) |

## 阶段 4 的最新结果

预检完成 1 次完整生成、1 次签名验签。正式检查完成 10 次完整生成、每把 3 次签名，30 次验签通过；100 个生命周期事件的 900 个内部一致性布尔结果全部通过，相对生成完成状态的 450 项五组比较及相对签名前的 300 项五组比较均未检出改变。10 次生成在本进程内未检出重复；原版 PRNG 使用时钟初始化，本阶段没有证明样本严格统计独立。

观察驱动链接同次原始构建的 17 个目标文件，排除 `main.o`；18 个原始目标文件全部保持不变。原版重建二进制与阶段 1 基线身份相同，本轮没有重新运行原版 10,000 次正确性循环。另行完成原始源码和机器码的静态读写路径审阅，并通过 13 项公开日志验收负对照。

原始进程逐时刻动态状态、物理 DRAM 驻留及断电读回仍未测量。详细方法、范围与缺口见 [`lifecycle_report.md`](lifecycle_report.md)。新增复现入口：

```bash
python audit/antrag_review/run_lifecycle.py
```

它使用独立的默认输出目录 `lifecycle_results/`，拒绝覆盖旧结果。仅复核已保存结果可运行 `python audit/antrag_review/check_lifecycle_evidence.py`，该命令不会生成密钥或签名。

## 阶段 0–3 的既有记录

阶段 3 的实际结果为：私钥类型大小 59,392 字节，整数成员共 2,048 字节，浮点成员共 57,344 字节，总填充为 0；87 项类型与公开固定标量编码检查通过。当前环境中的原生 NumPy 编码与所查小端序列化约定相符，详细范围见阶段 3 报告。复跑入口为 `python audit/antrag_review/run_representation.py`，默认结果存入独立的 `representation_results/`。

源码来自 [`mti/antrag`](https://github.com/mti/antrag/tree/aeab8d4d914647ba1ccf81fb41e98ecd0bd2f6b8)，固定提交为 `aeab8d4d914647ba1ccf81fb41e98ecd0bd2f6b8`。本轮复用了项目中 `antrag_512/key_generation/source` 已保存的同一份完整源码，并重新与上游的全部 34 个 Git blob 比对；没有改动这些源文件。来源目录、提交、Git tree、逐文件 Git blob SHA 与 SHA-256 均保存在版本清单中。

## 阶段 1 既有基线运行

运行日期为 2026-12-14；日志时间使用 UTC。本次环境为 Linux x86_64、GCC 14.2.0、GNU Make 4.4.1、glibc 2.41；CPU 与构建环境变量见 [`environment.json`](baseline/environment.json)。

执行入口：

```bash
python audit/antrag_review/run_baseline.py --output audit/antrag_review/baseline
```

脚本首先检查源文件，然后复制到临时目录，在副本中执行原始 `make` 和完整 `./main`。实际编译日志中的选项为上游默认的 `-Wall -Wextra -march=native -O3`，没有由审计脚本替换编译或链接选项。

| 检查项 | 本次结果 |
|---|---|
| 原始源文件与清单一致 | 34/34 |
| 原始构建退出码 | 0 |
| 原始程序退出码 | 0 |
| 正确性输出 | `10000/10000 correct signatures. (ok).` |
| `ERROR!` 标记 | 未出现 |
| 超时 | 无 |
| 构建副本中的源文件在运行后保持一致 | 是 |
| `audit/antrag` 中原始文件在运行后保持一致 | 是 |

**这 10000 次正确性签名使用同一把新生成的密钥。** 原始 `main` 随后执行密钥生成统计与性能测试；这些循环不构成对每把生成密钥逐一验签的独立实验。原版程序即使正确性计数不足，也可能返回零，所以本脚本同时核对成功计数、`ok` 标记、错误标记与退出状态。

本次可执行文件 SHA-256 为 `71268d14e0c5e42ddeb6f40a4177a9954554cdba2c71bf2a4ca3d8a5d1410242`。临时构建目录在运行后释放；保留可复现源码、实际命令、环境、日志及产物标识。原版使用随机种子且启用 `-march=native`，后续运行的随机统计、时间和不同环境下的二进制哈希不要求与本次相同。

## 如何复跑

在项目根目录运行：

```bash
python audit/antrag_review/run_baseline.py
```

需要 Python 3、GCC 和 GNU Make，当前已验证环境为 Linux x86_64。默认输出到 `audit/antrag_review/results/`，该目录已被忽略，避免覆盖本次提交的 `baseline/` 证据。如果默认输出目录已经存在，脚本会拒绝覆盖；用 `--output` 指定新的目录保存另一次运行。脚本不会在源目录中生成目标文件或可执行文件。

输出文件如下：

| 文件 | 内容 |
|---|---|
| `baseline.json` | 综合状态、实际命令、退出码、计数、耗时、可执行文件与日志哈希 |
| `environment.json` | 编译器、make、平台、CPU 与构建相关环境变量 |
| `build.log` | 原始构建的合并标准输出与标准错误 |
| `run.log` | 原始程序的合并标准输出与标准错误 |
| `source_before.json` | 原始快照运行前的逐文件检查 |
| `source_after.json` | 原始快照运行后的逐文件检查 |
| `build_source_after.json` | 临时构建副本运行后的逐文件检查 |

正式证据目录中的各文件哈希由 `baseline.json` 关联。脚本不会自动覆盖历史运行；失败和超时会记录失败状态。

## 步骤 2 已确认的关键事实

- 同一个 `secret_key` 声明四组整数数组和十四组浮点多项式字段。
- `keygen_full` 完成完整生成与展开；`keygen_fg` 只更新部分字段。
- `sign` / `sampler` 直接读取四组基底 FFT、四组 `beta` 和两组 `sigma`；不直接读取四组整数字段或四组 GSO 字段。
- 所查完整生成后的正常签名路径没有显式清除整数字段。
- 原始 `main` 中单独执行 `keygen_fg` 的测速阶段会造成部分更新状态，不能把该阶段的所有字段都当作同一把当前完整密钥。

逐项源码位置、调用关系和对象生命周期见 [`source_review.md`](source_review.md)。这些结果足以完成本轮的源码准备、原始功能基线和静态审计；本轮未测量优化后二进制中各字段的实际驻留状态、物理内存映射或断电读回能力。
