/* Research fixture generator: genuine upstream keygen; deterministic SHAKE seed.
 * NEVER use these public-seed keys outside reproducible research experiments.
 */
#include "api.h"
#include "inner.h"
#include "randombytes.h"
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <stddef.h>
extern prng p;
static void seed_fixed(const char *label, unsigned i) {
    inner_shake256_context sc;
    unsigned char counter[4] = {i & 255, (i >> 8) & 255,
                               (i >> 16) & 255, (i >> 24) & 255};
    inner_shake256_init(&sc);
    inner_shake256_inject(&sc, (const unsigned char *)label, strlen(label));
    inner_shake256_inject(&sc, counter, sizeof counter);
    inner_shake256_flip(&sc);
    Zf(prng_init)(&p, &sc);
}
int main(int argc, char **argv) {
    unsigned count = argc > 2 ? strtoul(argv[2], 0, 10) : 200;
    const char *prefix = argc > 1 ? argv[1] : "keys";
    const char *seed = argc > 3 ? argv[3] : "antrag-coldboot-20261202-v1";
    char path[4096];
    snprintf(path, sizeof path, "%s.bin", prefix);
    FILE *out = fopen(path, "wb");
    if (!out) { perror(path); return 1; }
    fprintf(stderr, "sizeof(sk)=%zu sizeof(pk)=%zu n=%d q=%d alpha=%.17g\n",
            sizeof(secret_key), sizeof(public_key), ANTRAG_D, ANTRAG_Q, ANTRAG_ALPHA);
    for (unsigned i = 0; i < count; i++) {
        secret_key sk;
        public_key pk;
        memset(&sk, 0, sizeof sk); memset(&pk, 0, sizeof pk);
        seed_fixed(seed, i);
        int trials = keygen_full(&sk, &pk);
        if (fwrite(&sk, sizeof sk, 1, out) != 1 ||
            fwrite(pk.hint, sizeof pk.hint, 1, out) != 1 ||
            fwrite(&trials, sizeof trials, 1, out) != 1) {
            perror("fwrite"); return 1;
        }
        if ((i+1)%25 == 0) fprintf(stderr, "generated %u/%u\n", i+1, count);
    }
    fclose(out);
    return 0;
}
