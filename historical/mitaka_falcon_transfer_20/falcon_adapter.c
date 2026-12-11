/* Experimental I/O only. The reference numerical routines are unchanged.
 * Including keygen.c exposes its static NTRU solver to this translation unit.
 */
#include <stdint.h>
#include <stddef.h>
#include <stdlib.h>
#include <string.h>
#include "falcon.h"
#include "keygen.c"

size_t fa_sk_size(unsigned l) { return FALCON_PRIVKEY_SIZE(l); }
size_t fa_pk_size(unsigned l) { return FALCON_PUBKEY_SIZE(l); }
size_t fa_exp_size(unsigned l) { return FALCON_EXPANDEDKEY_SIZE(l); }
size_t fa_tmp_size(unsigned l) { return FALCON_TMPSIZE_EXPANDPRIV(l); }
size_t fa_fpr_size(void) { return sizeof(fpr); }
int fa_native(void) { return FALCON_FPNATIVE; }
int fa_fg_bits(unsigned l) { return Zf(max_fg_bits)[l]; }
size_t fa_payload_offset(uint8_t *expanded) {
    return ((uintptr_t)(expanded + 1) + 7u) / 8u * 8u - (uintptr_t)expanded;
}

int fa_generate(unsigned l, const uint8_t *seed, size_t seed_len,
                uint8_t *sk, uint8_t *pk, uint8_t *expanded,
                uint8_t *expansion_workspace, int8_t *coeff, uint16_t *h) {
    size_t n=(size_t)1<<l;
    uint8_t *tmp=calloc(1,FALCON_TMPSIZE_KEYGEN(l));
    if (!tmp) return -100;
    shake256_context rng;
    shake256_init_prng_from_seed(&rng,seed,seed_len);
    int r=falcon_keygen_make(&rng,l,sk,FALCON_PRIVKEY_SIZE(l),
             pk,FALCON_PUBKEY_SIZE(l),tmp,FALCON_TMPSIZE_KEYGEN(l));
    free(tmp);
    if (r) return r;
    memset(expanded,0,FALCON_EXPANDEDKEY_SIZE(l));
    memset(expansion_workspace,0,FALCON_TMPSIZE_EXPANDPRIV(l));
    r=falcon_expand_privkey(expanded,FALCON_EXPANDEDKEY_SIZE(l),
          sk,FALCON_PRIVKEY_SIZE(l),expansion_workspace,FALCON_TMPSIZE_EXPANDPRIV(l));
    if (r) return r;
    /* These are bytes actually left by falcon_expand_privkey() in caller tmp. */
    memcpy(coeff,expansion_workspace,4*n);
    return Zf(modq_decode)(h,l,pk+1,FALCON_PUBKEY_SIZE(l)-1) ? 0 : -101;
}

void fa_fft(double *a, unsigned l, int inverse) {
    size_t n=(size_t)1<<l;
    fpr *p=malloc(n*sizeof(*p));
    /* On this platform the native doubles and fpr words use binary64 storage. */
    memcpy(p,a,n*sizeof(*p));
    if (inverse) Zf(iFFT)(p,l); else Zf(FFT)(p,l);
    memcpy(a,p,n*sizeof(*p)); free(p);
}

int fa_solve(unsigned l,const int8_t *f,const int8_t *g,
             int8_t *coeff,uint16_t *h) {
    size_t n=(size_t)1<<l;
    uint32_t *tmp=calloc(8*n,sizeof(*tmp));
    if (!tmp) return -100;
    if (!Zf(compute_public)(h,f,g,l,(uint8_t*)tmp)) {free(tmp);return 0;}
    memcpy(coeff,f,n);memcpy(coeff+n,g,n);
    int r=solve_NTRU(l,coeff+2*n,coeff+3*n,f,g,127,tmp);
    free(tmp);return r;
}

int fa_expand(unsigned l,const int8_t *coeff,uint8_t *expanded) {
    size_t n=(size_t)1<<l;
    uint8_t *sk=calloc(1,FALCON_PRIVKEY_SIZE(l));
    uint8_t *tmp=calloc(1,FALCON_TMPSIZE_EXPANDPRIV(l));
    if (!sk || !tmp) {free(sk);free(tmp);return -100;}
    size_t u=1,v;sk[0]=(uint8_t)(0x50+l);
    for (int k=0;k<3;k++) {
        unsigned bits=k==2?Zf(max_FG_bits)[l]:Zf(max_fg_bits)[l];
        v=Zf(trim_i8_encode)(sk+u,FALCON_PRIVKEY_SIZE(l)-u,coeff+k*n,l,bits);
        if (!v) {free(sk);free(tmp);return -101;} u+=v;
    }
    memset(expanded,0,FALCON_EXPANDEDKEY_SIZE(l));
    int r=falcon_expand_privkey(expanded,FALCON_EXPANDEDKEY_SIZE(l),
                       sk,FALCON_PRIVKEY_SIZE(l),tmp,FALCON_TMPSIZE_EXPANDPRIV(l));
    free(sk);free(tmp);return r;
}

int fa_sign_check(unsigned l,const uint8_t *expanded,const uint16_t *h) {
    const uint8_t msg[]="joint inference transfer functional check";
    const uint8_t seed[]="fixed signer randomness, independent of key truth";
    uint8_t changed[sizeof(msg)];memcpy(changed,msg,sizeof(msg));changed[0]^=1;
    uint8_t *pk=calloc(1,FALCON_PUBKEY_SIZE(l));
    uint8_t *sig=calloc(1,FALCON_SIG_COMPRESSED_MAXSIZE(l));
    size_t ts=FALCON_TMPSIZE_SIGNTREE(l),tv=FALCON_TMPSIZE_VERIFY(l);
    uint8_t *tmp=calloc(1,ts>tv?ts:tv);
    if (!pk || !sig || !tmp) {free(pk);free(sig);free(tmp);return -100;}
    pk[0]=(uint8_t)l;
    if (!Zf(modq_encode)(pk+1,FALCON_PUBKEY_SIZE(l)-1,h,l)) {
        free(pk);free(sig);free(tmp);return -101;
    }
    shake256_context rng;shake256_init_prng_from_seed(&rng,seed,sizeof(seed));
    size_t len=FALCON_SIG_COMPRESSED_MAXSIZE(l);
    int r=falcon_sign_tree(&rng,sig,&len,FALCON_SIG_COMPRESSED,expanded,
                         msg,sizeof(msg),tmp,ts);
    int flags=0;
    if (!r) {
        if (!falcon_verify(sig,len,FALCON_SIG_COMPRESSED,pk,FALCON_PUBKEY_SIZE(l),
                           msg,sizeof(msg),tmp,tv)) flags|=1;
        if (falcon_verify(sig,len,FALCON_SIG_COMPRESSED,pk,FALCON_PUBKEY_SIZE(l),
                           changed,sizeof(changed),tmp,tv)) flags|=2;
        sig[0]^=0x80;
        if (falcon_verify(sig,len,FALCON_SIG_COMPRESSED,pk,FALCON_PUBKEY_SIZE(l),
                           msg,sizeof(msg),tmp,tv)) flags|=4;
    }
    free(pk);free(sig);free(tmp);return flags;
}
