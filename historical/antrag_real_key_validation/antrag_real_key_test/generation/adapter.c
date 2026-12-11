/* Experiment adapter. The original keygen_full and randombytes are unchanged.
 * The caller supplies independent recorded seed material to the original PRNG.
 */
#include "api.h"
#include "inner.h"
#include <stdint.h>
#include <stdlib.h>
#include <string.h>

extern prng p;

int generate_record(const uint8_t *seed, size_t seed_length,
                    int8_t coefficients[4 * ANTRAG_D],
                    double cache[14 * ANTRAG_D],
                    uint16_t public_hint[ANTRAG_D],
                    double public_fft[ANTRAG_D])
{
    inner_shake256_context sc;
    secret_key *sk = calloc(1, sizeof(*sk));
    public_key *pk = calloc(1, sizeof(*pk));
    if (sk == NULL || pk == NULL) {
        free(sk);
        free(pk);
        return -1;
    }
    inner_shake256_init(&sc);
    inner_shake256_inject(&sc, seed, seed_length);
    inner_shake256_flip(&sc);
    Zf(prng_init)(&p, &sc);
    int trials = keygen_full(sk, pk);
    const int8_t *integer_polys[4] = { sk->f, sk->g, sk->F, sk->G };
    const poly *float_polys[14] = {
        &sk->b10, &sk->b11, &sk->b20, &sk->b21,
        &sk->GSO_b10, &sk->GSO_b11, &sk->GSO_b20, &sk->GSO_b21,
        &sk->beta10, &sk->beta11, &sk->beta20, &sk->beta21,
        &sk->sigma1, &sk->sigma2
    };
    for (size_t k = 0; k < 4; ++k)
        memcpy(coefficients + k * ANTRAG_D, integer_polys[k], ANTRAG_D);
    for (size_t k = 0; k < 14; ++k)
        for (size_t i = 0; i < ANTRAG_D; ++i)
            cache[k * ANTRAG_D + i] = float_polys[k]->coeffs[i].v;
    for (size_t i = 0; i < ANTRAG_D; ++i) {
        public_hint[i] = pk->hint[i];
        public_fft[i] = pk->h.coeffs[i].v;
    }
    free(sk);
    free(pk);
    return trials;
}

size_t experiment_secret_key_size(void) { return sizeof(secret_key); }
unsigned experiment_dimension(void) { return ANTRAG_D; }
unsigned experiment_modulus(void) { return ANTRAG_Q; }
