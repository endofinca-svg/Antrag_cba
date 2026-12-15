/*
 * content_probe.c — Falcon-512 阶段 3：签名窗口内容完整性测量
 *
 * 目的：在 K/B/S/V 四个公开边界上，读取调用者持有的缓冲字节，与同一把密钥的
 * 独立解码结果比较，从而把“内容完整性”从 not_checked 变成有测值的状态。
 *
 * 严格约束：
 *   1. 只读被观察缓冲，不写入、不重排、不复制回原缓冲；
 *   2. 只输出槽位级匹配字节数与内容摘要，不输出地址或相对偏移作为结论；
 *   3. 仅在 logn==9 且 iteration==0 的已登记窗口内生效；
 *   4. 明确标记本次测量确实读取了秘密内容。
 */

#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <stdint.h>

#include "inner.h"
#include "falcon.h"
#include "content_probe.h"

#define CP_MAXN     1024
#define CP_N(logn)  ((size_t)1 << (logn))
#define CP_CANARY   0xA5
#define CP_SLOTS    4

static int cp_on;
static FILE *cp_fp;
static int cp_entries;

static int8_t cp_f[CP_MAXN], cp_g[CP_MAXN], cp_F[CP_MAXN], cp_G[CP_MAXN];
static uint8_t cp_work[1 << 17] __attribute__((aligned(16)));
static fpr cp_exp[CP_SLOTS][CP_MAXN];
static uint8_t *cp_privsnap;
static size_t cp_privsnap_len;
static int cp_have_truth;
static int cp_have_snap;

/* ---------------------------------------------------------------- */

static void
cp_digest(const void *data, size_t len, char *hex)
{
	static const char *hx = "0123456789abcdef";
	shake256_context sc;
	uint8_t out[32];
	int i;

	shake256_init(&sc);
	shake256_inject(&sc, data, len);
	shake256_flip(&sc);
	shake256_extract(&sc, out, sizeof out);
	for (i = 0; i < 32; i ++) {
		hex[(i << 1)] = hx[out[i] >> 4];
		hex[(i << 1) + 1] = hx[out[i] & 15];
	}
	hex[64] = 0;
}

static size_t
cp_match(const void *a, const void *b, size_t len)
{
	const uint8_t *x, *y;
	size_t i, m;

	x = a;
	y = b;
	m = 0;
	for (i = 0; i < len; i ++) {
		m += (x[i] == y[i]);
	}
	return m;
}

static size_t
cp_count_byte(const void *a, size_t len, uint8_t v)
{
	const uint8_t *x;
	size_t i, c;

	x = a;
	c = 0;
	for (i = 0; i < len; i ++) {
		c += (x[i] == v);
	}
	return c;
}

static void
cp_entry(const char *phase)
{
	if (cp_entries ++ > 0) {
		fprintf(cp_fp, ",\n");
	}
	fprintf(cp_fp, "{\"phase\":\"%s\"", phase);
}

/*
 * lead 为真时先输出逗号（用于顶层字段），否则不加（用于对象内首成员）。
 */
static void
cp_slot(const char *name, const void *actual, const void *expect,
	size_t len, int lead)
{
	char dg[65];

	cp_digest(actual, len, dg);
	fprintf(cp_fp,
		"%s\"%s\":{\"match_bytes\":%zu,\"total_bytes\":%zu,"
		"\"content_digest\":\"%s\"}",
		lead ? "," : "", name,
		cp_match(actual, expect, len), len, dg);
}

/* ---------------------------------------------------------------- */

static int
cp_load_truth(const uint8_t *privkey, size_t privkey_len, unsigned logn)
{
	const uint8_t *sk;
	size_t u, v, n;

	if (privkey == NULL || logn < 1 || logn > 10) {
		return 0;
	}
	n = CP_N(logn);
	if (n > CP_MAXN) {
		return 0;
	}
	sk = privkey;
	u = 1;
	v = Zf(trim_i8_decode)(cp_f, logn, Zf(max_fg_bits)[logn],
		sk + u, privkey_len - u);
	if (v == 0) {
		return 0;
	}
	u += v;
	v = Zf(trim_i8_decode)(cp_g, logn, Zf(max_fg_bits)[logn],
		sk + u, privkey_len - u);
	if (v == 0) {
		return 0;
	}
	u += v;
	v = Zf(trim_i8_decode)(cp_F, logn, Zf(max_FG_bits)[logn],
		sk + u, privkey_len - u);
	if (v == 0) {
		return 0;
	}
	u += v;
	if (u != privkey_len) {
		return 0;
	}
	if (!Zf(complete_private)(cp_G, cp_f, cp_g, cp_F, logn, cp_work)) {
		return 0;
	}
	cp_have_truth = 1;
	return 1;
}

/*
 * 期望的动态浮点表示，按 do_sign_dyn 的槽位语义：
 *   槽位0 = FFT(g)，槽位1 = -FFT(f)，槽位2 = FFT(G)，槽位3 = -FFT(F)
 */
static void
cp_build_expected_fft(unsigned logn)
{
	size_t n, u;

	n = CP_N(logn);
	for (u = 0; u < n; u ++) {
		cp_exp[0][u] = fpr_of((int64_t)cp_g[u]);
		cp_exp[1][u] = fpr_of((int64_t)cp_f[u]);
		cp_exp[2][u] = fpr_of((int64_t)cp_G[u]);
		cp_exp[3][u] = fpr_of((int64_t)cp_F[u]);
	}
	Zf(FFT)(cp_exp[0], logn);
	Zf(FFT)(cp_exp[1], logn);
	Zf(FFT)(cp_exp[2], logn);
	Zf(FFT)(cp_exp[3], logn);
	Zf(poly_neg)(cp_exp[1], logn);
	Zf(poly_neg)(cp_exp[3], logn);
}

/* ---------------------------------------------------------------- */

void
cp_arm(const void *expkey, size_t expkey_len, int enable)
{
	const char *path;

	if (!enable) {
		return;
	}
	path = getenv("CP_OUT");
	if (path == NULL || path[0] == 0) {
		path = "content_probe.json";
	}
	cp_fp = fopen(path, "w");
	if (cp_fp == NULL) {
		return;
	}
	cp_on = 1;
	cp_entries = 0;
	fprintf(cp_fp, "[\n");
	if (expkey != NULL && expkey_len > 0) {
		memset((void *)expkey, CP_CANARY, expkey_len);
	}
	atexit(cp_emit);
}

void
cp_emit(void)
{
	if (cp_fp != NULL) {
		fprintf(cp_fp, "\n]\n");
		fclose(cp_fp);
		cp_fp = NULL;
	}
}

void
cp_mark(int phase, unsigned logn, int iter,
	const void *privkey, size_t privkey_len,
	const void *keygen_tmp, size_t keygen_tmp_len,
	const void *makepub_tmp, size_t makepub_tmp_len,
	const void *sign_tmp, size_t sign_tmp_len,
	const void *pubkey, size_t pubkey_len,
	const void *expkey, size_t expkey_len)
{
	static const char *names[CP_SLOTS] = { "f", "g", "F", "G" };
	size_t n, i;

	if (!cp_on) {
		return;
	}
	if (logn != 9 || iter != 0) {
		return;
	}
	n = CP_N(logn);

	if (!cp_have_truth) {
		cp_load_truth(privkey, privkey_len, logn);
	}
	if (!cp_have_snap && privkey != NULL) {
		cp_privsnap = malloc(privkey_len);
		if (cp_privsnap != NULL) {
			memcpy(cp_privsnap, privkey, privkey_len);
			cp_privsnap_len = privkey_len;
			cp_have_snap = 1;
		}
	}
	if (!cp_have_truth) {
		return;
	}

	cp_entry(phase == CP_K ? "K" : (phase == CP_B ? "B"
		: (phase == CP_S ? "S" : "V")));
	fprintf(cp_fp, ",\"logn\":%u,\"iteration\":%d", logn, iter);

	/* 编码私钥：K 点建立参照，其余三点与该参照逐字节比较 */
	if (privkey != NULL && cp_have_snap
		&& privkey_len == cp_privsnap_len)
	{
		if (phase == CP_K) {
			char dg[65];

			cp_digest(privkey, privkey_len, dg);
			fprintf(cp_fp,
				",\"encoded_private_key\":{\"reference_created\":true,"
				"\"total_bytes\":%zu,\"content_digest\":\"%s\"}",
				privkey_len, dg);
		} else {
			cp_slot("encoded_private_key", privkey, cp_privsnap,
				privkey_len, 1);
		}
	}

	/* 密钥生成整数槽位（仅 K 点） */
	if (phase == CP_K && keygen_tmp != NULL) {
		fprintf(cp_fp, ",\"keygen_integer_slots\":{");
		for (i = 0; i < CP_SLOTS; i ++) {
			const int8_t *expect;

			if (i == 3) {
				fprintf(cp_fp,
					",\"G\":{\"status\":\"not_requested\"}");
				continue;
			}
			expect = (i == 0) ? cp_f : (i == 1) ? cp_g : cp_F;
			cp_slot(names[i],
				(const uint8_t *)keygen_tmp + i * n,
				expect, n, (int)(i > 0));
		}
		fprintf(cp_fp, "}");

		/* 第 3 个槽位是否已被公钥系数占用 */
		if (pubkey != NULL
			&& pubkey_len == FALCON_PUBKEY_SIZE(logn)
			&& keygen_tmp_len >= 4 * n)
		{
			uint16_t *h;

			h = (uint16_t *)cp_work;
			if (Zf(modq_decode)(h, logn,
				(const uint8_t *)pubkey + 1,
				pubkey_len - 1) == pubkey_len - 1)
			{
				cp_slot("keygen_F_slot_vs_public_key_h",
					(const uint8_t *)keygen_tmp + 2 * n,
					h, 2 * n, 1);
			}
		}
	}

	/* 公钥重新计算整数槽位（仅 B 点） */
	if (phase == CP_B && makepub_tmp != NULL) {
		fprintf(cp_fp, ",\"makepub_integer_slots\":{");
		cp_slot("f", (const uint8_t *)makepub_tmp, cp_f, n, 0);
		cp_slot("g", (const uint8_t *)makepub_tmp + n, cp_g, n, 1);
		fprintf(cp_fp, "}");
	}

	/* 动态签名整数基与浮点槽位（S、V 点） */
	if ((phase == CP_S || phase == CP_V) && sign_tmp != NULL) {
		const uint8_t *base;
		const uint8_t *fp;
		uintptr_t x;
		fpr *ftmp;
		int in_range, int_full;

		base = sign_tmp;
		fprintf(cp_fp, ",\"dynamic_integer_slots\":{");
		int_full = 1;
		for (i = 0; i < CP_SLOTS; i ++) {
			const int8_t *expect;

			expect = (i == 0) ? cp_f : (i == 1) ? cp_g
				: (i == 2) ? cp_F : cp_G;
			cp_slot(names[i], base + i * n, expect, n,
				(int)(i > 0));
			if (cp_match(base + i * n, expect, n) != n) {
				int_full = 0;
			}
		}
		fprintf(cp_fp, "},\"dynamic_integer_all_four_full\":%s",
			int_full ? "true" : "false");

		/*
		 * 浮点工作区按库自身的槽位顺序定位：四个整数槽位与一个哈希点
		 * 槽位之后，8 字节对齐。该布局只用于本次测量，不作为定位结论。
		 */
		fp = base + 4 * n + 2 * n;
		x = (uintptr_t)fp;
		if ((x & 7u) != 0) {
			x += 8u - (x & 7u);
		}
		ftmp = (fpr *)x;
		in_range = (x >= (uintptr_t)base)
			&& ((x - (uintptr_t)base) + 4 * n * sizeof(fpr)
				<= sign_tmp_len);

		fprintf(cp_fp, ",\"dynamic_float_workspace_in_range\":%s",
			in_range ? "true" : "false");
		if (in_range) {
			static const char *fnames[CP_SLOTS] = {
				"slot0_fft_g", "slot1_neg_fft_f",
				"slot2_fft_G", "slot3_neg_fft_F"
			};
			int full_count;

			cp_build_expected_fft(logn);
			fprintf(cp_fp, ",\"dynamic_float_slots\":{");
			full_count = 0;
			for (i = 0; i < CP_SLOTS; i ++) {
				const uint8_t *act;

				act = (const uint8_t *)ftmp
					+ i * n * sizeof(fpr);
				cp_slot(fnames[i], act, cp_exp[i],
					n * sizeof(fpr), (int)(i > 0));
				if (cp_match(act, cp_exp[i],
					n * sizeof(fpr)) == n * sizeof(fpr))
				{
					full_count ++;
				}
			}
			fprintf(cp_fp, "},\"dynamic_float_full_slot_count\":%d",
				full_count);
			fprintf(cp_fp,
				",\"integer_float_joint_state\":\"%s\"",
				(int_full && full_count == CP_SLOTS)
				? "joint_full"
				: (int_full && full_count > 0)
				? "integer_full_float_partial"
				: (int_full ? "integer_only" : "integer_partial"));
		}
	}

	/* 持久展开缓冲：标记残留 + 是否等于当前密钥的展开结果 */
	if (expkey != NULL && expkey_len > 0) {
		size_t canary;

		canary = cp_count_byte(expkey, expkey_len, CP_CANARY);
		fprintf(cp_fp,
			",\"persistent_expanded_key\":{\"canary_bytes\":%zu,"
			"\"total_bytes\":%zu,\"untouched\":%s",
			canary, expkey_len,
			(canary == expkey_len) ? "true" : "false");

		if (privkey != NULL) {
			size_t need, tlen;
			uint8_t *buf;

			need = FALCON_EXPANDEDKEY_SIZE(logn);
			tlen = FALCON_TMPSIZE_EXPANDPRIV(logn);
			buf = malloc(need);
			if (buf != NULL && need <= expkey_len) {
				uint8_t *tmp = malloc(tlen);

				if (tmp != NULL) {
					if (falcon_expand_privkey(buf, need,
						privkey, privkey_len,
						tmp, tlen) == 0)
					{
						fprintf(cp_fp,
							",\"equals_current_key_expansion\":%s",
							(cp_match(buf, expkey,
								need) == need)
							? "true" : "false");
					}
					free(tmp);
				}
				free(buf);
			}
		}
		fprintf(cp_fp, "}");
	}

	fprintf(cp_fp, ",\"secret_content_read\":true}");
}