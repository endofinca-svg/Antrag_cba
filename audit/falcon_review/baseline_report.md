# Falcon 阶段 1：原版功能基线已通过

本轮在独立构建副本中编译并完整执行了 **1 次未经修改、未经插桩的原版 `test_falcon`**。编译和测试进程均以退出码 `0` 结束，13 组原版测试全部完成，两组 NIST KAT 均通过。固定的 Falcon-512 动态签名主路径包含在这次成功执行中，因此阶段 1 的功能基线已完成。[结构化结果](baseline/result.json) 与 [完整运行日志](baseline/run.log) 保存了验收证据。

**这一结果确认所选实现和调用流程可以正常完成密钥生成、动态签名及验签；尚未测量签名返回后整数系数或浮点工作区的保留情况。** `lifecycle_observation`、`memory_observation` 仍为 `not_run`，`selected_route.retention_claim` 为 `not_tested`。

## 1. 实际执行范围与时间

| 项目 | 本轮实测记录 |
|---|---|
| 执行日期 | 2026 年 12 月 15 日 |
| 整轮基线起止时间 | 北京时间 11:17:03.935324—11:17:22.122657；UTC 03:17:03.935324—03:17:22.122657 |
| 编译起止时间 | 北京时间 11:17:04.143697—11:17:15.765264 |
| 编译耗时 | 11.621578 秒 |
| 原版测试起止时间 | 北京时间 11:17:15.768150—11:17:22.111187 |
| 原版测试耗时 | 6.343154 秒 |
| 原版测试执行次数 | 1 次 |
| 编译 / 测试退出码 | `0` / `0` |
| 超时 / 信号终止 | 均未发生 |

时间与进程状态来自 [result.json](baseline/result.json) 的 `commands` 字段。上述耗时用于记录本次执行，不能作为 Falcon 签名性能数据；本轮没有运行 `speed` 或 `test_speed()`。

运行器复制固定清单中的 18 个文件到独立临时目录，在副本内构建和执行，完成后清理该副本。原始 `audit/falcon/` 目录没有生成目标文件或测试程序，原版 C 源码和 Makefile 均未修改。[run_baseline.py](run_baseline.py) 记录了这一流程。

## 2. 固定源码与实际构建配置

本轮使用的源码仍是 [SOURCE.json](SOURCE.json) 登记的官方 `Falcon-impl-20211101` 快照。运行时仓库提交为 `14a537bcfd92121b466d7e2465f5eb2c27e97656`，`audit/falcon` 的源码树为：

```text
9470c307c3d8320f7e4dc670c8d1cf19a7f6f85c
```

[result.json](baseline/result.json) 分别保存了原始目录和构建副本在执行前后的四份逐文件核对记录。四次检查均为 18 个文件全部匹配固定清单，没有源码内容漂移。运行器、基线协议和来源清单的输入 SHA-256 也已登记，便于区分本次执行输入与后续文档提交。

| 配置项 | 实际值 |
|---|---|
| 操作系统与架构 | Linux 6.18.64，`x86_64`，glibc 2.41 |
| C 编译器 | GCC 14.2.0，Debian `14.2.0-19` |
| 编译目标 | `x86_64-linux-gnu` |
| 构建工具 | GNU Make 4.4.1 |
| 环境中的链接器 | GNU ld，GNU Binutils 2.44；实际链接命令由 GCC 驱动 |
| 编译选项 | `-Wall -Wextra -Wshadow -Wundef -O3` |
| 链接库 | `-lm` |
| 浮点后端 | `FALCON_FPNATIVE=1`，`FALCON_FPEMU=0` |
| AVX2 / FMA | `FALCON_AVX2=0`，`FALCON_FMA=0` |
| 密钥生成 RNG 选项 | `FALCON_KG_CHACHA20=0` |
| NIST KAT | `DO_NIST_TESTS=1`，本轮实际启用 |
| `double` 配置 | 8 字节，53 位有效二进制精度，最大指数宏为 1024 |

这些值来自 [environment.json](baseline/environment.json) 和对原版 `test_falcon.c` 执行预处理得到的 [compiler_macros.log](baseline/compiler_macros.log)，没有仅凭平台名称推定后端。实际构建命令为：

```bash
make CC=gcc LD=gcc LIBS=-lm test_falcon
```

这次显式选用 GCC 编译与链接，保留原 Makefile 的警告选项及 `-O3`。完整的 11 条编译命令和 1 条链接命令均已保存，并与 [baseline_protocol.json](baseline_protocol.json) 核对一致；[build.log](baseline/build.log) 中没有编译警告或错误。

生成的 `test_falcon` 为 327688 字节，SHA-256 为：

```text
53bb646ab5f2f2067ae48204779389a684f171f0ce031bce77237f3d0a9eff5a
```

[result.json](baseline/result.json) 的 `artifacts` 还记录了全部 11 个 `.o` 文件的大小及 SHA-256。构建产物随临时副本清理，仓库保存的是这些身份记录和完整日志。

随后进行了独立的只读证据复核，[baseline_review.json](baseline_review.json) 中 16 项检查均通过。复核重新计算了当前原版源码及已保存输入、日志的哈希，并依据固定源码独立核对完整输出。它没有再次运行构建或测试；已清理的二进制和目标文件仅能核对本次留下的身份记录，不能宣称事后重新读取并计算了这些产物的哈希。

## 3. 13 组原版测试的完成情况

原版测试完整运行，保留了原来的参数集合、测试顺序、随机数初始化、调用者分配及工作区使用方式。[run.log](baseline/run.log) 中的 13 组测试均到达各自的 `done.`，并且整个进程正常退出：

| 原版测试组 | 结果 |
|---|---|
| SHAKE256 | 完成 |
| 编码 / 解码 | 完成 |
| 验签 | 完成 |
| RNG | 完成 |
| 浮点块运算 | 完成，固定测试摘要匹配 |
| 多项式运算 | 完成 |
| 半高斯采样器 | 完成 |
| 采样器 | 完成 |
| 内部签名测试 | 完成 |
| 密钥生成 | `logn=1…10` 均完成 |
| 公共 API | `logn=1…10` 均完成，每个参数 12 轮 |
| NIST KAT，Falcon-512 | 100 轮完成，摘要匹配 |
| NIST KAT，Falcon-1024 | 100 轮完成，摘要匹配 |

两组 KAT 本轮均未跳过。实际输出的 SHA-1 测试摘要为：

| KAT | 100 轮完成后的摘要 |
|---|---|
| Falcon-512 | `a57400cbaee7109358859a56c735a3cf048a9da2` |
| Falcon-1024 | `affdeb3aa83bf9a2039fa9c17d65fd3e3b9828e2` |

以上为原版测试向量的固定校验结果；本轮未添加私钥数值、内存地址或内存镜像输出。

## 4. 对当前 Falcon-512 动态签名主线的含义

当前研究主线继续使用 [caller_policy.md](caller_policy.md) 固定的原版 `test_external_API_inner(logn=9)`：第 0 轮中，生成密钥、重新导出并比较公钥、检查参数，随后第一次执行 `FALCON_SIG_COMPRESSED` 的 `falcon_sign_dyn`，并立即对正确消息执行 `falcon_verify`。密钥生成、重新导出公钥、动态签名及验签使用原版调用者分别分配的工作区。

这条路径的功能完成由以下证据共同支持：原版 [test_falcon.c](../falcon/test_falcon.c) 内容未改动；该函数任一相关调用失败都会终止测试；本轮完整公共 API 测试通过且进程退出码为 `0`。本轮没有为这一窗口单独增加运行时钩子或输出。

日志中的 `[9]` 仅表示进入 `logn=9`；其后的 **12 个点** 才对应这一参数下的 12 轮完整公共 API 测试。原版每轮执行 `COMPRESSED`、`PADDED`、`CT` 三种格式的动态签名，然后展开私钥并执行三种格式的树签名。因此，在 Falcon-512 的这 12 轮中，源码控制流对应：

| 范围 | 成功完成的调用数 |
|---|---:|
| 公共 `falcon_sign_dyn` | 36 |
| 公共 `falcon_sign_tree` | 36 |

这两个计数由固定源码及测试完整通过共同推得，**不是新增运行时计数器的测量结果，也不是整个测试程序全部内部签名调用的总数**。12 轮沿用原版确定性测试 PRNG，不能据此称为独立随机样本或冷启动恢复实验。

完整原版测试包含其他参数和 `sign_tree`，本轮保留这些内容以建立完整功能基线；后续研究选定的观察窗口仍为第一轮第一次动态签名及其立即验签。该窗口内，原版 `expkey` 缓冲区虽已分配，但尚未为当前密钥执行展开，不能把它记作当前密钥的已初始化展开表示。后续轮次和同轮后续调用的工作区复用也不能与这一窗口混为一谈。

## 5. 证据与复现入口

| 文件 | 用途 |
|---|---|
| [run_baseline.py](run_baseline.py) | 独立副本构建、单次完整执行和验收入口 |
| [baseline_protocol.json](baseline_protocol.json) | 固定编译配置、测试范围、预期输出及验收规则 |
| [SOURCE.json](SOURCE.json) | 18 个原版源码文件及来源清单 |
| [baseline/result.json](baseline/result.json) | 退出码、时间、源码前后核对、产物身份、输入及证据哈希、所有验收结果 |
| [baseline/environment.json](baseline/environment.json) | 实际工具链、平台和生效配置 |
| [baseline/compiler_macros.log](baseline/compiler_macros.log) | 原版测试翻译单元的完整预处理宏记录 |
| [baseline/build.log](baseline/build.log) | 完整构建日志 |
| [baseline/run.log](baseline/run.log) | 单次完整原版测试日志 |
| [baseline_review.json](baseline_review.json) | 独立只读证据复核及其范围限制 |

在仓库根目录执行以下命令即可按已固定的 GCC 配置重新建立基线：

```bash
python3 audit/falcon_review/run_baseline.py
```

默认输出到带 UTC 时间戳的新目录 `audit/falcon_review/results/baseline-<时间戳>/`。也可以指定一个尚不存在的证据目录：

```bash
python3 audit/falcon_review/run_baseline.py --output audit/falcon_review/results/baseline-recheck-01
```

脚本拒绝覆盖已存在的输出目录。它会先核对源码和实际编译配置，再构建和运行；配置不匹配时会明确失败。不同工具链或平台需要另行登记，不能把新环境结果直接当成本次记录。复跑耗时或二进制哈希可能随构建环境变化，判断依据应包括实际配置、源码身份、进程状态及测试输出。

## 6. 已完成的目标与尚待验证的问题

阶段 1 已为后续审计建立可复跑的原版功能参照：固定源码可以在记录的工具链配置下完整通过测试，选定的原始密钥生成、动态签名、验签流程能够成功执行。

当前证据尚不能回答解码后的整数基底在签名返回时是否完整保留、它与动态浮点数据是否同时存在、验签或后续工作区复用是否改变其内容，也没有提供字段位置关系、物理内存驻留或冷启动获取概率的结论。上述问题仍属于 [protocol.json](protocol.json) 和 [PLAN.md](PLAN.md) 登记的后续阶段；本报告没有将功能基线通过写成整数保留或恢复成功。
