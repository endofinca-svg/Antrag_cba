# ANT-RAG 冷启动恢复：真实数据、精确 hint 降维与环带约束实验

本包包含数学推导、固定版本参考实现、240 把主数据样本及另100把独立确认样本、恢复算法、逐例实验记录及完整签名密钥重建工具。全部样本由真实 ANT-RAG-512 参考实现生成。主结论及解释见 `REPORT_zh.md`；源码审计见 `notes/source_audit.md`。

请区分三种结果：**含噪字节端到端恢复**、**给定正确系数 hint 的条件格实验**、**已恢复 f,g 后重建 F,G 并签名**。它们对应不同前提，成功率不能相互替代。尤其是格实验中的 oracle hint 由真值生成，仅用于测量格构造和剪枝收益。

## 1. 环境与快速核验

记录结果使用 Linux x86-64、Python 3.12.16、GCC 14.2.0。Python 依赖版本见 `requirements.txt`。Python 原型依赖 `fpylll`；Windows 用户建议在 WSL2 的 Ubuntu 环境执行以下 Bash 命令。使用随包固定数据运行 Python 实验不需要编译 C；重新生成密钥或验证完整签名重建需要 GCC、标准 C 头文件及 libm。

在解压后的本目录执行：

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
export OPENBLAS_NUM_THREADS=1
export OMP_NUM_THREADS=1
export MKL_NUM_THREADS=1
python run_smoke.py
```

`run_smoke.py` 独立验证全部 240 把密钥，并运行信道方向、有限域消元、仿射格包含、剪枝保留真路径、小维穷举一致性及浮点候选解码测试。它会写 `results/smoke/smoke_status.json`；验证脚本刷新 `data/verification.json`。

可选择更完整的快速检查：

```bash
python run_smoke.py --with-small-experiments --with-rebuild
```

额外步骤包括两把样本的观测驱动 hint 恢复、两把样本的条件格枚举，以及测试集 100 把密钥的 F,G 重新求解和真实签名验证。小实验使用 `results/smoke/` 和 `results/smoke_lattice.*`，不会替换主实验的聚合结果。

## 2. 数据、划分与输出解释

固定参数：n=512，q=12289，α=1.15。`data/keys.npz` 中 f,g,F,G 为形状 `(240,512)` 的 int8，h 为 uint16；十四组浮点缓存均为真实参考实现生成的 float64 数组。

|索引|用途|
|---|---|
|0–99|字节先验训练|
|100–199|100 把报告测试密钥|
|200–239|开发与独立验证；原谱修复用200–207调参，浮点联合解码开发用200–219|

代码中的 `train/dev/test` 划分和随机种子保存在相应 JSON 中。真值用于生成模拟输入和评分，观测驱动恢复函数不接受正确位置或实际错误位置。`lattice_oracle` 实验则明确使用正确 hint；不要将它归入端到端冷启动恢复。

|文件|内容|
|---|---|
|`data/keys.npz`|完整固定样本|
|`data/confirm_keys.npz`|用新种子生成的100把独立确认样本|
|`data/keys.metadata.json`|上游提交、公开种子、编译环境、校验和|
|`data/verification.json`|全部样本的整数、浮点、环带核验|
|`data/rebuild_verification.json`|仅凭 f,g 重建完整对象并签名的条件验证|
|`results/*trials.csv`、`*per_key.csv`|逐密钥记录|
|`results/*summary.json`|成功率、错误数、统计区间和计时|
|`results/lattice_oracle.jsonl`|逐配置、逐密钥、两种枚举方法的完整记录|
|`notes/`|分主题推导、审计和结果解释|

计时依赖硬件、线程和 Numba 首次编译。成功数、候选与访问节点是比运行时间更稳定的复现目标。浮点源码生成涉及 libm，跨平台不保证逐位相同；随包 NPZ 固定了本次实验输入。

## 3. 重新生成参考密钥

上游 C 源码未改动。`vendor/SOURCE_VERSION.json` 固定提交和文件摘要；不需要 `.git` 目录，生成器会先核验源码。

```bash
python src/generate_keys.py --count 240
python src/verify_keys.py
```

默认种子为 `antrag-coldboot-20261202-v1`，每个 key 单独以 `SHAKE256(UTF8(seed)||uint32_le(index))` 初始化上游 PRNG。生成器写 NPZ、元数据以及中间原始 `keys.bin`。压缩包只需要保留 NPZ；`keys.bin` 是相同信息的重复表示，可以在生成后自行移除。

如需保留随包原数据，同时验证某个前缀：

```bash
python src/generate_keys.py --count 1 --output build/repro_probe.npz
```

`verify_keys.py` 默认核验本次完整 240 把数据，`--data` 和 `--output` 可指定其他数据与报告路径。原始对象布局及真实 FFT 排列见源码审计；不能把整数转成 double 的数组替代实际缓存。

## 4. 含噪 int8 hint 与公钥纠错

默认信道采用逐比特独立非对称翻转，p01=0.001；p10 默认依次为0.01、0.05、0.10、0.20。系数使用真实二进制补码，先翻转字节，再解释为 int8。

```bash
python src/run_hint_experiments.py --dataset data/keys.npz --output results --train 100 --test 100
python src/run_hint_correction.py --dataset data/keys.npz --output results --train 100 --test 100
```

第一条运行训练先验、逐字节 MAP、置信阈值和精确公钥补全；第二条在固定 top520 hint 上执行至多两处错误 hint 的综合量哈希纠错。运行会覆盖同名结果；保留原报告时可将 `--output` 改成独立目录。

固定数量 hint 和低噪声补充实验通过模块接口执行：

```bash
PYTHONPATH=src python - <<'PY'
from run_hint_experiments import evaluate, evaluate_top
evaluate_top('data/keys.npz', 'results')
evaluate('data/keys.npz', 'results/hints_lownoise',
         rates=(.001,.005), p01=.00001)
PY
```

后验置信分数不是“已证明正确”。高阈值返回零个 hint 时，全部 hint 正确是空集合结论，不是恢复成功。`wrong_valid_candidate`、hint 总错误数和每把密钥的恢复状态均保留在结果中。

## 5. 环带感知的候选修复及后续公钥纠错

这部分是非凸启发式候选修复。每个位置保留由字节似然得到的 top4 候选；在独立开发集上选择惩罚强度，再在测试集上冻结参数。比较仅字节 MAP、违反环带区间惩罚（hinge）和能量围绕 q 集中惩罚（center）。center 是统计启发式，不是新的硬约束。

按以下顺序运行：

```bash
python src/spectral_repair.py --dev 8 --test 100 --completion --weights 0,1,10,100,1000
python src/spectral_export.py
python src/spectral_refresh_metrics.py
python src/spectral_statistics.py
python src/run_spectral_hint_correction.py --dataset data/keys.npz --predictions results/spectral_predictions.npz --output results
```

这些脚本默认写本目录 `results/`。`spectral_export.py` 读取已选定参数，重新输出预测与分数；`spectral_refresh_metrics.py` 统一按当前候选的局部分数重算 hint 指标；统计脚本输出按密钥配对的变化和候选覆盖率。局部 softmax 分数不是校准的完整后验，top4 不包含真值时也不能承诺恢复。

在独立确认密钥上复现冻结参数与公钥纠错（需要第7节的 `data/confirm_keys.npz`）：

```bash
python src/run_confirm_spectral.py --count 100
python src/score_confirm_spectral.py
python src/confirm_spectral_statistics.py
python src/run_spectral_hint_correction.py --dataset data/confirm_keys.npz --predictions results/confirm_spectral_predictions.npz --prior-dataset data/keys.npz --fallback-alternatives 16 --prefix hints_confirm_full --output results
```

这里先使用4候选，失败后按固定策略扩展到16候选；`--prior-dataset data/keys.npz` 明确保留原训练先验，避免错误地在确认集上重新训练。随包部分确认结果按 `hints_confirm` 与 `hints_confirm_tail` 分批保存；上述单次完整900条命令使用新前缀 `hints_confirm_full`，不会覆盖分批记录。

## 6. 给定正确 hint 的低维格与剪枝枚举

固定 n−d 个 f 系数及 m 个 g 系数，得到精确仿射 q 元格。格秩为 d、行列式为 q^r，其中 r 是公钥子矩阵的有限域秩。能量区间本身不直接减少整数格秩。

```bash
python src/run_lattice_experiments.py --keys 100 --start 100 --workers 4 --node-limit 100000 --radius-factor 40 --configs 8:2,12:3,16:4,24:7,32:10,48:16
python src/run_lattice_controls.py
```

第二条依赖第一条的主实验结果，执行全局范数消融和串行交替次序的计时控制。分支剪枝实际使用环带投影必要条件 `|FFT(f)_i|≤α√q`；完整的 f,g 上下环带在叶节点检查。数学界确定成立，float64 实现使用边界余量，未使用形式认证区间算术。

默认半径平方为40d，不从真密钥选择；每次枚举上限十万节点。预算耗尽表示预算内未恢复，不能解释成问题无解。`sphere_exhausted` 才表示完整搜索了球；找到首个合法候选后提前停止不等于穷尽。两方法使用相同 hint、基、半径与验证条件。

小规模单独运行：

```bash
python src/run_lattice_experiments.py --keys 5 --start 200 --workers 1 --configs 8:2,12:3 --out lattice_smoke
```

## 7. 浮点镜像与多缓存观测

真实扩展对象有两对逐位相同的 FFT/GSO 副本，以及 beta、sigma 等相关编码。直接把损伤 double 当作小加性噪声并不成立；指数翻转可能造成极端数值或非有限值。

原始基线审计：

```bash
python src/run_float_audit.py --start 100 --count 100 --p10 .01 .05 .10 --p01 .001
```

候选解码和联合 int8 观测的固定参数实验：

```bash
python src/run_float_codec.py --start 100 --count 100 --p10 .01 .05 .10 --p01 .001 --threads 4 --tag test
python src/run_float_joint.py --start 100 --count 100 --p10 .01 .05 .10 --p01 .001 --threads 4 --tag test --passes 3 --weight 20 --candidates 12
```

参数在原主数据开发集200–219上确定，随后冻结：高32位半径2候选、每标量12个候选、整数性权重20、局部更新3遍。原测试集结果为100/100、100/100、85/100，分别对应p10=0.01、0.05、0.10；均为精确 f,g 恢复且公钥验证通过。

独立确认实验使用新密钥种子、新噪声种子，先验仍来自原数据0–99，不重新训练、不调参：

```bash
python src/generate_keys.py --count 100 --seed antrag-confirm-20261202-v1 --output data/confirm_keys.npz
python src/verify_keys.py --data data/confirm_keys.npz --output data/confirm_verification.json
python src/run_float_joint.py --data data/confirm_keys.npz --start 0 --count 100 --seed 2026120229 --tag confirm --threads 4 --passes 3 --weight 20 --candidates 12
```

确认结果为100/100、99/100、89/100。`tag` 用于区分输出，不改变数据划分。解码保留有限候选并采用局部搜索，未穷尽全部 binary64 原值；这验证的是实际重复缓存、缩放缓存、整数性和受损 int8 观测的联合恢复，不是环带格枚举端到端收益的证明。详细公式与限制见 `notes/float_audit.md`。

## 8. 从 f,g 到完整签名密钥

```bash
python src/rebuild_basis.py
```

C 包装器仅收到测试集100把样本的 f,g，重新调用官方 `solve_NTRU` 求 F,G，重新展开十四组缓存，签名一条消息，再调用官方验证器。没有输入原始 F,G 或缓存。输出包含 NTRU 精确关系、重建字节相等性和真实签名验证计数。本步骤证明已正确恢复 f,g 后可以闭合到完整可签名密钥；其100/100结果不能代替从噪声恢复 f,g 的成功率。

直接将实际解码器返回的候选接到完整签名流程：

```bash
python src/rebuild_recovered.py --include-hints
```

该脚本读取浮点联合恢复及可用的谱 hint 恢复候选，只凭公钥、int8范围和环带选择候选，将候选 f,g 交给C重建器，然后进行签名验证。原始 f,g,F,G、缓存仅在重建后用于评分。报告写入 `results/recovered_signing_verification.json`。其中总数是“方法×信道×密钥”的成功实例数，同一把密钥在不同方法下出现多次，不是独立密钥总数。

## 9. 代码与来源

源文件版权和许可证见 `NOTICE.md` 及 `vendor/antrag/` 原文件。公开固定种子密钥仅用于本次可复现实验，不用于真实身份签名。现有实验为软件位翻转模拟；不包含物理 DRAM 冷启动采集。

## 10. 报告和图表

完整数学推导与全部结果见 `ANTRAG_recovery_report_v1.pdf` 和 `REPORT_zh.md`。从结果重新绘图：

```bash
python src/plot_results.py
```

PDF 排版是可选步骤，额外需要 Pandoc、Playwright/Chromium 与本地 KaTeX，数学实验本身不需要这些依赖。安装后可用 `src/render_report.py --katex-dir <katex/dist>`。包内保留所有主实验的逐密钥 CSV/JSON、观测驱动预测、实际成功候选及数据哈希；省略了可再生的部分大体积中间浮点数组与构建二进制。
