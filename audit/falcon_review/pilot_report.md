# Falcon 阶段 2：公开事件检查通过，内容完整性预检未完成

**阶段 2 目前为部分完成。** 本轮完成了六类表示及工作区生命周期的源码审查，并在保留原版完整测试序列的观察构建中记录了指定窗口的 K、B、S、V 四个公开事件。观察构建完整运行 1 次，13 组原版功能测试及两组 NIST KAT 均通过，测试输出与阶段 1 保存的输出逐字一致。

本轮没有由观察模块读取、摘要、复制或定位私钥及浮点工作区内容，因而**没有测出签名返回后整数是否完整保留，也没有测出整数与浮点表示是否在同一时点完整共存**。结构化结果明确保存 `status: partial`、`stage2_complete: false`、`public_event_check: passed`、`content_integrity_check: not_executed`；相关保留判断均为 `not_checked`。[本轮结果](pilot/result.json)

## 1. 实际完成的范围

本轮沿用固定源码 `audit/falcon/`，其源码树为 `9470c307c3d8320f7e4dc670c8d1cf19a7f6f85c`。执行时仓库提交为 `1d885d0b2b7c905ac941982f28c4f9c9b68b0355`。来源清单见 [SOURCE.json](SOURCE.json)。

观察范围固定为原版 `test_external_API_inner(logn=9)` 第 0 轮：原始密钥生成、公钥重新计算及比较、参数检查、首次 COMPRESSED 动态签名和紧随的正确消息验签。观察在 V 点后关闭，原版后续测试继续运行。

因此，“观察一把密钥、一次签名”指的是**完整测试进程中的一个指定窗口**，不表示整个进程只生成一把密钥或只签名一次。原版完整测试中的其他参数、其他签名格式及树签名分支仍然执行。[执行协议](lifecycle_protocol.json) · [调用者差异](lifecycle_observer.patch)

| 原计划事项 | 本轮状态 | 实际证据 |
|---|---|---|
| 表示来源、对象所有权与正常工作区复用登记 | 已完成 | 六类表示的源码清单与审查报告 |
| 指定 K/B/S/V 边界的公开控制流检查 | 已完成 | 4 条事件，顺序和公开返回值均匹配 |
| 观察构建的正常功能检查 | 已完成 | 完整测试退出码 0，13 组完成，两组 KAT 匹配 |
| 编码私钥、整数及浮点内容的内部完整性比较 | **未执行** | 全部内容状态保留 `not_checked` |
| S/V 时点四个整数多项式的完整保留判断 | **未验证** | 没有内容比较结果 |
| 同一时点整数与浮点表示的联合完整性判断 | **未验证** | 没有联合内容观察 |
| 运行时位置关系、连续物理驻留、冷启动获取或恢复 | **未测量** | 不属于本轮事件检查所得证据 |

## 2. 四个公开事件的实际结果

[events.jsonl](pilot/events.jsonl) 恰好保存以下 4 条记录，全部属于 `logn=9`、`iteration=0` 的指定窗口：

| 事件 | 前置公开操作 | 实际公开返回值 | 事件含义 |
|---|---|---:|---|
| K | `falcon_keygen_make` | `0` | 密钥生成成功返回 |
| B | `falcon_get_logn` | `9` | 原版公钥对照及参数检查已通过，尚未进入所选动态签名 |
| S | `falcon_sign_dyn` | `0` | 公共动态签名 API 成功返回，立即验签尚未开始 |
| V | `falcon_verify` | `0` | 紧随的正确消息验签成功返回 |

**B 点的 `9` 是正确结果，不是错误码。** 该点记录的是 `falcon_get_logn` 的返回值，原调用者已经检查它等于当前 `logn`。K、S、V 则记录对应公开操作成功返回的 `0`。事件位置均在原版成功检查之后；任何相关原检查失败都会中止原测试。[lifecycle_observer.patch](lifecycle_observer.patch)

每条事件同时明确记录 `content_observation: not_checked`。上述记录证明这四个公开边界按预定顺序到达，并证明相应公开检查通过；它们不对边界处的私钥内容作出证明。S 点是公共签名 API 的返回边界，没有用内部采样或底层计算结束来替代。

## 3. 实际环境、构建及测试

| 项目 | 实测记录 |
|---|---|
| 执行日期 | 2026 年 12 月 15 日 |
| 整轮起止时间 | 北京时间 12:02:38.758960—12:02:55.413039；UTC 04:02:38.758960—04:02:55.413039 |
| 平台 | Linux 6.18.64，x86-64，glibc 2.41 |
| 编译器 | GCC 14.2.0，Debian `14.2.0-19` |
| 构建工具 | GNU Make 4.4.1；GNU patch 2.8 |
| 编译选项 | `-Wall -Wextra -Wshadow -Wundef -O3` |
| 链接库 | `-lm` |
| 实际浮点后端 | `FALCON_FPNATIVE=1`，`FALCON_FPEMU=0` |
| AVX2 / FMA | 均为 `0` |
| NIST KAT 开关 | `DO_NIST_TESTS=1` |
| 观察模块编译耗时 | 0.114696 秒 |
| 原测试及库构建、链接耗时 | 10.643869 秒 |
| 完整测试运行耗时 | 5.699251 秒 |
| 完整测试执行次数 | 1 次 |
| 预处理、编译、链接及运行状态 | 均成功；无超时或信号终止 |

这些值来自 [environment.json](pilot/environment.json)、[compiler_macros.log](pilot/compiler_macros.log) 及 [result.json](pilot/result.json)。耗时用于记录本次执行，不作为签名性能测量。

观察模块单独编译为一个额外目标文件，再通过 Make 命令行的 `OBJ` 参数参与链接。原 Makefile 内容未修改。编译产物共有 12 个 `.o` 文件及一个测试程序，其大小和 SHA-256 全部记录在 `result.json` 的 `artifacts` 中。临时构建目录完成后已清理，仓库保留产物身份记录和可复跑输入，而非这些二进制文件本身。

[run.log](pilot/run.log) 完整包含原来的 13 组测试成功输出；Falcon-512 和 Falcon-1024 的 NIST KAT 各执行 100 轮，摘要分别匹配 `a57400cbaee7109358859a56c735a3cf048a9da2` 和 `affdeb3aa83bf9a2039fa9c17d65fd3e3b9828e2`。该日志与 [阶段 1 运行日志](baseline/run.log) 逐字一致。

本轮运行器的 22 项验收条件全部通过，包括原源码身份、预定补丁、构建配置、实际构建命令、公开事件、功能输出和输入文件不变。验收中包含“内容状态仍为未检查”的范围检查，因此这些条件全部通过仍不等于内容完整性预检已经完成。[result.json](pilot/result.json)

## 4. 原目录与观察副本分别核对

原始 `audit/falcon/` 目录中的 18 个文件在运行前后均匹配固定来源清单，没有修改。临时副本施加补丁前也通过了这 18 个文件的身份核对。

观察副本的组成是：

- 17 个保持原样的上游文件；
- 1 个按登记补丁修改的 `test_falcon.c`；
- 新增的 `lifecycle_probe.h` 和 `lifecycle_probe.c`。

因此，观察副本有 **20 个登记的源文件项**，不能把它写成“18 个文件全部与上游未修改版本相同”。补丁后的 `test_falcon.c` 与预先登记的 SHA-256 匹配，观察副本的 20 个源文件项在构建和运行前后保持一致。[observer_source_manifest.json](pilot/observer_source_manifest.json) · [patch.log](pilot/patch.log)

观察接口只接收阶段枚举、公开参数、轮次和公开返回值，不接收私钥或工作区指针。K/B/S/V 窗口内仅向固定的 4 个元数据槽写入事件；文件操作和格式化输出在整个原版测试完成之后进行。观察模块不调用原测试随机源，不新增私钥内容副本。[lifecycle_probe.h](lifecycle_probe.h) · [lifecycle_probe.c](lifecycle_probe.c)

这些设计和功能输出对照说明了实际观察范围，不能扩展为“插桩对物理内存布局、缓存或驻留状态完全没有影响”的结论。本轮没有进行这类测量。

[独立复核](pilot_review.json) 的 21 项检查全部通过，覆盖当前输入与证据哈希、18 个原文件、重建后的补丁源码、20 项观察源清单、实际构建配置、完整测试输出和四个事件。该复核没有重新构建或运行密码测试。12 个目标文件与测试程序已经清理，独立复核核对的是 13 份留存身份记录的完整性，没有事后重新读取这些已删除产物的字节。

## 5. 内容完整性状态表

源码清单区分了编码私钥、生成整数、公钥重新计算整数、动态签名整数基、动态浮点表示和持久展开私钥六类对象。其运行时内容完整性状态如下：[representation_inventory.json](representation_inventory.json) · [本轮状态矩阵](pilot/result.json)

| 表示 | K | B | S | V |
|---|---|---|---|---|
| 编码私钥 | `not_checked` | `not_checked` | `not_checked` | `not_checked` |
| 密钥生成整数中间量 | `not_checked` | `not_checked` | `not_checked` | `not_checked` |
| 公钥重新计算整数中间量 | `not_checked` | `not_checked` | `not_checked` | `not_checked` |
| 动态签名整数基 `f,g,F,G` | `not_checked` | `not_checked` | `not_checked` | `not_checked` |
| 动态浮点工作表示 | `not_checked` | `not_checked` | `not_checked` | `not_checked` |
| 持久展开私钥 | `not_checked` | `not_checked` | `not_checked` | `not_checked` |

六类表示、四个边界，共 **24 项内容完整性判断均未执行**。`not_checked` 既不表示不存在，也不表示已经清零或已经完整保留。`f,g,F,G` 没有被逐个进行内容比较。

与此分开的源码结论是：动态签名成功路径会解码并补全整数基；动态浮点工作表示会被正常运算改写和复用；原调用者的工作区在所选窗口内尚未释放；第一轮的持久展开对象尚未为当前密钥执行展开初始化。这些结论已在 [lifecycle_source_review.md](lifecycle_source_review.md) 中注明原操作及证据来源，不能把它们填成运行时内容检查结果。

## 6. 证据与复跑入口

| 文件 | 用途 |
|---|---|
| [lifecycle_protocol.json](lifecycle_protocol.json) | 公开事件观察的执行范围与验收条件 |
| [representation_inventory.json](representation_inventory.json) | 六类表示、对象归属、源码预期与未检查的内容状态 |
| [lifecycle_source_review.md](lifecycle_source_review.md) | 表示来源、正常复用及生命周期的源码审查 |
| [lifecycle_observer.patch](lifecycle_observer.patch) | 临时测试调用者的可复核差异 |
| [lifecycle_probe.h](lifecycle_probe.h)、[lifecycle_probe.c](lifecycle_probe.c) | 仅接收公开元数据的事件模块 |
| [run_lifecycle.py](run_lifecycle.py) | 构建、运行、日志保存和验收入口 |
| [pilot/result.json](pilot/result.json) | 实际执行状态、检查结果、源码和产物身份、输入及证据哈希 |
| [pilot/events.jsonl](pilot/events.jsonl) | K/B/S/V 四个公开事件 |
| [pilot/environment.json](pilot/environment.json)、[pilot/compiler_macros.log](pilot/compiler_macros.log) | 实际工具链与生效宏 |
| [pilot/build.log](pilot/build.log)、[pilot/observer_build.log](pilot/observer_build.log)、[pilot/run.log](pilot/run.log) | 完整构建与执行记录 |
| [pilot/observer_source_manifest.json](pilot/observer_source_manifest.json) | 观察副本的 20 个源文件项 |
| [pilot_review.json](pilot_review.json) | 21 项独立方法及保存证据复核，包含复核范围和局限 |

在仓库根目录运行：

```bash
python3 audit/falcon_review/run_lifecycle.py
```

默认会在 `audit/falcon_review/results/` 下创建带时间戳的新目录。也可以使用 `--output audit/falcon_review/results/events-recheck-01` 指定一个尚不存在的目录。已有目录会被拒绝覆盖。

该命令复跑的是本报告中的**公开事件检查**。运行器在事件验收通过时返回 `0`，同时把整体阶段状态写为 `partial`；退出码 `0` 不能被解释为整数或浮点内容保留已经通过验收。

## 7. 本轮可支持的结论

当前证据支持：在固定源码、记录的 GCC 配置和原版独立工作区调用者策略下，指定动态签名窗口按 K/B/S/V 的顺序成功完成；公共事件观察构建保留了原版完整功能测试的成功输出。表示清单与源码审查进一步区分了各操作的整数来源、动态浮点工作区的正常复用，以及当前窗口尚未执行的持久展开初始化。

当前证据仍不能回答用户最关心的“签名成功返回时四个整数是否完整保留”，也不能回答对应浮点表示的完整性及二者联合存在的问题。原计划中的这些内容检查没有执行，阶段 2 不应标为全部完成。
