# Mitaka / Falcon 整数存储与 FFT 共存核验 v2

核验日期：2026-12-08。对象为 Falcon-impl-20211101 官方参考实现，以及 espitau/Mitaka-EC22 提交 `7429ff97fe8054fc2289acbe497104f82c1790ab`。本报告继续核验此前 v1 使用的实现，没有将结论外推到所有 Falcon/FN-DSA 或 Mitaka 实现。

## 结论

Falcon 确实有独立于 FFT 的整数系数存储。最稳定的研究输入是调用方保留的编码私钥，其中直接编码 f、g、F；展开与动态签名的工作区还会出现 int8 格式的 f、g、F、G。整数与 FFT 能否同时取得，取决于被观测进程是否保留编码私钥，或快照是否落在工作区尚未复用的时间点。

Mitaka 所核验的配套 C 程序也确实有独立整数域存储：四个全局 double 数组保存的是原始整数系数，FFT 在 secret_key 内的副本上计算，原数组仍保留。这一事实在原程序的 ELF .data 段与实际运行中均已确认。但是这些是公开写入源码的测试密钥，不能直接作为真实部署中未知私钥可获得性的证据。

本轮确认的是 Linux 软件中的驻留字节、字段关系和寿命。读取已知地址的进程内存不等于完成物理冷启动采集；没有测量断电保持时间、DRAM 翻转率、地址定位成功率或真实设备的攻击恢复率。

## 1. Falcon 的两个整数来源

### 1.1 编码私钥

格式是 `header || enc(f) || enc(g) || enc(F)`。它没有加密这些系数，也不是仅保存一个需要重新执行 keygen 的种子。每个系数使用定宽补码位字段，按高位在前连续打包；G 不在该编码中，解码时由 complete_private 补全。

| 字段，字节偏移从 0 起算 | Falcon-512 | Falcon-1024 |
|---|---:|---:|
| 头部 | 0 | 0 |
| f | 1–384，384 B | 1–640，640 B |
| g | 385–768，384 B | 641–1280，640 B |
| F | 769–1280，512 B | 1281–2304，1024 B |
| 整份编码私钥 | 1281 B | 2305 B |
| f、g 每系数位数 | 6 | 5 |
| f、g 合法系数范围 | −31 到 31 | −15 到 15 |

只要编码私钥仍驻留于所取得的内存区域，就能从其固定字段提取带噪整数观测。应直接取原始受损位串来计算候选似然；不能依赖原版严格解码器先成功返回，因为它会拒绝被噪声翻成保留码字的字段。定宽字段的边界不因普通数据位翻转而变化；这里假设参数与字段位置已知。

来源：官方 [falcon.c](https://falcon-sign.info/impl/falcon.c.html)，keygen 的编码与 expand 的解码；[codec.c](https://falcon-sign.info/impl/codec.c.html)，trim_i8_encode、trim_i8_decode、max_fg_bits；[falcon.h](https://falcon-sign.info/impl/falcon.h.html)，FALCON_PRIVKEY_SIZE。

### 1.2 展开与动态签名的工作区

falcon_expand_privkey 在工作区前部布置四个 int8 数组：

| 工作区字节范围 | 内容 |
|---|---|
| [0,n) | f |
| [n,2n) | g |
| [2n,3n) | F |
| [3n,4n) | G |

其余展开工作使用 4n 字节之后的区域。函数返回前不擦除这四个数组。falcon_sign_dyn_finish 使用相同的前部排列，动态签名返回时也保留这些整数。

扩展密钥中的四个 FFT 块顺序是

\[
(\widehat g,-\widehat f,\widehat G,-\widehat F).
\]

随后是 LDL 树。扩展对象本身没有上述 int8 数组。

来源：官方 [falcon.c](https://falcon-sign.info/impl/falcon.c.html)，源码行 329–454、501–580；[sign.c](https://falcon-sign.info/impl/sign.c.html)，源码行 198–277。

### 1.3 本轮实际运行结果

重新编译原数值代码，Falcon-512 与 Falcon-1024 各生成 3 把不同密钥。观察程序调用原公开 API，并在调用返回后检查字节。另行解码的比较数组只用于验证，不作为额外的攻击输入。

| 检查 | 结果 |
|---|---|
| 展开返回后，tmp 前 4n 字节等于完整 f、g、F、G | 6/6 |
| 从整数重新计算的四个 FFT 块与扩展密钥逐字节一致 | 6/6 |
| 树签名后，调用方保留的编码私钥与扩展对象均未改变 | 6/6 |
| 树签名复用展开工作区后，前 4n 字节仍完整保存四个整数数组 | 0/6 |
| 动态签名返回后，工作区前 4n 字节再次等于完整整数数组 | 6/6 |
| 清除编码私钥与工作区后，仅依赖扩展对象仍能树签名并验签 | 6/6 |
| 对所观察缓冲区读取 /proc/self/mem，结果与原地址字节一致 | 6/6 |

树签名复用工作区后，512 维三次检查仅分别有 57、67、61 个字节仍恰好等于原来的 2048 字节整数区；1024 维分别为 173、191、163 / 4096。这些相等可能只是碰巧相等，不能当作仍保留的可靠整数观测。

因此，不能把“展开刚返回时有 int8 残留”写成“长期签名时始终有 int8 残留”。编码私钥与扩展对象共存是可明确配置的研究场景，但仅保留扩展对象也完全能执行签名，不能假定所有应用都保留前者。动态签名检查只证明返回时的整数区；本轮没有把其复用后的其余工作区认定为一份完整独立 FFT 缓存。

## 2. Mitaka 的独立整数数组

作者配套 C 程序的 precomp.c 定义了 `precomp_b10`、`precomp_b11`、`precomp_b20`、`precomp_b21` 四个全局 `double[MITAKA_D]`。它们的值为精确整数，并且不位于 secret_key 结构体内。

在本实现的基底约定下，可定义

\[
f=\mathrm{precomp\_b10},\quad g=\mathrm{precomp\_b11},\quad
F=\mathrm{precomp\_b20},\quad G=\mathrm{precomp\_b21}.
\]

本轮在两个参数分支均直接验证

\[
hf\equiv g\pmod{12289},\qquad fG-gF=12289
\quad\text{于 }\mathbb Z[x]/(x^n+1).
\]

load_B 复制这些数组到 sk 的四个 b 字段；precomp 随后只对 sk 内副本做 FFT 并计算 GSO、beta、sigma。原全局数组保持为整数系数。第一行 GSO 还与第一行 FFT 基底逐字节相同，位于不同字段地址。

| 项目 | n=512 | n=1024 |
|---|---:|---:|
| f、g 的独立 binary64 存储 | 8192 B | 16384 B |
| 四个整数域全局数组总量 | 16384 B | 32768 B |
| secret_key 的 14 个浮点多项式 | 57344 B | 114688 B |

本轮验证：

1. 以原 main.c 和原 Makefile 的编译参数构建可执行程序，未链接观察代码。两个维数均在符号表中找到四个 D 类符号，大小各为 8n 字节，证明它们在初始化数据段中。
2. 独立观察程序调用原 precomp 与 sign 函数。四个全局数组在展开及三次签名之后的 SHA-256 均未改变；三次签名全部通过原 verify。
3. 将全局整数重新做 FFT，四个输出块均与 sk 相应字段逐字节一致；两份第一行 GSO/FFT 也逐字节一致。
4. 从这些数组及扩展对象的已知地址读取进程内存，字节与对象内容相同。

原始 main 可执行程序仅编译和检查 ELF，没有执行其完整性能测试。实际三次签名由调用原函数的观察程序完成。512 分支仅将构建副本中 MITAKA_D 从默认 1024 改为 512，使用上游已有的条件分支。

来源：[precomp.c](https://github.com/espitau/Mitaka-EC22/blob/7429ff97fe8054fc2289acbe497104f82c1790ab/mitaka_c/precomp.c)，数组定义在 7–28 行，load_B 在 40–47 行，precomp 在 152–159 行；[poly.h](https://github.com/espitau/Mitaka-EC22/blob/7429ff97fe8054fc2289acbe497104f82c1790ab/mitaka_c/poly.h)；[main.c](https://github.com/espitau/Mitaka-EC22/blob/7429ff97fe8054fc2289acbe497104f82c1790ab/mitaka_c/main.c)。

### 必须保留的研究边界

这些系数公开写在源码与可执行文件中。恢复它们本身没有未知私钥攻击的意义；当前证据支持的是存储形式和联合推断机制的验证。不能据此声称所有 Mitaka 实现都同时保留未知私钥的整数与 FFT。

若后续采用新生成的 Mitaka 密钥，应在真实加载/展开流程中核验输入系数缓冲区是否自然保留。仅加载扩展密钥、或在 FFT 前后原地覆盖并清除输入的程序，不自动具有本报告的整数观测。不能为了恢复实验额外保存一份干净整数数组，再将它称为上游实现已有的泄漏。

## 3. 对联合推断算法的直接含义

整数域描述的是系数本身，机器表示可以不同。对候选整数 a，整数端观测项统一为

\[
\ell_i(a)=\log P\bigl(\widetilde b_i\mid\operatorname{enc}(a)\bigr).
\]

| 来源 | enc(a) |
|---|---|
| Antrag 的 int8 系数数组 | 8 位补码 |
| Falcon-512 的编码私钥 | 6 位补码字段 |
| Falcon-1024 的编码私钥 | 5 位补码字段 |
| Falcon 的解码工作区 | 8 位补码 |
| 此 Mitaka 配套程序的系数数组 | 整数 a 的 IEEE 754 binary64 编码 |

然后与各实现实际保存的 FFT 位串、相应 FFT 排列和公钥关系联合。应对原始物理位串建模；不能先把 double 转成 int8 后再加噪，也不能把受损 FFT 的逆变换结果当作另一份独立的整数观测。若信道不对称，Falcon 的负 FFT 字段应保持其实际存储符号来计算似然。

本轮只核验观测来源，不新增恢复率结论，也不据此选择三种方案中的论文主结果。

## 4. 复现与证据

复现包包含原源码副本、来源清单、audit_storage.py、inspect_original_executables.py、results.json、original_executable_results.json 与编译命令。环境为 Linux、GCC 14.2、Python 3、NumPy 2.3.5；Falcon 本轮运行采用原生 binary64 标量模式。

执行：

```bash
python3 audit_storage.py
python3 inspect_original_executables.py
```

此前 Mitaka 源码副本将 CRLF 规范化为 LF 并添加末尾换行。本轮按来源清单恢复换行后，29 个文件均与记录的 Git blob SHA-1 完全一致；precomp.c 另从 GitHub 固定提交重新获取并核对。恢复记录在 source_line_ending_restoration.json。Falcon 来源压缩包标识仍为此前记录的 `Falcon-impl-20211101.zip`，SHA-256 为 `d9f982bd825b9903b57b686d6d26018dac173a1dff09f224cc39302f9d85a595`；本轮另核对官网公开的相关源码路径。
