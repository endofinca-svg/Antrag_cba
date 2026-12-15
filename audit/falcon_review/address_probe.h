/*
 * address_probe.h — 阶段 3b 地址与间隔观测模块接口
 *
 * 只记录调用者缓冲的数值地址、长度与槽位起点，不读取缓冲内容。
 */

#ifndef ADDRESS_PROBE_H
#define ADDRESS_PROBE_H

#include <stddef.h>
#include <stdint.h>

#define AP_K   0
#define AP_B   1
#define AP_S   2
#define AP_V   3

void ap_arm(int enable);

void ap_mark(int phase, unsigned logn, int iter,
	const void *privkey, size_t privkey_len,
	const void *pubkey, size_t pubkey_len,
	const void *sig, size_t sig_len,
	const void *expkey, size_t expkey_len,
	const void *tmpkg, size_t tmpkg_len,
	const void *tmpmp, size_t tmpmp_len,
	const void *tmpsd, size_t tmpsd_len,
	const void *tmpst, size_t tmpst_len,
	const void *tmpvv, size_t tmpvv_len,
	const void *tmpek, size_t tmpek_len);

void ap_emit(void);

#endif