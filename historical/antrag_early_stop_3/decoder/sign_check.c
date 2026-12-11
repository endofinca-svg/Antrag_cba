/* Functional check for locally generated/reconstructed experimental keys.
 * Original sign(), verify(), samplers, and PRNG are compiled unchanged.
 * The supplied test seed is used only for signature randomness.
 */
#include <stddef.h>
#include <stdint.h>
#include <stdlib.h>
#include <string.h>
#include <math.h>
#include "api.h"
#include "inner.h"

extern prng p;

size_t sign_check_object_size(void) { return sizeof(secret_key); }
size_t sign_check_signature_size(void) { return sizeof(signature); }
size_t sign_check_message_size(void) { return MSG_BYTES; }

/* Return a bitmask: 1 original verifies, 2 changed message is rejected,
 * 4 deliberately oversized signature is rejected. Negative values are errors.
 * Only already reconstructed, validated objects should reach this function.
 */
int sign_check_record(const uint8_t *object, size_t object_length,
                      const uint16_t *public_hint,
                      const uint8_t *message, size_t message_length,
                      const uint8_t *seed, size_t seed_length,
                      uint8_t *signature_out, double *norm_squared)
{
    if (object_length != sizeof(secret_key) || message_length != MSG_BYTES)
        return -1;
    secret_key *sk = malloc(sizeof(*sk));
    public_key *pk = calloc(1, sizeof(*pk));
    signature *sig = calloc(1, sizeof(*sig));
    signature *bad = calloc(1, sizeof(*bad));
    if (!sk || !pk || !sig || !bad) {
        free(sk); free(pk); free(sig); free(bad);
        return -2;
    }
    memcpy(sk, object, sizeof(*sk));
    for (size_t i=0; i<ANTRAG_D; ++i) {
        pk->hint[i] = public_hint[i];
        pk->h.coeffs[i].v = (double)public_hint[i];
    }
    FFT(&pk->h);
    inner_shake256_context sc;
    inner_shake256_init(&sc);
    inner_shake256_inject(&sc, seed, seed_length);
    inner_shake256_flip(&sc);
    Zf(prng_init)(&p, &sc);

    uint8_t original[MSG_BYTES], changed[MSG_BYTES];
    memcpy(original, message, MSG_BYTES);
    memcpy(changed, message, MSG_BYTES);
    changed[0] ^= 1;
    sign(original, sk, sig);
    int flags = verify(original, pk, sig) ? 1 : 0;
    if (!verify(changed, pk, sig)) flags |= 2;
    memcpy(bad, sig, sizeof(*bad));
    bad->s1.coeffs[0].v += 2.0 * ANTRAG_Q;
    if (!verify(original, pk, bad)) flags |= 4;
    if (norm_squared) {
        *norm_squared = 0.;
        for (size_t i=0; i<ANTRAG_D; ++i) {
            const double a=sig->s1.coeffs[i].v, b=sig->s2.coeffs[i].v;
            *norm_squared += a*a+b*b;
        }
    }
    if (signature_out) memcpy(signature_out, sig, sizeof(*sig));
    free(sk); free(pk); free(sig); free(bad);
    return flags;
}
