# 来源与使用说明

`vendor/antrag/` 来自论文作者的官方配套仓库：
<https://github.com/mti/antrag>，固定提交
`aeab8d4d914647ba1ccf81fb41e98ecd0bd2f6b8`。
上游 README 标明其基于 Falcon、Mitaka，新增修改由 M. Tibouchi 以 MIT 许可证提供；源文件内原有版权和许可证通知保持原样。`vendor/SOURCE_VERSION.json` 记录原文件 SHA-256。本包新增 `src/` 研究脚本不覆盖、也不改变上游源码的许可证。

数据中的密钥由公开固定种子生成，**仅为公开复现实验样本，不用于真实签名身份或保护实际数据**。模拟位翻转是独立非对称位信道，并非真实 DRAM 冷启动采集。

论文：Thomas Espitau、Thi Thu Quyen Nguyen、Chao Sun、Mehdi Tibouchi、Alexandre Wallet，*Antrag: Annular NTRU Trapdoor Generation*，ASIACRYPT 2023；<https://eprint.iacr.org/2023/1335>。
