/*
 * content_probe.h — 阶段 3 内容完整性测量模块接口
 *
 * 与阶段 2 的 lifecycle_probe 不同：本模块会读取调用者缓冲的字节内容，
 * 以便与同一把密钥的独立解码结果逐项比较。这是有意的内容测量，
 * 不是定位或残留提取工具；不写任何地址、偏移或布局结论到输出。
 */

#ifndef CONTENT_PROBE_H
#define CONTENT_PROBE_H

#include <stddef.h>
#include <stdint.h>

#define CP_K   0
#define CP_B   1
#define CP_S   2
#define CP_V   3

/*
 * 启用测量。enable 为真时：
 *   - 若 expkey 非空，用固定标记填充该缓冲，用于判断窗口内是否被初始化；
 *   - 打开输出文件（环境变量 CP_OUT，缺省 content_probe.json）；
 *   - 注册退出时输出。
 */
void cp_arm(const void *expkey, size_t expkey_len, int enable);

/*
 * 在一个边界记录测量。与当前边界无关的指针传 NULL。
 */
void cp_mark(int phase, unsigned logn, int iter,
	const void *privkey, size_t privkey_len,
	const void *keygen_tmp, size_t keygen_tmp_len,
	const void *makepub_tmp, size_t makepub_tmp_len,
	const void *sign_tmp, size_t sign_tmp_len,
	const void *pubkey, size_t pubkey_len,
	const void *expkey, size_t expkey_len);

/* 写出并关闭结果文件；重复调用无副作用。 */
void cp_emit(void);

#endif