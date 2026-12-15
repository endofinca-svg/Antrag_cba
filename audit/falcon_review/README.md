# Falcon-512：阶段 1 功能基线已完成

`audit/falcon` 是本项目直接跟踪的普通源码目录，包含 **18 个未经修改的官方经典 Falcon 源文件**。阶段 0 的源码与调用者登记、阶段 1 的原版功能基线均已完成。完整原版测试已通过，整数生命周期及签名返回后的保留情况尚未测量。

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

## 阶段状态

| 阶段 | 状态 |
|---|---|
| 0：源码物化、来源核验、路径和调用者策略 | 已完成 |
| 1：未插桩构建及当前动态路径功能基线 | 已完成；原版 13 项测试通过 |
| 2：单次生命周期预检 | 协议已登记；未执行 |
| 3：签名返回后整数与动态浮点表示复核 | 未执行 |
| 4：归属与论文模型结论 | 待运行证据 |

阶段 0 的六项验收见 [stage0_report.md](stage0_report.md)，当前计划见 [PLAN.md](PLAN.md)。功能基线协议见 [baseline_protocol.json](baseline_protocol.json)，后续生命周期协议见 [protocol.json](protocol.json)。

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
