# Falcon-512：阶段 1 完成，阶段 2 部分完成

`audit/falcon` 是本项目直接跟踪的普通源码目录，包含 **18 个未经修改的官方经典 Falcon 源文件**。阶段 0、阶段 1 已完成。阶段 2 已完成源码语义审查和指定窗口的公开 API 事件检查；私钥与浮点内容完整性检查尚未执行，因此整个阶段 2 仍为 **部分完成**。

## 当前源码来源

- 官方压缩包：[Falcon-impl-20211101.zip](https://falcon-sign.info/Falcon-impl-20211101.zip)。
- 本轮实际下载并计算的 SHA-256：`d9f982bd825b9903b57b686d6d26018dac173a1dff09f224cc39302f9d85a595`。
- 官方归档、既有 `falcon_512/vendor/falcon` 的 18 个原始文件、本地 `audit/falcon` 逐字节一致。
- 源码 Git tree：`9470c307c3d8320f7e4dc670c8d1cf19a7f6f85c`。

完整来源和文件清单见 [SOURCE.json](SOURCE.json)，归档比对见 [archive_verification.json](stage0/archive_verification.json)。

## 当前固定的主路径

采用 [test_falcon.c](../falcon/test_falcon.c) 的原版公共 API 测试：`test_external_API_inner(logn=9, rng)` 第一轮中的首次 COMPRESSED 动态签名和紧随的正向验签。

实际顺序为：

1. 原始 `falcon_keygen_make()`；
2. `falcon_make_public()` 与公钥对照；
3. `falcon_get_logn()` 参数检查；
4. `falcon_sign_dyn()`；
5. `falcon_verify()` 的正向检查。

该调用者原本就为生成、公钥重新计算、动态签名和验签分别分配工作区。本轮保留该策略。原版测速程序 `speed.c` 的共享工作区方式作为不同调用者背景，不并入这条路径。

持久展开密钥缓冲区虽然已分配，但在第一轮主窗口尚未初始化。本轮关注当前整数表示与动态浮点工作区，不能把未初始化或上一把密钥的展开内容当作当前密钥的有效表示。树签名审计暂缓。

## 与 FrozenTRU 的关系

用户提供的《FrozenTRU: Cold Boot Attacks on NTRU-Based Hash-and-Sign Signatures》第 21 页明确表示：其 Falcon 攻击针对包含树的展开私钥，并认为 `sign_dyn` 不受该文攻击影响。本轮据此优先审计动态路径；尚未得出该路径可恢复或被攻击成功的结论。详细原文与限定见 [caller_policy.md](caller_policy.md)。

## 已完成的功能基线

在临时构建副本中，以 GCC 14.2.0 和原 Makefile 的 `-Wall -Wextra -Wshadow -Wundef -O3` 选项编译，显式链接 `-lm`。实际预处理结果为原生 binary64 后端、AVX2/FMA 关闭、NIST KAT 启用。

完整原版 `test_falcon` 运行 **1 次**，退出码为 **0**，13 项测试全部完成。Falcon-512、Falcon-1024 的 NIST KAT 各运行 100 轮并匹配原版预期摘要。Falcon-512 外部 API 区段完成 12 轮，覆盖 36 次动态签名及 36 次树签名 API 调用；当前选定的首次动态签名和正向验签因此获得功能基线。该计数来自原版确定性测试，不表示独立恢复实验。

原目录与临时副本的 18 个源文件在构建、运行前后均通过身份检查。构建和测试均无超时或信号终止。原版完整测试中包含树签名，不改变后续生命周期研究优先采用动态路径的范围。

详见 [baseline_report.md](baseline_report.md)、[result.json](baseline/result.json)、[完整运行日志](baseline/run.log) 和 [独立证据复核](baseline_review.json)。

## 阶段 2 已取得的事件证据

[representation_inventory.json](representation_inventory.json) 区分六类表示及其来源、调用者所有权和正常工作区复用，[lifecycle_source_review.md](lifecycle_source_review.md) 给出源码依据。

在独立观察副本中，仅为 `test_falcon.c` 增加公开事件记录。指定 `logn=9`、第 0 轮首次 COMPRESSED 动态签名的事件顺序为 **K → B → S → V**，相应公开返回值为 **0、9、0、0**；B 记录的是成功的 `falcon_get_logn()` 返回值。窗口内只保存四条固定大小元数据，全部原测试结束后才输出事件。

观察构建完整执行原测试序列一次，13 项测试和两组 NIST KAT 通过；原测试输出与阶段 1 逐字一致。原目录的 18 个上游文件不变；临时观察副本包含 17 个未改上游文件、1 个按补丁修改的测试调用者及 2 个观察模块文件。

结果见 [pilot_report.md](pilot_report.md)、[pilot/result.json](pilot/result.json)、[events.jsonl](pilot/events.jsonl) 和 [独立复核](pilot_review.json)。`public_event_check=passed` 只表示公开事件检查通过；`stage2_complete=false`，六类表示在四个边界的 24 项内容完整性均为 `not_checked`。观察器不读取、摘要、复制或定位秘密内容，事件成功不等于整数或 FFT 完整保留。

## 阶段 3 内容测量结果（本轮新增）

在独立副本中仅对 `test_falcon.c` 增加四个边界的测量调用，新增 `content_probe.c/.h` 读取调用者缓冲并与同一把密钥的独立解码结果比较。测量窗口为 `logn=9` 第 0 轮首次 COMPRESSED 动态签名及紧随的正向验签，1 把密钥、1 次签名。原版 13 组测试与两组 NIST KAT 输出与阶段 1 逐字节一致，18 个上游文件运行前后不变，17 项验收全部通过。

| 观测项 | 实测值 |
|---|---|
| 编码私钥（1281 B） | K/B/S/V 完全一致 |
| 动态整数基 `f,g,F,G`（S 与 V） | 4 × 512/512 逐字节一致 |
| 动态浮点四槽位（S 与 V） | 三个 4096/4096 完整；`FFT(g)` 槽位 3075/4096，1021 B 被 `s1` 覆盖 |
| 整数与浮点联合存在 | `integer_full_float_partial`（整数全项 + 3/4 浮点槽位） |
| 持久展开缓冲（57352 B） | 窗口内未初始化，且在四点均不等于当前密钥的展开结果 |
| 密钥生成工作区（K） | `f,g` 完好；`F` 槽位已被公钥系数占用（1024/1024 与 h 相同） |

24 项内容完整性中 14 项取得测值、5 项 not_applicable、5 项 not_sampled；后两者都不读作“完好”。复跑：`python3 audit/falcon_review/run_content_check.py --output <新目录>`。完整记录见 [content_report.md](content_report.md) 与 [content/result.json](content/result.json)；只读证据复核见 [evidence_review.md](evidence_review.md)。

### 地址与间隔观测（同窗口）

10 个独立进程 × 每进程 12 轮 × K/B/S/V 边界，共 480 个采样、4800 条地址记录。十块缓冲在同一进程内始终位于一段 **181.4 KB 连续堆区**；K/B/S/V 四个边界与 12 轮迭代的地址完全不变（一次分配、循环复用）。跨进程绝对地址 10/10 不同，跨度 14.0 TiB；但**页内偏移与相邻间隔 10/10 完全相同**，`tmpsd` 内浮点工作区恒在 `+3072`、整数槽位步长恒为 512、展开体恒在 `expkey+8`。关闭 ASLR（`setarch x86_64 -R`）后 3 次运行地址完全一致，说明变化唯一来源是内核随机化。

结论：绝对地址不可预测，块内几何完全确定。详见 [address_report.md](address_report.md)、[address/analysis.json](address/analysis.json)。

## 阶段状态

| 阶段 | 状态 |
|---|---|
| 0：源码物化、来源核验、路径和调用者策略 | 已完成 |
| 1：未插桩构建及当前动态路径功能基线 | 已完成；原版 13 项测试通过 |
| 2：单次生命周期预检 | 部分完成：源码与公开事件已检查；内容完整性未检查 |
| 3：签名返回后整数与动态浮点表示复核 | 已完成单窗口内容测量（1 把密钥 × 1 次签名）；10 把 × 3 次队列未执行 |
| 4：归属与论文模型结论 | 待运行证据 |

阶段 0 的六项验收见 [stage0_report.md](stage0_report.md)，当前计划见 [PLAN.md](PLAN.md)。功能基线协议见 [baseline_protocol.json](baseline_protocol.json)，整体研究协议见 [protocol.json](protocol.json)，本轮公开事件协议见 [lifecycle_protocol.json](lifecycle_protocol.json)。

## 复跑公开 API 事件检查

在项目根目录执行：

```bash
python3 audit/falcon_review/run_lifecycle.py
```

默认在 `results/` 下创建新的事件记录目录，也可用 `--output <新目录>` 指定。已有目录不会被覆盖。脚本运行完整测试流程，只观察一个选定窗口；该命令不执行私钥内容一致性或残留检查。事件检查成功时程序退出码为 0，但结构化阶段状态仍为 `partial`。

## 复跑功能基线

在项目根目录执行：

```bash
python audit/falcon_review/run_baseline.py
```

脚本默认在 `audit/falcon_review/results/` 下创建带时间戳的新记录目录。也可以用 `--output <新目录>` 指定位置；已有目录会被拒绝，不覆盖本次保存的 `baseline/` 证据。脚本在临时副本内构建和运行，保存环境、实际宏配置、完整日志、11 个目标文件及可执行文件的哈希，并检查源码身份。它要求 GCC、GNU Make 和 Python 3；协议固定当前原生 binary64 构建配置，不自动切换到另一种浮点实现。

## 复核源码

在项目根目录执行：

```bash
python audit/falcon_review/verify_source.py --git-ref HEAD
```

该命令只检查公开源码的文件集、长度、Git blob、SHA-256 和普通源码树身份，不生成密钥或读取秘密内存。新检出无需初始化 Falcon 子模块。源目录由 `audit/.gitattributes` 保持原始字节和换行。

已保存的源码检查结果见 [source_verification.json](stage0/source_verification.json)。
