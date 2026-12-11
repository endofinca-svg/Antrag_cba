# 真实 Antrag-512 密钥生成记录

本目录保存120把由原始 `keygen_full` 生成的完整密钥。参数为 n=512、q=12289、alpha=1.15、xi=1/3。前20把用于七档噪声测试，后100把用于独立的双向10%扩大测试。

`source/` 来自 mti/antrag 原始源码，所有文件原样复制。父进程独立核对了 `keygen.c`、`param.h`、`falcon_keygen.c`、`fft.c` 的 GitHub blob SHA。计算仍执行完整 `keygen_full` 中的频谱拒绝、公钥可逆性检查、NTRU求解及其失败后的重新采样。

## 随机数初始化

每把密钥有独立的48字节操作系统随机种子。种子在首次生成时保存到 `seed_material.npy`，形状为(120,48)，也保存在 `real_keys.npz` 的 `seeds` 字段。

`adapter.c` 将每把种子注入原SHAKE，调用原 `prng_init` 初始化原全局PRNG，随后调用原 `keygen_full`。原 `randombytes.c` 和采样算法未修改。原实现基于时钟的 `seed_rng` 没有被调用，种子初始化由实验适配器接管，便于独立抽样与重现。

## 复现固定数据

在保存的本目录中运行

```bash
python3 build.py
python3 generate.py --keys 120 --reuse-seeds
```

`--reuse-seeds` 要求已有种子文件，全程不产生新种子。若种子文件已存在但未传入该参数，程序直接拒绝运行。若传入该参数但种子文件不存在，也直接拒绝运行。种子数量和 `--keys` 不一致同样报错。

在全新且没有种子文件的另一个目录中，首次生成才使用

```bash
python3 generate.py --keys 120
```

`generation_metadata.json` 包含本次种子文件和数据文件的 SHA-256、所有原始源码 SHA-256、编译命令、编译器版本、统计及验证结果。复现应使用同一浮点环境和编译配置。

## 数据布局

- `coefficients` 的形状为(120,4,512)，依次是 f、g、F、G，类型int8。
- `caches` 的形状为(120,14,512)，类型float64。顺序为 b10、b11、b20、b21、GSO_b10、GSO_b11、GSO_b20、GSO_b21、beta10、beta11、beta20、beta21、sigma1、sigma2。
- `public_hint` 是120个公钥的模q整数系数，类型uint16。
- `public_fft` 是实际公钥FFT缓存。
- `trials` 是 `keygen_full` 返回的 f,g 采样尝试总数。
- 另有 `f`、`g`、`F`、`G`、`b10`、`b11` 快捷字段，以及 `cache_names`。

这些缓存直接从 `keygen_full` 返回后的实际结构体导出。

## 验证

120把密钥全部通过以下检查。

- 用精确int64负循环卷积验证 fG−gF=q。
- 用精确int64负循环卷积验证 hf≡g mod q。
- 用同一共享库重新FFT四个整数多项式，与实际 b10、b11、b20、b21 逐uint64相等。
- GSO_b10/GSO_b11 与 b10/b11 逐uint64相等。
- f 和 g 各自系数和为奇数。
- 导出的全部浮点缓存均有限。
- 每个频点的 |f|²+|g|² 均在 [q/alpha²,q alpha²] 范围内。

`libantrag_full.so` 同时导出原 `falcon_inner_FFT` 与 `falcon_inner_iFFT`，签名为 `(double*, unsigned logn)` 对应当前 native-fpr布局，供后续解码统一使用同一变换。
