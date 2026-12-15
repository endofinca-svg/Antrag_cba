# Falcon-512：阶段 0 已完成，主路径为动态签名

本轮将 `audit/falcon` 的失效 gitlink 替换为主仓库直接跟踪的 **18 个未经修改的官方经典 Falcon 源文件**，完成来源、逐文件身份、公开入口和调用者策略登记。尚未编译或运行新的签名、生命周期或地址实验。

## 源码来源与旧链接

- 官方压缩包：[Falcon-impl-20211101.zip](https://falcon-sign.info/Falcon-impl-20211101.zip)。
- 本轮实际下载并计算的 SHA-256：`d9f982bd825b9903b57b686d6d26018dac173a1dff09f224cc39302f9d85a595`。
- 官方归档、既有 `falcon_512/vendor/falcon` 的 18 个原始文件、本地 `audit/falcon` 逐字节一致。
- 源码 Git tree：`9470c307c3d8320f7e4dc670c8d1cf19a7f6f85c`。
- 原 gitlink `96dd66301a5f6befc2840cb6c73fc2ba9fe47361` 缺少上游 URL，来源仍未解决。本轮是以经过独立核验的官方快照替换孤立链接，**没有宣称恢复了这个旧提交的相同内容**。

完整来源和文件清单见 [SOURCE.json](SOURCE.json)，归档比对见 [archive_verification.json](stage0/archive_verification.json)，旧链接信息见 [gitlink_replacement.json](stage0/gitlink_replacement.json)。

## 当前固定的主路径

采用 [test_falcon.c](../falcon/test_falcon.c) 的原版公共 API 测试：`test_external_API_inner(logn=9, rng)` 第一轮中的首次 COMPRESSED 动态签名和紧随的正向验签。

实际顺序为：

1. 原始 `falcon_keygen_make()`；
2. `falcon_make_public()` 与公钥对照；
3. `falcon_get_logn()` 参数检查；
4. `falcon_sign_dyn()`；
5. `falcon_verify()` 的正向检查。

该调用者原本就为生成、公钥重新计算、动态签名和验签分别分配工作区。本轮保留该策略。原版测速程序 `speed.c` 的共享工作区方式作为不同调用者背景，不并入这条路径。

持久展开密钥缓冲区虽然已分配，但在第一轮主窗口尚未初始化。本轮关注当前整数表示与动态浮点工作区，不能把未初始化或上一把密钥的展开内容当作当前密钥的有效表示。树签名审计暂缓。

## 与 FrozenTRU 的关系

用户提供的《FrozenTRU: Cold Boot Attacks on NTRU-Based Hash-and-Sign Signatures》第 21 页明确表示：其 Falcon 攻击针对包含树的展开私钥，并认为 `sign_dyn` 不受该文攻击影响。本轮据此优先审计动态路径；尚未得出该路径可恢复或被攻击成功的结论。详细原文与限定见 [caller_policy.md](caller_policy.md)。

## 阶段状态

| 阶段 | 状态 |
|---|---|
| 0：源码物化、来源核验、路径和调用者策略 | 已完成；旧 gitlink 原始身份仍明确标为 unresolved |
| 1：未插桩构建及当前动态路径功能基线 | 未执行 |
| 2：单次生命周期预检 | 协议已登记；未执行 |
| 3：签名返回后整数与动态浮点表示复核 | 未执行 |
| 4：归属与论文模型结论 | 待运行证据 |

阶段 0 的六项验收见 [stage0_report.md](stage0_report.md)，当前计划见 [PLAN.md](PLAN.md)，机器可读协议见 [protocol.json](protocol.json)。

## 复核源码

在项目根目录执行：

```bash
python audit/falcon_review/verify_source.py --git-ref HEAD
```

该命令只检查公开源码的文件集、长度、Git blob、SHA-256 和普通源码树身份，不生成密钥或读取秘密内存。新检出无需初始化 Falcon 子模块。源目录由 `audit/.gitattributes` 保持原始字节和换行。

已保存的源码检查结果见 [source_verification.json](stage0/source_verification.json)。
