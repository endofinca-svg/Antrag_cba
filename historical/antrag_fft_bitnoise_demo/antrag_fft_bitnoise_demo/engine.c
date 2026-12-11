/* Eight-dimensional demonstration only. Uniform prior on [-3,3]^8
 * conditioned on an odd coefficient sum. IEEE binary64 / eight-bit bytes.
 * Compile with the accompanying unmodified Antrag FFT sources.
 */
#include "inner.h"
#include <float.h>
#include <math.h>
#include <stdint.h>
#include <stdlib.h>
#include <string.h>

_Static_assert(sizeof(double) == 8 && DBL_MANT_DIG == 53,
    "This demonstration requires IEEE binary64");

typedef struct {
    uint64_t words[9];
    uint16_t integer_ones;
    uint16_t fft_ones;
} candidate;

static candidate *pool;
static size_t pool_size;

static unsigned bit_count(uint64_t word)
{
    return (unsigned)__builtin_popcountll(word);
}

void toy_encode(const int8_t coefficients[8], uint64_t words[9])
{
    fpr buffer[8];
    words[0] = 0;
    for (size_t j = 0; j < 8; ++j) {
        words[0] |= (uint64_t)(uint8_t)coefficients[j] << (8 * j);
        buffer[j] = fpr_of(coefficients[j]);
    }
    Zf(FFT)(buffer, 3);
    for (size_t j = 0; j < 8; ++j)
        memcpy(&words[j + 1], &buffer[j].v, sizeof(double));
}

int64_t toy_init_pool(void)
{
    const size_t capacity = 2882400;
    if (pool != NULL)
        return (int64_t)pool_size;
    pool = malloc(capacity * sizeof(*pool));
    if (pool == NULL)
        return -1;
    for (uint32_t code = 0; code < 5764801; ++code) {
        uint32_t remaining = code;
        int sum = 0;
        int8_t coefficients[8];
        for (size_t j = 0; j < 8; ++j) {
            coefficients[j] = (int8_t)(remaining % 7) - 3;
            sum += coefficients[j];
            remaining /= 7;
        }
        if (sum % 2 == 0)
            continue;
        candidate *item = &pool[pool_size++];
        toy_encode(coefficients, item->words);
        item->integer_ones = (uint16_t)bit_count(item->words[0]);
        unsigned ones = 0;
        for (size_t j = 1; j < 9; ++j)
            ones += bit_count(item->words[j]);
        item->fft_ones = (uint16_t)ones;
    }
    return (int64_t)pool_size;
}

size_t toy_count(void)
{
    return pool_size;
}

int toy_get_candidate(size_t index, int8_t coefficients[8], double fft[8])
{
    if (index >= pool_size)
        return -1;
    const candidate *item = &pool[index];
    if (coefficients != NULL) {
        for (size_t j = 0; j < 8; ++j) {
            unsigned byte = (unsigned)((item->words[0] >> (8 * j)) & 255);
            coefficients[j] = (int8_t)(byte < 128 ? (int)byte : (int)byte - 256);
        }
    }
    if (fft != NULL) {
        for (size_t j = 0; j < 8; ++j)
            memcpy(&fft[j], &item->words[j + 1], sizeof(double));
    }
    return 0;
}

/* mode 0 uses both observations, mode 1 the integer bytes, mode 2 FFT.
 * Returns the best candidate index, or -1 for invalid arguments/allocation.
 * gap is the best-minus-second log likelihood, with zero for an exact tie.
 * correct[0..7] are the posterior probabilities that each observed integer
 * byte is intact. correct[8..15] are the same for the eight double words.
 * All posteriors are conditional on the finite candidate set above.
 * Passing NULL for both correct and best_posterior skips the second pass.
 */
int64_t toy_infer(const uint64_t observation[9], double p01, double p10,
    int mode, double *gap, double correct[16], double *best_posterior)
{
    if (pool_size == 0 || p01 <= 0 || p01 >= 1 || p10 <= 0 || p10 >= 1
        || mode < 0 || mode > 2)
        return -1;
    const double alpha = log(p10 / (1 - p01));
    const double beta = log(((1 - p10) * (1 - p01)) / (p01 * p10));
    const int want_posterior = correct != NULL || best_posterior != NULL;
    double *scores = want_posterior ? malloc(pool_size * sizeof(*scores)) : NULL;
    if (want_posterior && scores == NULL)
        return -1;
    double best = -INFINITY, second = -INFINITY;
    size_t best_index = 0;
    for (size_t i = 0; i < pool_size; ++i) {
        const candidate *item = &pool[i];
        unsigned ones = 0, overlap = 0;
        if (mode != 2) {
            ones += item->integer_ones;
            overlap += bit_count(item->words[0] & observation[0]);
        }
        if (mode != 1) {
            ones += item->fft_ones;
            for (size_t j = 1; j < 9; ++j)
                overlap += bit_count(item->words[j] & observation[j]);
        }
        const double score = alpha * ones + beta * overlap;
        if (scores != NULL)
            scores[i] = score;
        if (score > best) {
            second = best;
            best = score;
            best_index = i;
        } else if (score > second) {
            second = score;
        }
    }
    if (gap != NULL)
        *gap = best - second;
    if (!want_posterior)
        return (int64_t)best_index;
    if (correct != NULL)
        memset(correct, 0, 16 * sizeof(*correct));
    double normalizer = 0;
    for (size_t i = 0; i < pool_size; ++i) {
        const double difference = scores[i] - best;
        if (difference < -745)
            continue;
        const double weight = exp(difference);
        normalizer += weight;
        if (correct == NULL)
            continue;
        const candidate *item = &pool[i];
        const uint64_t integer_difference = item->words[0] ^ observation[0];
        for (size_t j = 0; j < 8; ++j) {
            if (((integer_difference >> (8 * j)) & 255) == 0)
                correct[j] += weight;
            if (item->words[j + 1] == observation[j + 1])
                correct[j + 8] += weight;
        }
    }
    if (correct != NULL) {
        for (size_t j = 0; j < 16; ++j)
            correct[j] /= normalizer;
    }
    if (best_posterior != NULL)
        *best_posterior = 1 / normalizer;
    free(scores);
    return (int64_t)best_index;
}

void toy_free_pool(void)
{
    free(pool);
    pool = NULL;
    pool_size = 0;
}
