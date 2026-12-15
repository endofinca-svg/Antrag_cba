# Falcon 源码审计：当前优先动态路径

## 版本与范围

本报告对应 audit/falcon 中物化的 18 个官方经典参考实现文件。它们与上一轮审阅的 vendor 快照原始文件逐字节一致，完整身份见 SOURCE.json。

当前主路径已改为从原始密钥生成开始的动态签名。树签名仅作接口背景，后续实验暂缓。本文为静态审阅，运行时保留尚未测试。

## 表示与入口

| 表示 | 来源与意义 |
|---|---|
| 编码私钥 | falcon_keygen_make 的序列化输出包含 f、g、F；不能当作四个完整解码数组 |
| 解码整数基 | 动态签名或展开时解码并补出 G |
| 动态浮点工作区 | 动态签名形成和改写的中间数据，不是持久展开对象 |
| 持久展开私钥 | falcon_expand_privkey 生成，供 falcon_sign_tree 使用 |

参考：[falcon.c](../falcon/falcon.c)、[inner.h](../falcon/inner.h)、[sign.c](../falcon/sign.c)。

动态路径的公开入口是 falcon_keygen_make、falcon_sign_dyn、falcon_verify。签名包装进入 falcon_sign_dyn_finish，解码并补全整数基后调用内部动态签名。原始 keygen 外层没有请求向其返回 G，因此生成返回时不能默认四整数基已经完整物化。

另一条公开路径是 falcon_expand_privkey 后调用 falcon_sign_tree；后者不要求重新解码原始整数。当前不把它的持久展开对象与动态签名的整数证据拼接。

## 工作区的所有权与有效期

[falcon.h](../falcon/falcon.h) 将 tmp 的分配与清理交给调用者，也允许跨操作复用。因此，公共签名函数返回本身不等于调用者工作区生命周期结束。

正常动态签名返回路径未见针对解码整数的显式清零，但这不单独证明内容保持完整。仍需核对下层写入、调用者复用和实际观察结果。

[sign.c](../falcon/sign.c) 的 do_sign_dyn 会改写浮点工作区并在后续重新计算基底。不能描述成它在整个签名期间始终持有完整预展开密钥。

## 当前选择：原版公共 API 测试

[test_falcon.c](../falcon/test_falcon.c) 的 test_external_API_inner 为生成、公钥重新计算、动态签名、验签等操作分别分配工作区。

当前主窗口是 logn=9 第一轮的首次 COMPRESSED 动态签名及正向验签。该窗口包括原版 keygen 后的 make_public 对照和 get_logn 检查；没有插入展开步骤。

expkey 已被分配但尚未初始化；后续轮次可能还保留旧密钥展开内容，所以不把后续轮次的对象状态混入第一轮。当前需要审计的是本轮整数与本轮动态浮点内容的有效性。

原测试的 PRNG 由固定测试种子初始化，完整执行先经过低维测试；独立的 512 驱动不能被称为相同随机轨迹。详细说明见 [caller_policy.md](caller_policy.md)。

## 不同调用者不能混用

[speed.c](../falcon/speed.c) 的测速上下文使用跨操作共享工作区。这与当前公共 API 测试的独立工作区策略不同。

二者均为原发行包程序，但不能由其中一个程序的行为推出所有 Falcon 调用者的行为。公共 API 也不规定独立展开密钥与工作区之间的固定距离。

## 本文与后续执行记录

[Makefile](../falcon/Makefile) 默认 Clang、O3；[config.h](../falcon/config.h) 支持多种后端。阶段 1 已记录 GCC 14.2.0 和实际原生浮点配置，并完成原版功能基线，见 [baseline_report.md](baseline_report.md)。

本文最初形成于源码预审阶段。后续已完成更细的 [表示与生命周期源码审查](lifecycle_source_review.md)，以及 [K/B/S/V 公开事件检查](pilot_report.md)。这些事件只记录公开返回值，没有读取或比较秘密内容；签名返回后的整数及浮点完整性仍未测量。
