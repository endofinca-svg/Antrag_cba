#include <stdio.h>
#include <stdlib.h>
#include <time.h>

#include "api.h"
#include "randombytes.h"

#ifdef SMOKE_MITAKA
#include "precomp.h"
_Static_assert(MITAKA_D == 512, "This check requires Mitaka-512");
#else
_Static_assert(ANTRAG_D == 512, "This check requires Antrag-512");
#endif

int main(void)
{
    secret_key sk;
    public_key pk;
    signature sig;
    uint8_t message[MSG_BYTES] = "NTRU signature smoke test";

    srand((unsigned)time(NULL));
    seed_rng();
#ifdef SMOKE_MITAKA
    precomp(&sk);
    load_pk(&pk);
#else
    keygen_full(&sk, &pk);
#endif

    sign(message, &sk, &sig);
    if (!verify(message, &pk, &sig)) {
        fputs("Original message failed verification\n", stderr);
        return 1;
    }
    message[0] ^= 1;
    if (verify(message, &pk, &sig)) {
        fputs("Modified message passed verification\n", stderr);
        return 1;
    }
    return 0;
}
