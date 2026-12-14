# Antrag-512 类型与存储表示核验（阶段 3）

## 结论

**本阶段通过。** 在本次 Linux x86_64 / GCC 14.2.0 / NumPy 2.3.5 环境中，原始类型的编译核验与所审查仿真代码的整数、浮点宽度及数组长度一致。87 项类型、大小关系及公开固定标量编码检查全部通过。这个计数是确定性检查项数，不是独立密钥数或恢复成功率。

`secret_key` 的实际类型大小为 **59,392 字节**，对齐要求为 **8 字节**。四组整数成员共 **2,048 字节**，十四组浮点成员共 **57,344 字节**；本次构建中的结构体总填充量为 **0**。完整实际输出见 [`profile.json`](representation/profile.json)，逐项预期与实际值见 [`checks.json`](representation/checks.json)。

## 1. 输入身份与执行方式

- 上游：[`mti/antrag`](https://github.com/mti/antrag/tree/aeab8d4d914647ba1ccf81fb41e98ecd0bd2f6b8)，提交 `aeab8d4d914647ba1ccf81fb41e98ecd0bd2f6b8`。
- 项目审查起点：`9425fae095ebab48c79df9fb67734fa32d4e96c0`。
- 原始源码：[`../antrag/`](../antrag/)，由 [`SOURCE.json`](SOURCE.json) 固定全部 34 个文件。
- 仿真格式依据：[`simulation_representation.json`](simulation_representation.json)，固定 4 个源文件的 Git blob SHA、SHA-256、字节长度及证据行范围。
- 检查程序：[`representation_probe.c`](representation_probe.c) 直接包含原版头文件；[`run_representation.py`](run_representation.py) 负责构建、校验和结果归档。

正式执行命令为：

```bash
python audit/antrag_review/run_representation.py --output audit/antrag_review/representation
```

运行日期为 2026-12-14，产物时间戳使用 UTC。程序在临时目录构建，编译器及选项取自固定源码的 Makefile：`gcc -Wall -Wextra -march=native -O3`，链接选项为 `-lm`。完整命令保存在 `checks.json` 的 `build.argv` 中；`build.log` 为空表示编译器本次没有输出诊断。

本次与既有签名基线比较的系统、架构、libc、GCC 版本、目标、CPU 型号及 `-march=native` 相关特征均相同。实际环境见 [`environment.json`](representation/environment.json)。原始 34 个文件、4 个格式引用源文件，以及前一阶段基线的身份检查均通过；前后记录见 [`source_integrity.json`](representation/source_integrity.json)。

## 2. 编译器确认的类型与对象组成

C 探针使用 `_Generic` 和 `_Static_assert` 检查原始成员类型：四个整数字段必须是 `int8_t[ANTRAG_D]`，十四个浮点字段必须是 `poly`，`poly.coeffs` 必须是 `fpr[ANTRAG_D]`，`fpr.v` 必须是 `double`。所有检查通过后，大小、对齐及长度由原始类型计算并输出。

| 类型 | 大小（字节） | 对齐要求（字节） |
|---|---:|---:|
| `int8_t` | 1 | 1 |
| `double` | 8 | 8 |
| `fpr` | 8 | 8 |
| `poly` | 4,096 | 8 |
| `secret_key` | 59,392 | 8 |

| 对象组成 | 实际结果 |
|---|---:|
| `f,g,F,G` 各自的元素数 | 512 |
| `poly.coeffs` 的元素数 | 512 |
| 整数成员数 | 4 |
| 浮点多项式成员数 | 14 |
| 整数成员大小之和 | 2,048 字节 |
| 浮点成员大小之和 | 57,344 字节 |
| 整体大小减去成员大小之和 | 0 字节 |
| `fpr` 相对其 `double` 成员的额外填充 | 0 字节 |
| `poly` 相对其 `fpr` 数组的额外填充 | 0 字节 |

这些结果说明指定构建中的类型组成和聚合大小。探针没有创建私钥实例；因此，这里的类型大小不应被解释为原签名程序某一时刻的实际驻留测量。

## 3. 浮点数值特征与公开编码对照

实际数值参数为：

| 参数 | 结果 |
|---|---:|
| `CHAR_BIT` | 8 |
| `FLT_RADIX` | 2 |
| `DBL_MANT_DIG` | 53 |
| `DBL_MIN_EXP` | -1021 |
| `DBL_MAX_EXP` | 1024 |
| `__STDC_IEC_559__` 宏 | 已定义 |
| C 整数与 Python 的本机字节序 | 均为小端 |

上述参数具有 binary64 的数值特征；另外使用公开标量对照了实际对象字节。整数样例为 `-128,-1,0,1,127`；浮点样例为 `0.0,-0.0,1.0,-1.0,0.5`。C 端仅通过 `memcpy` 检查这些固定标量的对象表示。

| 对照项目 | 结果 |
|---|---|
| C `int8_t` 与 NumPy `int8`、Python `struct` | 全部固定样例一致 |
| C `double` 与 NumPy 原生 `float64`、Python 原生字节序的 `struct` | 全部固定样例一致 |
| NumPy 显式 `<f8` 与 Python 小端 `struct` | 全部固定样例一致 |
| NumPy 原生 `uint64` 视图 | 全部固定样例一致 |
| NumPy 显式 `<u8` 字节及视图 | 全部固定样例一致 |
| 本机 C `double` 字节与显式小端编码直接比较 | 全部固定样例一致 |

这些对照验证了所列样例和本次环境；没有将有限样例扩大为对所有浮点对象编码、NaN 载荷或其他字节序平台的完整证明。

## 4. 与现有仿真的对应关系

本轮只审查以下四个文件中的类型、长度和编码表达式。未导入或执行这些源程序，也未读取生成的密钥数据。

| 路径 | 已核对的约定 | 本次对应结果 |
|---|---|---|
| `antrag_512/experiment.py` | 原生 `int8`、`float64`、`uint64` 视图 | 本机类型宽度和公开样例编码相符 |
| `antrag_512/channel_models.py` | 完整数组序列化显式使用 `<f8` / `<u8`，数组长度固定，拼接不加入 ABI 填充 | 本机公开样例的小端编码及聚合大小相符 |
| `antrag_512/key_generation/generate.py` | 每把密钥分配 `(4,512)` 的整数数组及 `(14,512)` 的原生浮点数组，通过 ctypes 对接 | 元素宽度、ctypes 大小与对齐、数组长度相符 |
| `antrag_512/key_generation/adapter.c` | 输出元素类型是 `int8_t` 和 `double` | 与 C 探针及 Python 对应类型相符 |

这里需要保持三个区分。

第一，原生计算与显式小端序列化是不同约定；两者在本次小端环境中的固定样例一致，不能据此宣布所有路径均可跨字节序平台使用。所查代码还包含原生浮点视图。

第二，`bitorder="little"` 规定的是每个字节内的比特顺序，不能单独用于判断浮点字节序。

第三，生成的 NPZ 是命名数组的压缩容器，不能把 NPZ 文件本身称作原始 C 私钥对象的内存镜像。现有 NPZ 文件的实际头信息与内容没有在本阶段重新检查。

聚合大小与标量编码相符是实现表示一致性的证据。本阶段没有比较完整对象的逐字节排列、字段序列映射或 FFT 槽位顺序，因此不宣称这些更强的映射关系已通过验证。

## 5. 复跑与验收

在项目根目录执行：

```bash
python audit/antrag_review/run_representation.py
```

需要 Python 3、NumPy、GCC；本次实际使用 NumPy 2.3.5。默认输出到被 Git 忽略的 `audit/antrag_review/representation_results/`。已有输出目录会被拒绝，另一次运行应使用新的 `--output` 路径。

| 证据文件 | 内容 |
|---|---|
| [`profile.json`](representation/profile.json) | 独立 C 检查程序的实际输出 |
| [`checks.json`](representation/checks.json) | 输入身份、命令、逐项比较、运行状态及证据范围 |
| [`environment.json`](representation/environment.json) | 本次环境与构建相关变量 |
| [`build.log`](representation/build.log)、[`run.log`](representation/run.log) | 编译诊断及公开标量/类型输出 |
| [`source_integrity.json`](representation/source_integrity.json) | 原始源码、格式依据文件及既有基线的前后检查 |
| [`artifacts.json`](representation/artifacts.json) | 本次结果文件的哈希与大小 |

本阶段完成了固定实现和当前构建环境下的类型、聚合大小及所列编码约定核验。正常签名期间的实际驻留、物理内存映射和断电读回能力属于后续独立证据，未包含在本次通过结论中。
