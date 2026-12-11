# 实验索引与口径

`tables/main_summary.csv`只汇总以下三个主批次。其余数据按原版本保留，可用于消融、方法演进与失败分析。

| 目录 | 数据/范围 | 主表角色 | 复现入口 |
|---|---|---|---|
| `antrag_512/` | 100把×三档；另含20把×三档×三种压力情景 | 主批次 | 根目录reproduce.py；本目录run_structure.py、sign_check.py |
| `mitaka_512/` | 原Sage 100把×三档；100份C预置数组 | 主批次 | keygen_batch.py、prepare_new_inputs.py、run_recovery.py、evaluate_batch.py |
| `falcon_512/` | 新生成100把×三档 | 主批次 | batch.py prepare/recover/evaluate/replay |
| `storage_audit/` | Mitaka/Falcon原程序整数驻留与覆盖核验 | 存储证据 | audit_storage.py、inspect_original_executables.py |
| `historical/mitaka_falcon_transfer_20/` | Falcon 20把；Mitaka一把固定键20次独立噪声；FFT-only与副本消融 | 旧迁移测试，不能混为新100把 | README.md、prepare_inputs.py、run_blind.py、evaluate_results.py |
| `historical/antrag_early_stop_3/` | 3个已有样本的每轮验证与提前停止 | 算法演示，非独立3把新增样本 | run_blind.py、evaluate_results.py |
| `historical/Antrag_blind_replay_v1/` | 噪声与公钥隔离输入复跑 | 隔离核验 | python runner.py "$PWD" |
| `historical/Antrag_joint_inference_example_v1/` | 一把真实密钥的逐轮后验、消息、候选与讲解图 | 解释性例子 | trace_example.py、make_explanation.py |
| `historical/antrag_real_key_validation/antrag_real_key_test/` | 原真实keygen 120把；20把七档及100把双向10%测试 | 早期无公钥补全基线 | run_real.py、generation/generate.py |
| `historical/antrag_fft_512_validation/antrag_fft_512_validation/` | 512维独立取整高斯向量 | 数值模型验证，不是真实方案keygen | validate512.py、export_report.py |
| `historical/antrag_fft_bitnoise_demo/antrag_fft_bitnoise_demo/` | 小维度存储位翻转演示 | 教学/接口检查 | run_demo.py |
| `historical/ANTRAG_recovery_repro_v1/antrag_recovery/` | 更早的hint、环带、给定正确hint枚举、浮点候选联合测试与失败记录 | 历史方法，不与当前EC结果合并 | 内含README、src脚本与原图表 |
| `historical/Mitaka_research_bundle_v1/mitaka_research_v1/` | 固定公开测试键的结构探针、前缀先导与研究方案 | 早期审计/计划，不是Sage100结果 | source_probe/run_probe.py、pilot/run_pilot.py |

本包补齐旧blind/example演示缺失的C源码与构建文件。新增文件路径、原主包来源及SHA-256在 `portability_additions.json` 中；原记录和解码数学代码未改。历史脚本中的原工作目录可能出现在构建日志或审计限制字符串中，主复现入口使用当前脚本的相对路径。

原Antrag报告在部分压力情景观察到“整数恢复正确，但跨浮点实现缓存非逐字节相同”。这类案例保留在压力数据中，不改写为主表中的字节精确恢复。各版本的失败记录均保留，不用新版本成功覆盖旧版本结论。
