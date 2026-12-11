# Antrag / Mitaka / Falcon：三方案冷启动位翻转仿真复现包 v1

整理日期：2026-12-08。主实验均为 n=512、q=12289，使用自行生成的测试密钥。

本次新增 Falcon 的 100 把独立密钥、300 次恢复。Antrag 与 Mitaka 主表来自此前已完成的 100 把实验，保留原始逐例输出；本次重新汇总并独立核对四个多项式及公钥关系。此前消融、压力测试、演示、旧算法失败记录和源码审计保存在 `historical/` 与 `storage_audit/`。

## 上游源码与签名验签

| 方案 | 完整源码快照 | 上游版本 |
|---|---|---|
| Antrag-512 | `antrag_512/key_generation/source/` | [mti/antrag @ aeab8d4](https://github.com/mti/antrag/tree/aeab8d4d914647ba1ccf81fb41e98ecd0bd2f6b8) |
| Mitaka-512 | `mitaka_512/vendor/mitaka/` | [espitau/Mitaka-EC22 @ 7429ff9](https://github.com/espitau/Mitaka-EC22/tree/7429ff97fe8054fc2289acbe497104f82c1790ab) |
| Falcon-512 | `falcon_512/vendor/falcon/` | [官方参考实现 20211101](https://falcon-sign.info/Falcon-impl-20211101.zip) |

在仓库根目录执行以下命令。三种方案各生成一把新测试密钥，签名一次，检查原消息验签通过以及改动一个字节后验签拒绝。每个方案通过时打印 `PASS`。

```bash
python3 smoke_sign_verify.py
```

需要 Python 3 和 C 编译器 `cc`。Mitaka 还需要 SageMath，可使用 PATH 中的 `sage`、第 4 节的 Sage 环境，或通过 `--sage-python /path/to/bin/python` 指定已安装 SageMath 的 Python。脚本在临时目录中生成密钥和编译产物，并在 Mitaka 的临时构建中启用 512 参数。使用 `--scheme antrag`、`--scheme mitaka` 或 `--scheme falcon` 可单独运行。

## 1. 主结果

方向定义为 p01 = P(读回1 | 原始0)，p10 = P(读回0 | 原始1)。固定 p01=0.001，三档 p10=0.01、0.05、0.10。每把密钥每档一个噪声实例，同一密钥跨档复用底层均匀随机数。

| 方案 | p10=1% | p10=5% | p10=10% | 每档独立密钥数 |
|---|---:|---:|---:|---:|
| Antrag-512 | 100/100 | 100/100 | 100/100 | 100 |
| Mitaka-512，原 Sage 生成 | 100/100 | 100/100 | 100/100 | 100 |
| Falcon-512，本轮新增 | 100/100 | 100/100 | 100/100 | 100 |

表中成功要求 **f,g,F,G 的 2048 个整数系数逐项相同**。主实验中重建的全部扩展浮点缓存也逐字节相同，签名—验签及两项负向检查全部通过，错误接受为0。汇总有900个case，来自300把不同方案的测试密钥；三档并非独立的900把密钥。每格100/100的双侧95% Clopper–Pearson区间为[96.38%,100%]。

Antrag 总表采用“原整数+FFT候选＋公钥补全”分支，完整结构分支结果同为100/100，保留在其原始数据中。Mitaka、Falcon 主表均采用整数+主FFT观测，不额外使用GSO副本或LDL树似然。

## 2. 先读哪些文件

| 路径 | 内容 |
|---|---|
| `tables/main_summary.csv` | 三方案、三档的9行汇总 |
| `tables/main_900_cases.csv` | 统一列名的900条逐例结果 |
| `falcon_512/Falcon512_100_results.md` | 本次Falcon生成、恢复、验证与计时报告 |
| `falcon_512/per_case.csv` | Falcon 300条完整逐例记录 |
| `antrag_512/antrag_structure_three_rates.md` | Antrag原报告，含消融与压力测试 |
| `mitaka_512/Mitaka512_Sage100_results_v1.md` | Mitaka原Sage 100把报告 |
| `EXPERIMENT_INDEX.md` | 所有主实验、历史试验及其用途 |
| `figures/` | 新汇总图，均含PNG、PDF、SVG |
| `portability_additions.json` | 为旧演示补齐的源码依赖及来源哈希 |
| `validation/` | 本次种子重放、换目录复跑、源文件一致性核验记录 |
| `MANIFEST.sha256.json` | 全包文件SHA-256清单 |

三个主方案各自保存源码、构建脚本、生成种子、原始测试密钥、噪声模型、观测/可重生观测、候选、恢复输出与评价。真值仅用于生成数据和事后评价。Falcon/Mitaka恢复入口明确拒绝读取真值及噪声种子目录。Antrag的解码函数只接收噪声、公钥和模型参数，另附隔离复跑与提前停止演示。

## 3. 安装与只读检查

使用Linux、C编译器及Python 3.12。Falcon的新运行使用NumPy 2.3.5、SciPy 1.17.0、threadpoolctl 3.6.0；原始版本与编译参数均随各方案记录。

```bash
python -m pip install -r requirements.txt
python check_bundle.py
python aggregate.py
```

`check_bundle.py`读取哈希清单并重新比较900例四整数输出，同时用精确int64负循环卷积验证 fG−gF=q、hf≡g、hF≡G。`aggregate.py`从逐例记录重建CSV与四组图。重新绘图的PDF元数据可能随Matplotlib版本或生成日期变化，哈希检查应先于任何文件再生成。

## 4. 从观测重新恢复

以下命令会把方案复制到指定的新目录，重新编译，再恢复；原始结果不被覆盖。输出目录必须事先不存在。每个运行目录最后生成 `replay_comparison.json`，逐例比较恢复输出与本包记录，计时不要求相同。

```bash
# 小规模检查：各取1把密钥，三档都跑
python reproduce.py --scheme falcon --smoke --workers 1 --output /tmp/ntru_falcon_smoke
python reproduce.py --scheme antrag --smoke --workers 1 --output /tmp/ntru_antrag_smoke

# 100把 × 三档完整复跑
python reproduce.py --scheme falcon --workers 4 --output /tmp/ntru_falcon_full
python reproduce.py --scheme antrag --workers 4 --output /tmp/ntru_antrag_full
```

Antrag的原主脚本同时跑六种方法，完整复跑明显慢于Falcon的提前停止流程。不能把它的整批消融耗时与Falcon单路径耗时直接作速度排名。

Mitaka需要额外安装Sage。按 `mitaka_512/README.md` 把micromamba放入 `mitaka_512/runtime/bin/micromamba`，并创建 `runtime/sage` 环境（Sage 10.10、Python 3.12、Sage环境NumPy 2.5.5）。然后执行：

```bash
python reproduce.py --scheme mitaka --smoke --workers 1 --output /tmp/ntru_mitaka_smoke
python reproduce.py --scheme mitaka --workers 4 --output /tmp/ntru_mitaka_full
```

已有独立环境时，可加 `--sage-runtime /absolute/path/to/runtime`。该路径须含 `bin/micromamba` 和 `sage/`。Sage只服务于原作者keygen/computeFG，EC恢复仍由普通Python运行。包内包含全部研究源码与数据，不打包编译器、Python或数GB的Sage安装目录。

## 5. 连密钥也从种子重新生成

在第4节命令后加 `--regenerate-keys`。它在新的运行目录中重放已保存的随机种子：Falcon生成100把；Mitaka用原Sage生成100把，并逐把转换为作者C数组；Antrag重生原120把基础数据，取编号20–119的100把。参数和样本选择不改变。

例如：

```bash
python reproduce.py --scheme falcon --regenerate-keys --workers 4 --output /tmp/ntru_falcon_from_seeds
python reproduce.py --scheme mitaka --regenerate-keys --workers 4 --output /tmp/ntru_mitaka_from_seeds
python reproduce.py --scheme antrag --regenerate-keys --workers 4 --output /tmp/ntru_antrag_from_seeds
```

## 6. 实际存储与算法接口

| 方案 | 整数观测 | FFT观测 | 完整基底重建 |
|---|---|---|---|
| Antrag-512 | 同一59392字节对象中的int8 f,g | 实际b10、b11 | 原native NTRU求解器 |
| Mitaka-512 | C全局数组中以double编码的整数f,g | 原precomp产生的b10、b11 | 作者Sage computeFG |
| Falcon-512 | 1281字节编码私钥中的6位f,g字段 | 扩展对象内−FFT(f)、FFT(g) | 原native NTRU求解器 |

Falcon的整数密钥和扩展密钥是两份对象；本实验假定两者保留、位置已知，公钥完整。展开时临时int8 f,g,F,G可观察到，但签名可能覆盖临时区；主实验不依赖这份短期临时区。实际噪声施加在原存储位上，未先修改受损FFT的符号。布局与参数已知，因此受损头部不用于决定维度或偏移。

三方案的EC更新、候选保存、公开关系补全构成共同路线，但编码与最终验证按各方案适配。F,G由恢复的f,g重新求解；不能将完整基底成功解释为独立解码了每个受损F/G比特。Mitaka保留了Sage有效性筛选：拒绝非整数F/G和不可逆f，未按恢复难易筛选密钥。

## 7. 统计与版本边界

- 主表为逐位独立非对称翻转。相关错误、跨浮点实现的实验单列在Antrag压力测试中。
- 主表仅100把/方案。100/100是本批实测比例，不是任意密钥或任意噪声必然恢复的证明。
- 旧的Mitaka预置密钥重复噪声、旧Falcon 20把、独立高斯向量测试和仅给定正确hint的实验均保留，但不并入主表。
- 本次完整新跑Falcon 100把；其100把密钥及300份噪声观测从保存种子再次生成，均逐项相同。另对Antrag/Falcon各一把三档从整理后的目录复跑，恢复输出相同。Mitaka的300条原Sage运行输出与全部恢复系数、缓存及源文件哈希已核对；本轮未重新安装Sage再跑整批。
- 源文件许可证与来源说明保留。主Falcon版本为官方20211101参考包，Mitaka固定到7429ff97fe8054fc2289acbe497104f82c1790ab；Antrag具体文件哈希见其来源记录。

