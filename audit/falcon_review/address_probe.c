/*
 * address_probe.c — 阶段 3b：签名窗口的地址与间隔观测
 *
 * 只读取指针数值，不读取被指向的内存内容；不改写任何缓冲。
 * 记录：调用者各缓冲的绝对地址、长度、页内偏移；签名工作区内四个整数
 * 槽位与浮点工作区的起点；展开私钥的展开体起点；一个栈锚点。
 *
 * 仅对 logn==9 生效，覆盖该调用的全部迭代（默认 12 把密钥）。
 */

#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <stdint.h>

#include "inner.h"
#include "falcon.h"
#include "address_probe.h"

static FILE *ap_fp;
static int ap_entries;

static void
ap_ptr(const char *name, const void *p, size_t len, int first)
{
	uintptr_t a;

	a = (uintptr_t)p;
	fprintf(ap_fp,
		"%s\"%s\":{\"addr\":%llu,\"len\":%zu,\"page_off\":%llu,"
		"\"mod64\":%llu}",
		first ? "" : ",", name,
		(unsigned long long)a, len,
		(unsigned long long)(a & 4095u),
		(unsigned long long)(a & 63u));
}

static uintptr_t
ap_align8(uintptr_t a)
{
	if ((a & 7u) != 0) {
		a += 8u - (a & 7u);
	}
	return a;
}

void
ap_arm(int enable)
{
	const char *path;

	if (!enable) {
		return;
	}
	path = getenv("AP_OUT");
	if (path == NULL || path[0] == 0) {
		path = "addresses.json";
	}
	ap_fp = fopen(path, "w");
	if (ap_fp == NULL) {
		return;
	}
	ap_entries = 0;
	fprintf(ap_fp, "[\n");
	atexit(ap_emit);
}

void
ap_emit(void)
{
	if (ap_fp != NULL) {
		fprintf(ap_fp, "\n]\n");
		fclose(ap_fp);
		ap_fp = NULL;
	}
}

void
ap_mark(int phase, unsigned logn, int iter,
	const void *privkey, size_t privkey_len,
	const void *pubkey, size_t pubkey_len,
	const void *sig, size_t sig_len,
	const void *expkey, size_t expkey_len,
	const void *tmpkg, size_t tmpkg_len,
	const void *tmpmp, size_t tmpmp_len,
	const void *tmpsd, size_t tmpsd_len,
	const void *tmpst, size_t tmpst_len,
	const void *tmpvv, size_t tmpvv_len,
	const void *tmpek, size_t tmpek_len)
{
	static const char *names[4] = { "K", "B", "S", "V" };
	int stack_anchor;
	size_t n;
	uintptr_t sd, ws, ex;

	if (ap_fp == NULL) {
		return;
	}
	if (logn != 9) {
		return;
	}
	n = (size_t)1 << logn;

	if (ap_entries ++ > 0) {
		fprintf(ap_fp, ",\n");
	}
	fprintf(ap_fp, "{\"phase\":\"%s\",\"iteration\":%d,\"logn\":%u",
		names[phase & 3], iter, logn);
	fprintf(ap_fp, ",\"stack_anchor\":%llu",
		(unsigned long long)(uintptr_t)&stack_anchor);

	fprintf(ap_fp, ",\"buffers\":{");
	ap_ptr("privkey", privkey, privkey_len, 1);
	ap_ptr("pubkey", pubkey, pubkey_len, 0);
	ap_ptr("sig", sig, sig_len, 0);
	ap_ptr("expkey", expkey, expkey_len, 0);
	ap_ptr("tmpkg", tmpkg, tmpkg_len, 0);
	ap_ptr("tmpmp", tmpmp, tmpmp_len, 0);
	ap_ptr("tmpsd", tmpsd, tmpsd_len, 0);
	ap_ptr("tmpst", tmpst, tmpst_len, 0);
	ap_ptr("tmpvv", tmpvv, tmpvv_len, 0);
	ap_ptr("tmpek", tmpek, tmpek_len, 0);
	fprintf(ap_fp, "}");

	/* 签名工作区内部：四个整数槽位 + 浮点工作区起点 */
	sd = (uintptr_t)tmpsd;
	fprintf(ap_fp, ",\"tmpsd_layout\":{");
	fprintf(ap_fp,
		"\"int_slot0_f\":%llu,\"int_slot1_g\":%llu,"
		"\"int_slot2_F\":%llu,\"int_slot3_G\":%llu",
		(unsigned long long)sd,
		(unsigned long long)(sd + n),
		(unsigned long long)(sd + 2 * n),
		(unsigned long long)(sd + 3 * n));
	ws = ap_align8(sd + 4 * n + 2 * n);
	fprintf(ap_fp,
		",\"float_ws\":%llu,\"float_slot0\":%llu,"
		"\"float_slot3\":%llu,\"workspace_end\":%llu",
		(unsigned long long)ws,
		(unsigned long long)ws,
		(unsigned long long)(ws + 3 * n * sizeof(fpr)),
		(unsigned long long)(sd + tmpsd_len));
	fprintf(ap_fp, "}");

	/* 展开私钥内部：展开体起点 */
	ex = ap_align8((uintptr_t)expkey + 1);
	fprintf(ap_fp,
		",\"expanded_key_layout\":{\"header\":%llu,\"expanded_body\":%llu,"
		"\"body_end\":%llu}",
		(unsigned long long)(uintptr_t)expkey,
		(unsigned long long)ex,
		(unsigned long long)((uintptr_t)expkey + expkey_len));
	fprintf(ap_fp, "}");
}
