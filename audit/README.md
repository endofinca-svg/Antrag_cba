# 实现审计

本目录将方案源码与审计工具、记录分开保存。

## Antrag-512

- [`antrag/`](antrag/)：`mti/antrag` 固定提交 `aeab8d4d914647ba1ccf81fb41e98ecd0bd2f6b8` 的全部 34 个原始文件，作为普通 Git 文件跟踪。
- [`antrag_review/`](antrag_review/)：步骤 0–4 的版本清单、原始构建基线、源码审计、类型与存储表示核验，以及正常签名生命周期检查。

阶段 4 已完成 1×1 预检、10×3 正式签名验签及全部指定边界的内部一致性检查；同时完成指定原始优化构建的静态读写路径审阅。完整结果和未验证事项见 [`lifecycle_report.md`](antrag_review/lifecycle_report.md)。本次软件审计没有进行物理驻留或断电读回实验。

从主仓库取得 Antrag 源码不需要初始化子模块。来源和逐文件哈希见 [`SOURCE.json`](antrag_review/SOURCE.json)。本目录的 `.gitattributes` 使该源码快照保留上游字节与换行格式。

## Falcon-512

- [`falcon/`](falcon/)：官方 Falcon-impl-20211101 的全部 18 个原始文件，已作为普通源码直接跟踪；压缩包及逐文件身份已重新核验。
- [`falcon_review/`](falcon_review/)：阶段 0 的来源、调用者策略，阶段 1 的原版功能基线，以及阶段 2 的源码生命周期审查和公开 API 事件检查。当前主路径为原始密钥生成、动态签名和验签。

Falcon 阶段 1 已完成：在独立构建副本中完整运行原版 `test_falcon` 一次，13 项测试通过，包括 Falcon-512 和 Falcon-1024 两组 NIST KAT；18 个源码文件运行前后保持一致。完整结果见 [baseline_report.md](falcon_review/baseline_report.md)，当前来源见 [SOURCE.json](falcon_review/SOURCE.json)。

阶段 2 **部分完成**：表示与生命周期源码清单已建立，指定动态签名窗口的 K/B/S/V 公开事件检查通过，观察构建的原测试输出与阶段 1 一致。观察器未读取私钥或浮点工作区内容；所有内容完整性和签名返回后的保留结论仍为 `not_checked`。实际执行与未完成项见 [pilot_report.md](falcon_review/pilot_report.md)。

## Mitaka

`audit/mitaka` 保留原有 gitlink，尚未完成本轮源码物化和基线。
