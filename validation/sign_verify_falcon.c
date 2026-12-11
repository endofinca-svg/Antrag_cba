#include <stdio.h>

#include "falcon.h"

enum { LOGN = 9 };

int main(void)
{
    shake256_context rng;
    uint8_t sk[FALCON_PRIVKEY_SIZE(LOGN)];
    uint8_t pk[FALCON_PUBKEY_SIZE(LOGN)];
    uint8_t sig[FALCON_SIG_PADDED_SIZE(LOGN)];
    /* Signing scratch space also fits Falcon-512 keygen and verification. */
    uint8_t tmp[FALCON_TMPSIZE_SIGNDYN(LOGN)];
    uint8_t message[] = "NTRU signature smoke test";
    size_t sig_len = sizeof sig;
    int status;

    status = shake256_init_prng_from_system(&rng);
    if (status != 0) {
        fprintf(stderr, "Falcon RNG initialization failed (%d)\n", status);
        return 1;
    }
    status = falcon_keygen_make(&rng, LOGN, sk, sizeof sk, pk, sizeof pk,
                               tmp, sizeof tmp);
    if (status != 0) {
        fprintf(stderr, "Falcon key generation failed (%d)\n", status);
        return 1;
    }
    status = falcon_sign_dyn(&rng, sig, &sig_len, FALCON_SIG_PADDED, sk, sizeof sk,
                             message, sizeof message - 1, tmp, sizeof tmp);
    if (status != 0) {
        fprintf(stderr, "Falcon signing failed (%d)\n", status);
        return 1;
    }
    status = falcon_verify(sig, sig_len, FALCON_SIG_PADDED, pk, sizeof pk,
                           message, sizeof message - 1, tmp, sizeof tmp);
    if (status != 0) {
        fprintf(stderr, "Original message failed Falcon verification (%d)\n", status);
        return 1;
    }
    message[0] ^= 1;
    status = falcon_verify(sig, sig_len, FALCON_SIG_PADDED, pk, sizeof pk,
                           message, sizeof message - 1, tmp, sizeof tmp);
    if (status != FALCON_ERR_BADSIG) {
        fprintf(stderr, "Expected Falcon to reject the modified message (%d)\n", status);
        return 1;
    }
    return 0;
}
