# Antrag-512 源码与生命周期审计（步骤 2）

审计日期：2026-12-14。本文核对固定版本的源程序结构与调用关系；构建和运行结果由同目录的基线记录单独提供。

| 项目 | 本轮对象 |
|---|---|
| 上游仓库 | <https://github.com/mti/antrag> |
| 固定提交 | `aeab8d4d914647ba1ccf81fb41e98ecd0bd2f6b8` |
| 本轮源码目录 | [`../antrag/`](../antrag/) |
| 文件身份记录 | [`SOURCE.json`](SOURCE.json)，覆盖全部 34 个上游文件 |
| 参数 | `ANTRAG_D = 512`，`ANTRAG_Q = 12289` |
| 证据层次 | 静态源码审计；不把它解释成优化后二进制的实际驻留测量或物理断电读回实验 |

参数见固定版本的 [`param.h`](https://github.com/mti/antrag/blob/aeab8d4d914647ba1ccf81fb41e98ecd0bd2f6b8/param.h#L4-L6)。以下行号均对应这一上游提交。

## 1. 文件与函数入口

| 文件 | 核对位置 | 作用 |
|---|---|---|
| [`poly.h`](../antrag/poly.h) | 第 7–43 行 | `poly`、`secret_key`、`public_key`、`signature` 的字段声明 |
| [`fpr.h`](../antrag/fpr.h) | 第 41–47 行 | `fpr` 是包含原生 `double v` 的结构体 |
| [`api.h`](../antrag/api.h) | 第 7–11 行 | 部分密钥生成、完整密钥生成、签名、验签与采样接口 |
| [`keygen.c`](../antrag/keygen.c) | 第 153–218 行 | `keygen_fg`：生成整数 `f,g` 及其 FFT 字段 |
| [`keygen.c`](../antrag/keygen.c) | 第 221–255 行 | `keygen_full`：完成公钥、`F,G` 与其余预计算字段 |
| [`keygen.c`](../antrag/keygen.c) | 第 9–103 行 | GSO、采样宽度和 `beta` 预计算 |
| [`sign.c`](../antrag/sign.c) | 第 53–137 行 | `sampler` 和 `sign` 使用已展开的私钥字段 |
| [`sign.c`](../antrag/sign.c) | 第 140–157 行 | `verify` 使用消息、公钥和签名 |
| [`poly.c`](../antrag/poly.c) | 第 28–75 行 | FFT、多项式运算与复制封装；区分结果参数和只读参数 |
| [`main.c`](../antrag/main.c) | 第 85–238 行 | 原始正确性测试及多组性能测试 |

`keygen_full` 调用的 `Zf(compute_public)` 和 `Zf(solve_NTRU)` 分别由 [`vrfy.c`](../antrag/vrfy.c) 和 [`falcon_keygen.c`](../antrag/falcon_keygen.c) 提供。这里记录调用边界；本轮未将源码结构审计扩展成对底层数值算法的形式化正确性证明。

## 2. 私钥字段及直接使用关系

`secret_key` 直接包含下列数组字段，不是分别指向这些数组的指针。`poly` 定义为 `fpr coeffs[ANTRAG_D]`，而 `fpr` 包装的是原生 `double`。因此，本实现确实在同一个 C 结构体中声明了整数表示与浮点预计算表示。出处：[`poly.h` 第 7–31 行](https://github.com/mti/antrag/blob/aeab8d4d914647ba1ccf81fb41e98ecd0bd2f6b8/poly.h#L7-L31)、[`fpr.h` 第 41–47 行](https://github.com/mti/antrag/blob/aeab8d4d914647ba1ccf81fb41e98ecd0bd2f6b8/fpr.h#L41-L47)。

| 字段类别 | 字段 | 声明表示 | 完整生成后的用途 | `sign` / `sampler` 直接读取 |
|---|---|---|---|---|
| 整数基底 | `f, g, F, G` | 四组 `int8_t[ANTRAG_D]` | 构造公钥、求解及建立对应 FFT 字段 | 否 |
| 基底 FFT | `b10, b11, b20, b21` | 四组 `poly` | 对应 `f,g,F,G` 的频域表示 | 是 |
| GSO | `GSO_b10, GSO_b11, GSO_b20, GSO_b21` | 四组 `poly` | 计算 `sigma` 与 `beta` | 否 |
| 采样投影预计算 | `beta10, beta11, beta20, beta21` | 四组 `poly` | 采样过程的频域运算 | 是 |
| 采样宽度 | `sigma1, sigma2` | 两组 `poly` | 采样过程的宽度处理 | 是 |

浮点字段总计十四组，签名采样器直接读取其中十组。这个计数描述的是所查源码中的读操作；没有据此认定未被读取的字段在编译后一定被删除，或一定保持某种物理驻留状态。

本轮不从 `double` 这个 C 类型名称推导所有平台都采用相同的存储 ABI。具体大小、对齐和浮点格式属于指定构建环境的另行验证事项。

## 3. 密钥生成与展开的真实顺序

### 3.1 `keygen_fg` 只完成部分字段

`keygen_fg` 内部首先建立浮点候选，把候选写入 `b10,b11`，执行逆 FFT，再由 `decode_odd` 写入整数数组 `sk->f,sk->g`。随后，它将得到的整数系数重新写回 `b10,b11`，执行 FFT，并进行接受检查；检查不通过时重新生成。该函数正常返回时，`f,g` 及对应的 `b10,b11` 已形成一组当前结果。出处：[`keygen.c` 第 153–218 行](https://github.com/mti/antrag/blob/aeab8d4d914647ba1ccf81fb41e98ecd0bd2f6b8/keygen.c#L153-L218)。

该函数没有为当前 `f,g` 完成 `F,G`、`b20,b21`、GSO、`sigma` 或 `beta`。如果输入是尚未完整初始化的 `sk`，这些未写字段不能作为有效密钥读取；如果输入是上一把完整密钥对象，它们可能仍属于上一轮生成。因此，单独调用 `keygen_fg` 不能被当作生成了一把完整的新私钥。

函数中的局部 `double f[ANTRAG_D],g[ANTRAG_D]` 是候选生成工作数组，与结构体中的 `int8_t f[ANTRAG_D],g[ANTRAG_D]` 是不同对象。字段名称相似不代表它们具有相同表示或生命周期。

### 3.2 `keygen_full` 建立完整对象

`keygen_full` 的源码顺序如下：

1. 调用 `keygen_fg(sk)`，得到当前整数 `f,g` 及已建立的 `b10,b11` FFT 表示。
2. 用当前 `f,g` 计算公钥的整数表示 `pk->hint`。失败时重新生成。
3. 求解并写入 `sk->F,sk->G`。失败时回到生成循环。
4. 将 `F,G` 转为 `b20,b21` 的浮点系数，并执行 FFT。
5. 由 `pk->hint` 建立公钥浮点字段 `pk->h` 的 FFT 表示。
6. 依次执行 `compute_GSO`、`compute_sigma`、`compute_beta_hat`，然后返回生成尝试次数。

出处：[`keygen.c` 第 221–255 行](https://github.com/mti/antrag/blob/aeab8d4d914647ba1ccf81fb41e98ecd0bd2f6b8/keygen.c#L221-L255)。`b10,b11` 的 FFT 已经在 `keygen_fg` 中完成，不能把全部四个基底 FFT 都描述成在 `keygen_full` 的最后统一建立。

`keygen_full` 的返回值是累计尝试次数，不是常见的“返回零表示成功”的错误码。对正常返回后的对象进行解释时，必须使用实际接口语义。

### 3.3 GSO 字段注释需要结合赋值理解

`poly.h` 的 GSO 字段行尾注释容易被读成所有 GSO 字段都已经除过范数。实际 `compute_GSO` 先复制四个基底字段，随后只对第二行减去投影；第一行保持复制得到的值。共轭和范数除法进一步出现在 `compute_beta_hat` 中。出处：[`keygen.c` 第 9–37 行](https://github.com/mti/antrag/blob/aeab8d4d914647ba1ccf81fb41e98ecd0bd2f6b8/keygen.c#L9-L37)、[第 79–103 行](https://github.com/mti/antrag/blob/aeab8d4d914647ba1ccf81fb41e98ecd0bd2f6b8/keygen.c#L79-L103)。

因此，审计记录使用“GSO 字段”和“`beta` 预计算字段”分别描述二者，不把所有 GSO 字段统称为归一化后的数组。

## 4. 正常签名和验签路径

`sign` 接收 `const secret_key *sk`，构造消息相关多项式后调用 `sampler(sk, ...)`。采样器直接读取四组基底 FFT、四组 `beta` 与两组 `sigma`。这里的多项式结果写入签名过程的工作对象；所查代码没有把这些私钥字段作为运算结果参数。`sign` 没有重新调用 `keygen_full`，也没有从四组整数字段重新展开私钥。出处：[`sign.c` 第 53–137 行](https://github.com/mti/antrag/blob/aeab8d4d914647ba1ccf81fb41e98ecd0bd2f6b8/sign.c#L53-L137)、[`poly.c` 第 38–75 行](https://github.com/mti/antrag/blob/aeab8d4d914647ba1ccf81fb41e98ecd0bd2f6b8/poly.c#L38-L75)。

因此，需要分别记录两件事：

- 四组整数字段属于原始完整私钥对象，完整生成过程写入了它们。
- 所查正常签名运算使用预先建立的浮点字段，不要求再次直接读取这四组整数。

“签名不直接读取”本身既不能证明整数已经清除，也不能证明其编译后物理表示一定保留。`const` 是接口及源码使用关系的一部分，不能单独作为物理内存行为的证明。

`verify` 的参数是消息、公钥与签名，运算使用 `pk->h` 和签名数据；它没有接收 `secret_key`，也没有读取 `f,g,F,G`。出处：[`sign.c` 第 140–157 行](https://github.com/mti/antrag/blob/aeab8d4d914647ba1ccf81fb41e98ecd0bd2f6b8/sign.c#L140-L157)。

## 5. 原始 `main` 中的对象生命周期

`main` 声明的 `secret_key sk` 是函数块内的自动存储期对象。它的源程序生命周期覆盖后续测试代码；这一事实不指定编译后的栈位置、地址关系或物理内存位置。具体流程如下。

| 阶段 | 源码位置 | 对象状态与可支持的判断 |
|---|---|---|
| 声明 `sk` | `main.c` 第 89 行 | 尚未初始化，不能把未初始化字段当作密钥 |
| 首次 `keygen_full` 返回 | 第 95–97 行 | 完整生成当前密钥和公钥 |
| 正确性签名验签循环 | 第 99–107 行 | 对同一完整 `sk` 反复签名，并核对验签结果 |
| 单独 `keygen_fg` 测速 | 第 109–126 行 | 反复更新部分私钥字段，不再保证整个对象的所有字段属于同一把当前密钥 |
| 完整生成次数及耗时测试 | 第 128–173 行 | 每次 `keygen_full` 正常返回后重新得到完整对象 |
| 签名及验签耗时测试 | 第 175–235 行 | 复用最后一次完整生成的对象；验签测速循环未累计正确性判定 |
| `main` 返回 | 第 238 行 | 自动对象的源程序生命周期结束；不由此推断之后的物理残留 |

固定源码：[首次生成与正确性循环](https://github.com/mti/antrag/blob/aeab8d4d914647ba1ccf81fb41e98ecd0bd2f6b8/main.c#L85-L107)、[部分及完整生成测试](https://github.com/mti/antrag/blob/aeab8d4d914647ba1ccf81fb41e98ecd0bd2f6b8/main.c#L109-L173)、[后续测速与返回](https://github.com/mti/antrag/blob/aeab8d4d914647ba1ccf81fb41e98ecd0bd2f6b8/main.c#L175-L238)。

所查 `keygen_full` 返回路径、首次正常签名循环和签名函数没有显式清除四组整数字段。按源程序的对象语义，完整生成后到下一次修改前，整数与浮点字段属于同一个有效对象。后续的部分生成循环会改变这个语义状态，应在记录中明确区分。

本文件另外定义了 `speed` 和 `speed_keygen` 辅助函数，但所查 `main` 直接实现自己的测试循环，没有调用这两个辅助函数。调用流程不能仅凭函数名称列表拼接。

### 基线结果的解释规则

- `SIGNVERIF_TESTS` 为 `10000`，首次正确性循环使用同一把新生成的密钥。即使得到 `10000/10000`，也不能称为“一万把独立密钥通过”。
- `KEYGEN_TESTS` 为 `1000`，用于后面的生成统计及测速。
- 原版程序在正确性计数不足时打印 `ERROR!`，但末尾仍返回 `0`。基线判定必须同时检查正确性输出、错误标记和进程状态。
- 原版测速输出可保留用于确认程序完整运行，但本轮不把单次环境中的测速结果视为跨平台性能结论。

宏和错误输出见 [`main.c` 第 99–109 行](https://github.com/mti/antrag/blob/aeab8d4d914647ba1ccf81fb41e98ecd0bd2f6b8/main.c#L99-L109)；无条件正常返回见 [第 238 行](https://github.com/mti/antrag/blob/aeab8d4d914647ba1ccf81fb41e98ecd0bd2f6b8/main.c#L238)。

## 6. 本轮结论与证据边界

**静态源码确认：** 固定版本的 Antrag-512 将四组整数基底与十四组浮点预计算字段声明在同一个完整私钥结构中。`keygen_full` 完成这些字段的生成与展开；原始程序随后将同一对象传入正常签名流程。签名采样器直接读取其中十组浮点字段，所查路径没有在展开后显式清除四组整数。

**由功能基线另行确认：** 指定环境下是否成功构建原版程序、其签名验签正确性计数是否通过、实际编译选项及产物身份。本文不以静态阅读代替运行结果。

**本轮尚未验证：** 编译优化后各字段的实际驻留状态、具体 ABI 布局与物理映射、断电后的保持与损坏情况、从未知读回数据中识别完整对象的能力。因此，这份审计可以支持“该实现确实采用整数与浮点共存的源程序对象”这一实现前提，不能单独证明物理条件下能取得完整的带噪私钥对象。

后续研究若需要检验同一次正常签名中的对象状态，应以完整生成结束后的正常调用流程为对象，并保持这些证据层次分开记录。
