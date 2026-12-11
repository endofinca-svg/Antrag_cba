# ANT-RAG-512 实现、表示与真实数据核验

审计日期：2026-12-02。本文所述实现固定为官方论文配套仓库
<https://github.com/mti/antrag>，提交
`aeab8d4d914647ba1ccf81fb41e98ecd0bd2f6b8`。
论文为 Espitau–Nguyen–Sun–Tibouchi–Wallet，*Antrag: Annular NTRU Trapdoor Generation*，ASIACRYPT 2023，ePrint 2023/1335：
<https://eprint.iacr.org/2023/1335>。
另有作者的 `mti/antrag_opt` 实现，但本次实验没有混用其数据布局或参数。

## 1. 必须修正的前提

1. **整数秘密和浮点缓存同时存在。** `poly.h:12–31` 的 `secret_key` 包含四组 `int8_t[512]`，之后是十四组 `fpr[512]`；`fpr.h:47` 的定义是 `struct { double v; }`。因此不能把“把整数 f,g 转成 double 后翻转”称为本实现的真实驻留镜像。
2. **环带生成并非完全没有拒绝。** `keygen.c:161–167` 先使用较窄的环带；`192–196` 逆 FFT 并在奇数和陪集中取整；`203–217` 对取整后的所有独立嵌入检查目标环带，失败则重采样。`229–234` 还可能因公钥不可计算或 NTRU 求解失败重采样。与旧方法的区别是候选生成分布及检查目标，不能写成“不再进行拒绝”。
3. **只有 256 个独立复嵌入对。** 实系数导致另一半由共轭决定，不能把 512 个能量不等式当成 512 条互相独立的信息。
4. **最终整数密钥满足宽环带；初始窄环带不是最终秘密的硬约束。** 若剪枝错误使用初始窄环带，会删除合法目标。
5. **浮点指数位没有天然更低的翻转率。** 独立位信道若按 1→0 和 0→1 区分，其位置类别不会自动使指数更可靠；必须由观测和候选后验量化，不能预设加性小误差。

## 2. 参数和环带

`param.h:4–23` 固定
\[
n=512,\quad q=12289,\quad\alpha=1.15,\quad\xi=\tfrac13.
\]
令 \(a=\alpha^{-1}\)，初始半径因子为
\[
a_-=(\alpha+a)/2-\xi(\alpha-a)/2,\qquad
a_+=(\alpha+a)/2+\xi(\alpha-a)/2.
\]
每个独立嵌入采样 \(\rho^2\sim U[qa_-^2,qa_+^2]\)，
\(\theta\sim U[0,\pi/2]\)，独立相位 \(\omega,\omega'\sim U[0,2\pi]\)，设
\[
\widehat f=\rho\cos\theta\,e^{i\omega},\qquad
\widehat g=\rho\sin\theta\,e^{i\omega'}.
\]
这对应幅度平面的均匀四分之一环带，不能误称为四维复数对的 Lebesgue 均匀分布。
随后执行逆 FFT、`decode_odd` 和最终检查
\[
L=\frac{q}{\alpha^2}=9292.24952741021
\le |\widehat f_i|^2+|\widehat g_i|^2
\le \alpha^2q=16252.2025=U.
\]
`decode_odd` 先逐系数最近整数取整；若系数和为偶数，则将距离整数最远的位置改向另一侧取整，保证 f 和 g 的系数和均为奇数。这提供两条可用的模 2 校验，但不构成实数线性等式 hint。

## 3. 内存布局

本次 GCC/Linux x86-64 下实测 `sizeof(secret_key)=59392`，与以下布局相符。

|字段|偏移 B|长度 B|表示|
|---|---:|---:|---|
|f|0|512|int8|
|g|512|512|int8|
|F|1024|512|int8|
|G|1536|512|int8|
|b10,b11,b20,b21|2048,6144,10240,14336|各4096|FFT(f),FFT(g),FFT(F),FFT(G)|
|GSO_b10,GSO_b11,GSO_b20,GSO_b21|18432,22528,26624,30720|各4096|Gram–Schmidt 行|
|beta10,beta11,beta20,beta21|34816,38912,43008,47104|各4096|共轭归一化 GSO 行|
|sigma1,sigma2|51200,55296|各4096|频域采样宽度；后半为零|

每组 `fpr[512]` 是 512 个 IEEE-754 binary64，存 256 个复数的实部和虚部。`poly.h` 的 GSO 字段尾注不够准确；实际归一化在 beta 字段中，GSO 第一行仍是原基第一行。`sign.c` 的采样器直接读取 b、beta、sigma 共十组数组，不从四组整数重新展开，也不使用 Falcon LDL 树。

## 4. 可利用的精确/近似关系

以下每式在一个复嵌入上成立，令 \(s=|\widehat f|^2+|\widehat g|^2\)，整数行列式为 \(fG-gF=q\)。

\[
\begin{aligned}
\mathrm{GSO}_{10}&=\widehat f,&\mathrm{GSO}_{11}&=\widehat g,\\
\mathrm{GSO}_{20}&=-q\overline{\widehat g}/s,&
\mathrm{GSO}_{21}&=q\overline{\widehat f}/s,\\
\beta_{10}&=\overline{\widehat f}/s,&\beta_{11}&=\overline{\widehat g}/s,\\
\beta_{20}&=-\widehat g/q,&\beta_{21}&=\widehat f/q.
\end{aligned}
\]

前两项在源码中通过逐元素复制赋值，故原始内存中 **b10 与 GSO_b10、b11 与 GSO_b11 是逐位相同的重复副本**；其余数学等式实际只在浮点误差范围内相等，不能直接逐位 OR 不同编码来恢复。

记 \(r^2=1.7424\)，全局 \(\sigma^2=r^2\alpha^2q\)。采样宽度缓存给出
\[
\sigma_1(i)^2=r^2(\alpha^2q/s_i-1),\qquad
\sigma_2(i)^2=r^2(\alpha^2s_i/q-1).
\]
因此单个未损伤的宽度值可反推出 s_i，两个含噪宽度则可以通过各自位似然和同一个 s_i 联合判定。不过这属于对能量的实数约束，不会自动给出一个整数系数的 exact hint。

## 5. FFT 排列：源码注释和实际执行不同

`fft.c:145–166` 中关于仅保留 j<256 和 `rev(j)/2` 的注释与本次执行输出不吻合。直接 DFT 验证表明，实际复数槽 k∈{0,…,255} 对应
\[
j_k=\operatorname{bitrev}_9(k),\quad
\zeta_k=\exp\{i\pi(2j_k+1)/512\}.
\]
这些 j_k 是全部偶数，序列开始为 0,256,128,384,64,320,…；共轭位置是 511−j_k。实部存槽 k，虚部存槽 k+256。
`src/verify_keys.py` 用独立直接求值矩阵验证了四个多项式，最大绝对误差 f/g < 4.1×10⁻¹¹，F/G < 3.8×10⁻¹⁰。数据解析必须使用实测并验证的排列，不能只照抄注释。

## 6. 数据生成和核验

执行
```bash
python src/generate_keys.py --count 240
OPENBLAS_NUM_THREADS=1 python src/verify_keys.py
```
生成器不改动上游密钥生成算法。C 包装器仅将上游 `prng` 初始化为 SHAKE256(UTF8(seed) || uint32_le(index))。固定公开 seed 为 `antrag-coldboot-20261202-v1`。每个 key 的 RNG 单独初始化，因此数量变化不会改变前缀数据。

产物：`data/keys.npz`、`data/keys.bin`、`data/keys.metadata.json`、`data/verification.json`。NPZ 包含四个整数数组、公钥 h、十四组真实缓存以及参数。原始记录排列是 59392 B secret_key，之后 1024 B uint16 h，再后 4 B int32 trials。建议索引 0–99 训练、100–199 测试、200–239 保留验证；不得使用测试标签修正 hint 选择。

240 把密钥全部通过独立验证：

|检查|通过数|
|---|---:|
|整数精确关系 fG−gF=q|240/240|
|公钥关系 hf=g mod q|240/240|
|所有最终嵌入满足环带|240/240|
|f 与 g 系数和均奇数|240/240|
|两组 FFT/GSO 重复副本逐位一致|240/240|
|所有浮点缓存有限|240/240|

实际 s 范围为 [9292.7951192961,16247.019030288262]。f,g 的最大绝对系数为 17；合并经验方差约 12.334181。生成 trials 均值 2.791667、最大 15，这再次直接否定“完全无拒绝”的表述。

这些是密钥生成与表示核验，不是攻击成功率。冷启动恢复成功率必须由恢复算法在只访问损坏字节和公钥的前提下单独统计。

`vendor/SOURCE_VERSION.json` 保存上游提交号和源文件 SHA-256；压缩包即使不包含 `.git` 目录，也能重新生成并核验同一份源码。本次字节级复现针对记录的 Linux x86-64 / GCC 环境；由于涉及 libm 和浮点运算，不宣称任意平台上逐位生成相同样本。随包保留的 NPZ 是本次结果的固定输入。

## 7. 从恢复 f,g 到可签名密钥

`src/rebuild_basis.c` 仅输入 f,g，调用官方 `solve_NTRU` 重新求解 F,G，随后重新执行 FFT、GSO、beta、sigma 展开并签署一条消息，再调用官方验证器。没有输入原始 F,G 或缓存。驱动 `src/rebuild_basis.py` 在测试索引 100–199 上执行并输出 `data/rebuild_verification.json`。

这是条件于精确 f,g 已恢复的完整密钥重建验证，不能与从噪声独立恢复的比例混为一谈。重新得到的合法 F,G 一般只需满足签名质量要求而非必须逐字节等于原对象；此处同时核验原始字节相等性，报告实际结果。

本次结果：100/100 精确满足 NTRU 恒等式，100/100 重新生成相同公钥，100/100 的 F,G 与原样本相同，100/100 的十四组浮点缓存逐位相同，100/100 的新签名通过官方验证器。

后续还生成了100把独立确认密钥，公开种子 `antrag-confirm-20261202-v1`，存于 `data/confirm_keys.npz`。`data/confirm_verification.json` 记录其100/100通过相同整数、环带和缓存关系检查。

`src/rebuild_recovered.py` 进一步直接读取实际解码器候选，经公钥、int8范围和环带检查后，将候选 f,g 交给同一重建器。该步骤不以原始 f,g 代替解码输出；真值仅用于重建后评分。逐方法、信道和密钥的结果见 `results/recovered_signing_verification.json`。计数包含同一密钥在不同方法或信道下的多个成功实例，不能解释成独立密钥数量。

## 8. 引用位置

- 官方 README：<https://github.com/mti/antrag/blob/aeab8d4d914647ba1ccf81fb41e98ecd0bd2f6b8/README.md>
- 参数：<https://github.com/mti/antrag/blob/aeab8d4d914647ba1ccf81fb41e98ecd0bd2f6b8/param.h>
- 密钥生成及展开：<https://github.com/mti/antrag/blob/aeab8d4d914647ba1ccf81fb41e98ecd0bd2f6b8/keygen.c>
- 布局：<https://github.com/mti/antrag/blob/aeab8d4d914647ba1ccf81fb41e98ecd0bd2f6b8/poly.h>
- FFT：<https://github.com/mti/antrag/blob/aeab8d4d914647ba1ccf81fb41e98ecd0bd2f6b8/fft.c>
- 签名：<https://github.com/mti/antrag/blob/aeab8d4d914647ba1ccf81fb41e98ecd0bd2f6b8/sign.c>

上游源码的许可证通知保留在 vendor 目录；本包的复现实验改动位于 src，不覆盖上游源码。
