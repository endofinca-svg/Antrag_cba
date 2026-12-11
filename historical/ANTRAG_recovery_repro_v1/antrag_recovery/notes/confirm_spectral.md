# 独立确认：谱结构改善候选与 hint

这是原先导实验之后另行生成的 100 把密钥，密钥生成种子为 `antrag-confirm-20261202-v1`。与原先 240 把密钥不存在重复。确认文件为 `data/confirm_keys.npz`；原先 `data/keys.npz` 中第 0–99 把密钥仍然是唯一用于系数先验训练的样本。

参数完全冻结：每位置四候选；最多 12 轮坐标下降；hinge 在 $p_{10}=0.01,0.05,0.1$ 分别使用原开发集选定的权重 100、100、10；center 始终取 10；噪声 $p_{01}=0.001$；选择 520 或 600 个候选位置；相同分数按位置索引稳定排序。三个方法共享相同的含噪镜像，噪声种子为 `2026120299 + 1000*rate_index + key_index`，率次序为 `[.01,.05,.1]`，新密钥索引为 0–99。未使用确认结果重新选择权重、位置数或候选集大小。

| $p_{10}$ | 方法 | 平均错误系数 / 1024 | top520 平均错误 hint | top520 至多两处错误 / 100 | 直接补全成功 / 100 |
|---:|---|---:|---:|---:|---:|
| 0.01 | 字节 MAP | 21.07 | 4.22 | 22 | 2 |
| 0.01 | 环带 hinge | 17.22 | 2.43 | 56 | 9 |
| 0.01 | 窄谱 center | 14.39 | 1.17 | 91 | 29 |
| 0.05 | 字节 MAP | 85.69 | 18.58 | 0 | 0 |
| 0.05 | 环带 hinge | 74.84 | 13.86 | 0 | 0 |
| 0.05 | 窄谱 center | 65.26 | 6.68 | 2 | 0 |
| 0.10 | 字节 MAP | 155.66 | 37.00 | 0 | 0 |
| 0.10 | 环带 hinge | 145.30 | 28.31 | 0 | 0 |
| 0.10 | 窄谱 center | 134.03 | 23.61 | 0 | 0 |

这里“直接补全”不含一处或两处错误 hint 纠正；“至多两处错误”只是根据真值在事后统计的诊断，不能视为攻击成功率。组合后的真实成功率请查 `hints_confirm*` 模块的结果。

低噪声 $p_{10}=0.01$ 时，center 相对字节 MAP 的平均错误系数下降 6.68，逐密钥配对 bootstrap 95% 区间为 [6.21,7.14]；完整补全新增成功 28 把、丢失成功 1 把，配对精确二项检验 $p=1.12\times10^{-7}$。hinge 相对 MAP 的平均错误下降 3.85，区间 [3.51,4.18]；完整补全新增 9 把、丢失 2 把，配对检验 $p=0.0654$。因此在此规模下，**完整恢复的显著收益由窄谱 center 启发式得到确认；只使用合法环带违反惩罚的完整恢复收益仍需更多样本确认**。

局部排序分数仍不能作为完美 hint 的证书。例如 $p_{10}=0.01$ 时，分数至少 0.99 的位置平均数量，MAP、hinge、center 为 243.32、592.86、734.97；其中平均错误数仍分别为 0.99、3.30、2.30。因此把“分数较高”直接写成“已经确定正确”不成立。该分析见 `results/confirm_spectral_calibration.json`。

完整记录：

- `results/confirm_spectral_protocol.json`：冻结配置、数据 SHA256、训练字节 SHA256。
- `results/confirm_spectral_predictions.npz`：全部 900 条预测和观测；不会使用真实值选择候选。
- `results/confirm_spectral_raw.json`：逐密钥评分。
- `results/confirm_spectral_summary.json`、`confirm_spectral_statistics.json`：汇总和配对统计。

复现（项目根目录）：

```bash
OPENBLAS_NUM_THREADS=1 python src/run_confirm_spectral.py --count 100
OPENBLAS_NUM_THREADS=1 python src/score_confirm_spectral.py
OPENBLAS_NUM_THREADS=1 python src/confirm_spectral_statistics.py
```

第二条命令独立校验导出的预测与固定稳定排序，既不修改预测也不调参。center 的理论地位、四候选截断、局部优化等限制与 `notes/spectral_repair.md` 相同。
