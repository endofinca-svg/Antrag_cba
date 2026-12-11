/* Experimental reconstruction adapter: no resampling, no secret oracle.
 * The included reference source keeps its static expansion helpers unchanged.
 */
#include <stddef.h>
#include <stdint.h>
#include <stdlib.h>
#include <string.h>
#include "keygen.c"

static void expand_basis(secret_key *sk)
{
    const int8_t *ints[4] = {sk->f, sk->g, sk->F, sk->G};
    poly *polys[4] = {&sk->b10, &sk->b11, &sk->b20, &sk->b21};
    for (size_t k=0; k<4; ++k) {
        for (size_t i=0; i<ANTRAG_D; ++i)
            polys[k]->coeffs[i].v = (double)ints[k][i];
        FFT(polys[k]);
    }
    compute_GSO(sk);
    compute_sigma(sk);
    compute_beta_hat(sk);
}

static void export_basis(const secret_key *sk, int8_t *coefficients,
                         double *caches, uint8_t *object)
{
    const int8_t *ints[4] = {sk->f, sk->g, sk->F, sk->G};
    const poly *polys[14] = {
        &sk->b10, &sk->b11, &sk->b20, &sk->b21,
        &sk->GSO_b10, &sk->GSO_b11, &sk->GSO_b20, &sk->GSO_b21,
        &sk->beta10, &sk->beta11, &sk->beta20, &sk->beta21,
        &sk->sigma1, &sk->sigma2
    };
    if (coefficients)
        for (size_t k=0; k<4; ++k)
            memcpy(coefficients+k*ANTRAG_D, ints[k], ANTRAG_D);
    if (caches)
        for (size_t k=0; k<14; ++k)
            for (size_t i=0; i<ANTRAG_D; ++i)
                caches[k*ANTRAG_D+i] = polys[k]->coeffs[i].v;
    if (object)
        memcpy(object, sk, sizeof(*sk));
}

int bridge_expand(const int8_t *coefficients, double *caches, uint8_t *object)
{
    secret_key *sk = calloc(1, sizeof(*sk));
    if (!sk) return -1;
    int8_t *ints[4] = {sk->f, sk->g, sk->F, sk->G};
    for (size_t k=0; k<4; ++k)
        memcpy(ints[k], coefficients+k*ANTRAG_D, ANTRAG_D);
    expand_basis(sk);
    export_basis(sk, NULL, caches, object);
    free(sk);
    return 1;
}

int bridge_reconstruct(const int8_t *f, const int8_t *g, int8_t *coefficients,
                       double *caches, uint16_t *public_hint, uint8_t *object)
{
    secret_key *sk = calloc(1, sizeof(*sk));
    /* The uint32_t array also provides the alignment required by solve_NTRU. */
    uint32_t tmp[8*ANTRAG_D];
    uint16_t local_hint[ANTRAG_D];
    if (!sk) return -1;
    memcpy(sk->f, f, ANTRAG_D);
    memcpy(sk->g, g, ANTRAG_D);
    if (!Zf(compute_public)(local_hint, sk->f, sk->g, ANTRAG_LOG_D, (uint8_t*)tmp)) {
        free(sk); return 0;
    }
    int lim = (1 << (Zf(max_FG_bits)[ANTRAG_LOG_D]-1))-1;
    if (!Zf(solve_NTRU)(ANTRAG_LOG_D, sk->F, sk->G, sk->f, sk->g, lim, tmp)) {
        free(sk); return 0;
    }
    expand_basis(sk);
    export_basis(sk, coefficients, caches, object);
    if (public_hint) memcpy(public_hint, local_hint, sizeof(local_hint));
    free(sk);
    return 1;
}

size_t bridge_object_size(void) { return sizeof(secret_key); }

void bridge_offsets(size_t *offsets)
{
#define OFFSET(i, field) offsets[i] = offsetof(secret_key, field)
    OFFSET(0,f); OFFSET(1,g); OFFSET(2,F); OFFSET(3,G);
    OFFSET(4,b10); OFFSET(5,b11); OFFSET(6,b20); OFFSET(7,b21);
    OFFSET(8,GSO_b10); OFFSET(9,GSO_b11); OFFSET(10,GSO_b20); OFFSET(11,GSO_b21);
    OFFSET(12,beta10); OFFSET(13,beta11); OFFSET(14,beta20); OFFSET(15,beta21);
    OFFSET(16,sigma1); OFFSET(17,sigma2);
#undef OFFSET
}
