# 实现审计

本目录将方案源码与审计工具、记录分开保存。

## Antrag-512

- [`antrag/`](antrag/)：`mti/antrag` 固定提交 `aeab8d4d914647ba1ccf81fb41e98ecd0bd2f6b8` 的全部 34 个原始文件，作为普通 Git 文件跟踪。
- [`antrag_review/`](antrag_review/)：步骤 0、1、2、3 的版本清单、原始构建基线、源码审计，以及类型与存储表示核验。

从主仓库取得 Antrag 源码不需要初始化子模块。来源和逐文件哈希见 [`SOURCE.json`](antrag_review/SOURCE.json)。本目录的 `.gitattributes` 使该源码快照保留上游字节与换行格式。

## 其他方案

本轮只完成 Antrag 的准备与静态审计。`falcon` 和 `mitaka` 保留原有 gitlink；它们尚不能被视为已在本目录收录完整普通源码或完成本轮基线。
