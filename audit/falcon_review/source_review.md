# Falcon 源码预审：整数保留问题

## 证据范围

本轮读取固定主仓库提交 `e9efeb390b8d73161b3359664e5f958b93ce19b9` 的经典参考实现。尚未运行新的实验。下面的函数级结论仅适用于该快照以及所注明的正常成功调用路径；接口参数不别名的常规调用仍需由所选调用者核实。

## 1. 四种表示不能混为一谈

| 表示 | 源码含义 | 对实验的影响 |
|---|---|---|
| 编码私钥 | API 编码输出包含 f、g、F | 仍持有编码私钥，不等于内存中仍有四个解码整数数组 |
| 解码整数基 | 动态签名或展开时解码并补出 G | 这是待核对的原始整数表示 |
| 持久展开私钥 | FFT 基底及 LDL 树 | 供树签名使用 |
| 动态浮点工作区 | 动态签名计算所需的临时表示 | 会被改写，不能当作持久展开私钥 |

参考：[falcon.c](https://github.com/endofinca-svg/Antrag_cba/blob/e9efeb390b8d73161b3359664e5f958b93ce19b9/falcon_512/vendor/falcon/falcon.c)、[inner.h](https://github.com/endofinca-svg/Antrag_cba/blob/e9efeb390b8d73161b3359664e5f958b93ce19b9/falcon_512/vendor/falcon/inner.h)、[sign.c](https://github.com/endofinca-svg/Antrag_cba/blob/e9efeb390b8d73161b3359664e5f958b93ce19b9/falcon_512/vendor/falcon/sign.c)。签名中的消息映射和输出向量也可能采用整数类型；它们不是原始整数私钥。

## 2. 生成与签名路径

### 生成

`falcon_keygen_make()` 输出编码私钥。外层编码 f、g、F，未请求生成器向外层返回 G。因此“生成返回”不能直接标成四个整数多项式完整保留。

### 动态签名

`falcon_sign_dyn()` 经 `falcon_sign_dyn_finish()` 解码私钥并补全整数基，再调用内部动态签名。

这些整数处于调用者提供的工作区中。源码正常成功返回路径未见针对它们的显式清零；它们是否保持原内容、返回后是否继续存活，仍须结合写入路径和调用者的复用、清理、释放行为判断。

`do_sign_dyn()` 会将浮点基底工作区用于其他中间表示，随后重算基底并继续复用。因此不能声称动态签名始终保存完整 FFT 基底和预展开 LDL 树。

### 展开及树签名

`falcon_expand_privkey()` 从编码私钥生成整数基，再构造持久展开私钥。整数工作区与输出展开私钥是不同的调用者参数。

`falcon_sign_tree()` 经 `falcon_sign_tree_finish()` 使用展开私钥，不再解码原始整数私钥，也不要求此前的整数工作区继续存在。故“正常签名一定用整数”只适用于动态路径，不适用于两条路径的合称。

## 3. 返回后不自动失效，也不自动完整保留

官方 [falcon.h](https://github.com/endofinca-svg/Antrag_cba/blob/e9efeb390b8d73161b3359664e5f958b93ce19b9/falcon_512/vendor/falcon/falcon.h) 的临时区约定明确：

- 由调用者分配临时区；
- 清理责任属于调用者；
- 同一个临时区可以用于不同操作。

因此，应区分“内容已变化”“对象生命周期已结束”“没有检查”。不能把函数返回等同于调用者工作区被释放，也不能把没有显式清零等同于没有被其他正常计算覆盖。

“签名刚返回”与“验签返回”必须分开，后者可能发生工作区复用。

## 4. 原版测速程序的调用者行为

[speed.c](https://github.com/endofinca-svg/Antrag_cba/blob/e9efeb390b8d73161b3359664e5f958b93ce19b9/falcon_512/vendor/falcon/speed.c) 的 `test_speed_falcon()` 为编码私钥、展开私钥和工作区分别分配缓冲区，并将同一工作区用于生成、展开、两类签名与验签，最后释放。

这说明：

1. 原版示例存在跨操作复用；
2. 指针同属一个上下文结构，不代表它们所指向的数组也内嵌于同一结构；
3. 独立分配对象之间没有由 Falcon API 规定的固定距离；
4. 测速循环并不是一次独立业务签名，后续观察驱动必须标明自己保留了哪些原始调用策略。

尚未动态测量该程序签名返回时的内容，也未推断独立缓冲区的相对地址。

## 5. 构建须进一步确认

[README.txt](https://github.com/endofinca-svg/Antrag_cba/blob/e9efeb390b8d73161b3359664e5f958b93ce19b9/falcon_512/vendor/falcon/README.txt) 和 [config.h](https://github.com/endofinca-svg/Antrag_cba/blob/e9efeb390b8d73161b3359664e5f958b93ce19b9/falcon_512/vendor/falcon/config.h) 支持原生浮点与模拟浮点等配置。后续基线必须记录实际生效的后端及类型大小，不能从配置文件中某一处被条件编译包围的宏文本直接判断当前后端。

[Makefile](https://github.com/endofinca-svg/Antrag_cba/blob/e9efeb390b8d73161b3359664e5f958b93ce19b9/falcon_512/vendor/falcon/Makefile) 默认使用 Clang 和 O3。本轮环境检查发现 GCC 与 Make 可用，Clang 不在 PATH 中。本轮未编译；后续若使用 GCC，必须在基线中记录这一选择，不能称为未改动编译器配置的 Clang 基线。

## 6. 对论文模型的影响

若运行检查证实，在指定调用者策略下，两种表示于签名返回后同时完整保留，可以支持“该实现及调用策略下的联合存储”结论。

如果整数和展开私钥分属独立缓冲区，完整获得并识别它们仍是额外观测假设；知道展开私钥的位置不会自动给出另一缓冲区的位置。

若正常复用使整数或所需浮点表示不完整，应如实记录否定结果。这同样完成审计，不能通过额外保留副本制造肯定结论。
