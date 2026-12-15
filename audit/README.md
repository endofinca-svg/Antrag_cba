# 实现审计

本目录将方案源码与审计工具、记录分开保存。

## Antrag-512

- [`antrag/`](antrag/)：`mti/antrag` 固定提交 `aeab8d4d914647ba1ccf81fb41e98ecd0bd2f6b8` 的全部 34 个原始文件，作为普通 Git 文件跟踪。
- [`antrag_review/`](antrag_review/)：步骤 0–4 的版本清单、原始构建基线、源码审计、类型与存储表示核验，以及正常签名生命周期检查。

阶段 4 已完成 1×1 预检、10×3 正式签名验签及全部指定边界的内部一致性检查；同时完成指定原始优化构建的静态读写路径审阅。完整结果和未验证事项见 [`lifecycle_report.md`](antrag_review/lifecycle_report.md)。本次软件审计没有进行物理驻留或断电读回实验。

从主仓库取得 Antrag 源码不需要初始化子模块。来源和逐文件哈希见 [`SOURCE.json`](antrag_review/SOURCE.json)。本目录的 `.gitattributes` 使该源码快照保留上游字节与换行格式。

## Falcon-512

[`falcon_review/`](falcon_review/) 已登记经典参考实现的固定源码预审和分阶段实验协议。两条签名路径、四类私钥表示及调用者工作区复用已分别说明；尚未执行新的构建、生命周期实验或地址观测。详细状态和未完成事项见其 README 与 PLAN。

该预审使用主仓库 `falcon_512/vendor/falcon/` 的固定快照。`audit/falcon` 仍保留原有 gitlink，其来源及与所选快照的身份关系尚未确认，不能视为已在本目录物化的完整源码。

## Mitaka

`audit/mitaka` 保留原有 gitlink，尚未完成本轮源码物化和基线。
