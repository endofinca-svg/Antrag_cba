/*
 * Defensive lifecycle self-test for freshly generated Antrag-512 test keys.
 *
 * Link this driver with the unchanged original object files, except main.o.
 * It accepts only case counts: it cannot import a key or a memory image.
 * Its JSONL output contains public configuration, case identifiers and
 * booleans, never private coefficients, fingerprints, addresses or offsets.
 *
 * The additional reads and bounded arithmetic scratch space are observations
 * of a test build. They do not establish the original binary's residency.
 */
#include <errno.h>
#include <math.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include "api.h"
#include "fips202.h"
#include "randombytes.h"

#define AUDIT_MAX_KEYS 100
#define AUDIT_MAX_SIGNATURES 100
#define AUDIT_ABS_TOL 1e-10L
#define AUDIT_REL_TOL 1e-11L
#define AUDIT_DIGEST_BYTES 32
#define AUDIT_FIELD_COUNT 18
#define AUDIT_GROUP_COUNT 5

_Static_assert(ANTRAG_D == 512, "This audit is fixed to Antrag-512");
_Static_assert(ANTRAG_Q == 12289, "Unexpected modulus");
_Static_assert(sizeof(fpr) == sizeof(double), "Unexpected fpr padding");
_Static_assert(sizeof(poly) == ANTRAG_D * sizeof(double),
               "Unexpected polynomial padding");

typedef struct {
    long double re;
    long double im;
} audit_complex;

typedef struct {
    bool ntru;
    bool public_ring;
    bool public_fft;
    bool integer_odd_sums;
    bool basis_fft;
    bool gso;
    bool beta;
    bool sigma;
    bool all_finite;
} audit_checks;

/* Only one-way fingerprints are retained across observation boundaries. */
typedef struct {
    unsigned char fields[AUDIT_FIELD_COUNT][AUDIT_DIGEST_BYTES];
} audit_fingerprints;

typedef struct {
    bool equal[AUDIT_GROUP_COUNT];
} audit_group_comparison;

static const char *const group_names[AUDIT_GROUP_COUNT] = {
    "integer", "basis_fft", "gso", "beta", "sigma"
};

static const char *json_bool(bool value)
{
    return value ? "true" : "false";
}

static audit_complex read_complex(const poly *p, size_t i)
{
    audit_complex z = {
        (long double)p->coeffs[i].v,
        (long double)p->coeffs[i + ANTRAG_D / 2].v
    };
    return z;
}

static audit_complex complex_add(audit_complex a, audit_complex b)
{
    audit_complex z = {a.re + b.re, a.im + b.im};
    return z;
}

static audit_complex complex_sub(audit_complex a, audit_complex b)
{
    audit_complex z = {a.re - b.re, a.im - b.im};
    return z;
}

static audit_complex complex_mul(audit_complex a, audit_complex b)
{
    audit_complex z = {
        a.re * b.re - a.im * b.im,
        a.re * b.im + a.im * b.re
    };
    return z;
}

static audit_complex complex_conj(audit_complex a)
{
    audit_complex z = {a.re, -a.im};
    return z;
}

static audit_complex complex_div_real(audit_complex a, long double d)
{
    audit_complex z = {a.re / d, a.im / d};
    return z;
}

static long double complex_norm2(audit_complex a)
{
    return a.re * a.re + a.im * a.im;
}

/* Fixed before any experiment; no adaptive or data-dependent tolerance. */
static bool numeric_close(double actual, long double expected)
{
    long double a = (long double)actual;
    long double scale;
    if (!isfinite(actual) || !isfinite(expected)) {
        return false;
    }
    scale = fmaxl(fabsl(a), fabsl(expected));
    return fabsl(a - expected) <= AUDIT_ABS_TOL + AUDIT_REL_TOL * scale;
}

static bool complex_close(const poly *actual, size_t i,
                          audit_complex expected)
{
    bool re = numeric_close(actual->coeffs[i].v, expected.re);
    bool im = numeric_close(actual->coeffs[i + ANTRAG_D / 2].v,
                            expected.im);
    return re && im;
}

static bool poly_finite(const poly *p)
{
    bool result = true;
    for (size_t i = 0; i < ANTRAG_D; ++i) {
        result &= isfinite(p->coeffs[i].v) != 0;
    }
    return result;
}

static bool every_float_finite(const secret_key *sk, const public_key *pk)
{
    const poly *const fields[] = {
        &sk->b10, &sk->b11, &sk->b20, &sk->b21,
        &sk->GSO_b10, &sk->GSO_b11, &sk->GSO_b20, &sk->GSO_b21,
        &sk->beta10, &sk->beta11, &sk->beta20, &sk->beta21,
        &sk->sigma1, &sk->sigma2, &pk->h
    };
    bool result = true;
    for (size_t i = 0; i < sizeof(fields) / sizeof(fields[0]); ++i) {
        result &= poly_finite(fields[i]);
    }
    return result;
}

static bool exact_poly_values(const poly *actual, const poly *expected)
{
    bool result = true;
    for (size_t i = 0; i < ANTRAG_D; ++i) {
        double a = actual->coeffs[i].v;
        double b = expected->coeffs[i].v;
        /* Value equality permits the two zero signs; fingerprints do not. */
        result &= isfinite(a) && isfinite(b) && a == b;
    }
    return result;
}

static bool basis_fft_matches(const secret_key *sk)
{
    const int8_t *const integers[] = {sk->f, sk->g, sk->F, sk->G};
    const poly *const fourier[] = {&sk->b10, &sk->b11,
                                   &sk->b20, &sk->b21};
    poly expected;
    bool result = true;
    for (size_t j = 0; j < 4; ++j) {
        for (size_t i = 0; i < ANTRAG_D; ++i) {
            expected.coeffs[i].v = (double)integers[j][i];
        }
        FFT(&expected);
        result &= exact_poly_values(fourier[j], &expected);
    }
    return result;
}

static bool public_fft_matches(const public_key *pk)
{
    poly expected;
    for (size_t i = 0; i < ANTRAG_D; ++i) {
        expected.coeffs[i].v = (double)pk->hint[i];
    }
    FFT(&expected);
    return exact_poly_values(&pk->h, &expected);
}

/* Exact correctness identities, with no inversion or missing-data recovery. */
static void check_integer_identities(const secret_key *sk, const public_key *pk,
                                     audit_checks *checks)
{
    int sum_f = 0;
    int sum_g = 0;
    for (int i = 0; i < ANTRAG_D; ++i) {
        sum_f += sk->f[i];
        sum_g += sk->g[i];
        checks->public_ring &= pk->hint[i] < ANTRAG_Q;
    }
    checks->integer_odd_sums = sum_f % 2 != 0 && sum_g % 2 != 0;

    for (int k = 0; k < ANTRAG_D; ++k) {
        int64_t determinant = 0;
        int64_t public_product = 0;
        for (int i = 0; i < ANTRAG_D; ++i) {
            int j = k - i;
            int direction = 1;
            if (j < 0) {
                j += ANTRAG_D;
                direction = -1;
            }
            determinant += direction * ((int64_t)sk->f[i] * sk->G[j]
                                      - (int64_t)sk->g[i] * sk->F[j]);
            public_product += direction * (int64_t)sk->f[i] * pk->hint[j];
        }
        checks->ntru &= determinant == (k == 0 ? ANTRAG_Q : 0);
        int64_t actual = public_product % ANTRAG_Q;
        int64_t expected = (int64_t)sk->g[k] % ANTRAG_Q;
        if (actual < 0) {
            actual += ANTRAG_Q;
        }
        if (expected < 0) {
            expected += ANTRAG_Q;
        }
        checks->public_ring &= actual == expected;
    }
}

/*
 * Re-derive GSO, beta and sigma in scalar long-double complex arithmetic.
 * This does not call the production compute_GSO/compute_beta_hat/compute_sigma
 * routines and never creates a second complete secret_key object.
 */
static void check_precomputed_fields(const secret_key *sk, audit_checks *checks)
{
    const long double sigma_square = (long double)(double)SIGMA_SQUARE;
    const long double r_square = (long double)(double)R_SQUARE;

    for (size_t i = 0; i < ANTRAG_D / 2; ++i) {
        audit_complex u0 = read_complex(&sk->b10, i);
        audit_complex u1 = read_complex(&sk->b11, i);
        audit_complex v0 = read_complex(&sk->b20, i);
        audit_complex v1 = read_complex(&sk->b21, i);
        long double d1 = complex_norm2(u0) + complex_norm2(u1);

        checks->gso &= complex_close(&sk->GSO_b10, i, u0);
        checks->gso &= complex_close(&sk->GSO_b11, i, u1);
        if (!isfinite(d1) || d1 <= 0) {
            checks->gso = false;
            checks->beta = false;
            checks->sigma = false;
            continue;
        }

        audit_complex projection = complex_div_real(
            complex_add(complex_mul(v0, complex_conj(u0)),
                        complex_mul(v1, complex_conj(u1))), d1);
        audit_complex w0 = complex_sub(v0, complex_mul(projection, u0));
        audit_complex w1 = complex_sub(v1, complex_mul(projection, u1));
        long double d2 = complex_norm2(w0) + complex_norm2(w1);

        checks->gso &= complex_close(&sk->GSO_b20, i, w0);
        checks->gso &= complex_close(&sk->GSO_b21, i, w1);
        checks->beta &= complex_close(&sk->beta10, i,
                           complex_div_real(complex_conj(u0), d1));
        checks->beta &= complex_close(&sk->beta11, i,
                           complex_div_real(complex_conj(u1), d1));
        if (!isfinite(d2) || d2 <= 0) {
            checks->beta = false;
            checks->sigma = false;
            continue;
        }
        checks->beta &= complex_close(&sk->beta20, i,
                           complex_div_real(complex_conj(w0), d2));
        checks->beta &= complex_close(&sk->beta21, i,
                           complex_div_real(complex_conj(w1), d2));

        long double variance1 = sigma_square / d1 - r_square;
        long double variance2 = sigma_square / d2 - r_square;
        if (!isfinite(variance1) || variance1 < 0 ||
            !isfinite(variance2) || variance2 < 0) {
            checks->sigma = false;
        } else {
            checks->sigma &= numeric_close(sk->sigma1.coeffs[i].v,
                                           sqrtl(variance1));
            checks->sigma &= numeric_close(sk->sigma2.coeffs[i].v,
                                           sqrtl(variance2));
        }
        /* The original self-adjoint construction leaves these entries zero. */
        checks->sigma &= sk->sigma1.coeffs[i + ANTRAG_D / 2].v == 0.0;
        checks->sigma &= sk->sigma2.coeffs[i + ANTRAG_D / 2].v == 0.0;
    }
}

static audit_checks inspect_state(const secret_key *sk, const public_key *pk)
{
    audit_checks checks = {true, true, true, true, true,
                           true, true, true, true};
    checks.all_finite = every_float_finite(sk, pk);
    check_integer_identities(sk, pk, &checks);
    checks.basis_fft = basis_fft_matches(sk);
    checks.public_fft = public_fft_matches(pk);
    check_precomputed_fields(sk, &checks);
    return checks;
}

static bool checks_passed(const audit_checks *checks)
{
    return checks->ntru && checks->public_ring && checks->public_fft
        && checks->integer_odd_sums && checks->basis_fft && checks->gso
        && checks->beta && checks->sigma && checks->all_finite;
}

static void fingerprint_fields(const secret_key *sk, audit_fingerprints *out)
{
#define HASH_FIELD(index, member) \
    shake256(out->fields[(index)], AUDIT_DIGEST_BYTES, \
             (const unsigned char *)&sk->member, sizeof(sk->member))
    HASH_FIELD(0, f);
    HASH_FIELD(1, g);
    HASH_FIELD(2, F);
    HASH_FIELD(3, G);
    HASH_FIELD(4, b10);
    HASH_FIELD(5, b11);
    HASH_FIELD(6, b20);
    HASH_FIELD(7, b21);
    HASH_FIELD(8, GSO_b10);
    HASH_FIELD(9, GSO_b11);
    HASH_FIELD(10, GSO_b20);
    HASH_FIELD(11, GSO_b21);
    HASH_FIELD(12, beta10);
    HASH_FIELD(13, beta11);
    HASH_FIELD(14, beta20);
    HASH_FIELD(15, beta21);
    HASH_FIELD(16, sigma1);
    HASH_FIELD(17, sigma2);
#undef HASH_FIELD
}

static audit_group_comparison compare_fingerprints(
    const audit_fingerprints *a, const audit_fingerprints *b)
{
    const size_t starts[AUDIT_GROUP_COUNT] = {0, 4, 8, 12, 16};
    const size_t counts[AUDIT_GROUP_COUNT] = {4, 4, 4, 4, 2};
    audit_group_comparison result = {{true, true, true, true, true}};
    for (size_t group = 0; group < AUDIT_GROUP_COUNT; ++group) {
        for (size_t j = starts[group]; j < starts[group] + counts[group]; ++j) {
            result.equal[group] &= memcmp(a->fields[j], b->fields[j],
                                           AUDIT_DIGEST_BYTES) == 0;
        }
    }
    return result;
}

static bool groups_passed(const audit_group_comparison *groups)
{
    if (groups == NULL) {
        return true;
    }
    bool passed = true;
    for (size_t i = 0; i < AUDIT_GROUP_COUNT; ++i) {
        passed &= groups->equal[i];
    }
    return passed;
}

static void print_groups(const audit_group_comparison *groups)
{
    if (groups == NULL) {
        fputs("null", stdout);
        return;
    }
    putchar('{');
    for (size_t i = 0; i < AUDIT_GROUP_COUNT; ++i) {
        printf("%s\"%s\":%s", i == 0 ? "" : ",", group_names[i],
               json_bool(groups->equal[i]));
    }
    putchar('}');
}

static bool print_state(int case_id, int signature_id, const char *event,
                        const audit_checks *checks,
                        const audit_group_comparison *from_generated,
                        const audit_group_comparison *from_before_sign,
                        const bool *unique, const bool *verified)
{
    bool passed = checks_passed(checks) && groups_passed(from_generated)
        && groups_passed(from_before_sign) && (unique == NULL || *unique)
        && (verified == NULL || *verified);
    printf("{\"type\":\"state\",\"case_id\":%d,\"signature_id\":%d,"
           "\"event\":\"%s\",\"checks\":{"
           "\"ntru\":%s,\"public_ring\":%s,\"public_fft\":%s,"
           "\"integer_odd_sums\":%s,\"basis_fft\":%s,\"gso\":%s,"
           "\"beta\":%s,\"sigma\":%s,\"all_finite\":%s},"
           "\"unchanged_from_generated\":",
           case_id, signature_id, event,
           json_bool(checks->ntru), json_bool(checks->public_ring),
           json_bool(checks->public_fft), json_bool(checks->integer_odd_sums),
           json_bool(checks->basis_fft), json_bool(checks->gso),
           json_bool(checks->beta), json_bool(checks->sigma),
           json_bool(checks->all_finite));
    print_groups(from_generated);
    fputs(",\"unchanged_from_before_sign\":", stdout);
    print_groups(from_before_sign);
    printf(",\"unique_integer_key_so_far\":%s,\"signature_verified\":%s,"
           "\"passed\":%s}\n",
           unique == NULL ? "null" : json_bool(*unique),
           verified == NULL ? "null" : json_bool(*verified),
           json_bool(passed));
    fflush(stdout);
    return passed;
}

static bool parse_positive_count(const char *s, int max_value, int *out)
{
    char *end = NULL;
    errno = 0;
    long value = strtol(s, &end, 10);
    if (errno != 0 || end == s || *end != '\0' || value < 1 ||
        value > max_value) {
        return false;
    }
    *out = (int)value;
    return true;
}

static void public_message(uint8_t message[MSG_BYTES], int case_id,
                            int signature_id)
{
    /* Public deterministic messages; this does not seed any random generator. */
    for (size_t i = 0; i < MSG_BYTES; ++i) {
        message[i] = (uint8_t)(17U * (unsigned int)i + 23U);
    }
    message[0] = (uint8_t)case_id;
    message[1] = (uint8_t)signature_id;
}

int main(int argc, char **argv)
{
    int keys = 10;
    int signatures_per_key = 3;
    bool seen_keys_arg = false;
    bool seen_signatures_arg = false;
    for (int i = 1; i < argc; ++i) {
        if (strcmp(argv[i], "--keys") == 0 && !seen_keys_arg && i + 1 < argc) {
            seen_keys_arg = true;
            if (!parse_positive_count(argv[++i], AUDIT_MAX_KEYS, &keys)) {
                fputs("Invalid --keys count (expected 1..100).\n", stderr);
                return 2;
            }
        } else if (strcmp(argv[i], "--signatures") == 0
                   && !seen_signatures_arg && i + 1 < argc) {
            seen_signatures_arg = true;
            if (!parse_positive_count(argv[++i], AUDIT_MAX_SIGNATURES,
                                      &signatures_per_key)) {
                fputs("Invalid --signatures count (expected 1..100).\n", stderr);
                return 2;
            }
        } else {
            fputs("Usage: lifecycle_probe [--keys 1..100] "
                  "[--signatures 1..100]\n", stderr);
            return 2;
        }
    }

    printf("{\"type\":\"configuration\",\"schema_version\":1,\"keys\":%d,"
           "\"signatures_per_key\":%d,\"abs_tolerance\":1e-10,"
           "\"rel_tolerance\":1e-11,"
           "\"fingerprint\":\"SHAKE256-256-per-field\","
           "\"rng\":\"upstream-seed_rng-once\",\"n\":%d}\n",
           keys, signatures_per_key, ANTRAG_D);
    fflush(stdout);

    /* Preserve the original PRNG initialization and continuous random stream. */
    seed_rng();

    secret_key sk;
    public_key pk;
    signature signature_value;
    audit_fingerprints generated, before_sign, current;
    unsigned char previous_integer_keys[AUDIT_MAX_KEYS][AUDIT_DIGEST_BYTES];
    int key_count = 0;
    int signature_count = 0;
    int verified_signatures = 0;
    int events_count = 0;
    bool all_passed = true;

    for (int case_id = 1; case_id <= keys && all_passed; ++case_id) {
        /* Return value is a trial count; normal return establishes completion. */
        (void)keygen_full(&sk, &pk);
        ++key_count;
        fingerprint_fields(&sk, &generated);

        /* Detect repeats using an internal digest of the four integer hashes. */
        unsigned char integer_key[AUDIT_DIGEST_BYTES];
        shake256(integer_key, sizeof integer_key,
                 (const unsigned char *)generated.fields,
                 4 * AUDIT_DIGEST_BYTES);
        bool unique = true;
        for (int i = 0; i < case_id - 1; ++i) {
            unique &= memcmp(integer_key, previous_integer_keys[i],
                              AUDIT_DIGEST_BYTES) != 0;
        }
        memcpy(previous_integer_keys[case_id - 1], integer_key,
               AUDIT_DIGEST_BYTES);

        audit_checks checks = inspect_state(&sk, &pk);
        ++events_count;
        all_passed = print_state(case_id, 0, "generated", &checks,
                                  NULL, NULL, &unique, NULL);
        if (!all_passed) {
            break;
        }

        for (int call_id = 1; call_id <= signatures_per_key; ++call_id) {
            uint8_t message[MSG_BYTES];
            public_message(message, case_id, call_id);

            fingerprint_fields(&sk, &before_sign);
            audit_group_comparison from_generated =
                compare_fingerprints(&before_sign, &generated);
            checks = inspect_state(&sk, &pk);
            ++events_count;
            all_passed = print_state(case_id, call_id, "before_sign", &checks,
                                      &from_generated, NULL, NULL, NULL);
            if (!all_passed) {
                break;
            }

            sign(message, &sk, &signature_value);
            ++signature_count;
            fingerprint_fields(&sk, &current);
            from_generated = compare_fingerprints(&current, &generated);
            audit_group_comparison from_before =
                compare_fingerprints(&current, &before_sign);
            checks = inspect_state(&sk, &pk);
            ++events_count;
            all_passed = print_state(case_id, call_id, "after_sign", &checks,
                                      &from_generated, &from_before, NULL, NULL);
            if (!all_passed) {
                break;
            }

            bool verified = verify(message, &pk, &signature_value) == 1;
            if (verified) {
                ++verified_signatures;
            }
            fingerprint_fields(&sk, &current);
            from_generated = compare_fingerprints(&current, &generated);
            from_before = compare_fingerprints(&current, &before_sign);
            checks = inspect_state(&sk, &pk);
            ++events_count;
            all_passed = print_state(case_id, call_id, "after_verify", &checks,
                                      &from_generated, &from_before, NULL,
                                      &verified);
            if (!all_passed) {
                break;
            }
        }
    }

    printf("{\"type\":\"summary\",\"key_count\":%d,\"signature_count\":%d,"
           "\"verified_signatures\":%d,\"events_count\":%d,"
           "\"keys_requested\":%d,\"signatures_requested\":%d,"
           "\"all_passed\":%s}\n",
           key_count, signature_count, verified_signatures, events_count,
           keys, keys * signatures_per_key, json_bool(all_passed));
    return all_passed ? 0 : 1;
}
