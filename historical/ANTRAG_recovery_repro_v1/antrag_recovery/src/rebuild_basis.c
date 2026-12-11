/* Rebuild a signing key from supplied f,g only. Public-seed research fixture. */
#include "api.h"
#include "inner.h"
#include "randombytes.h"
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
/* Include upstream implementation to access its cache-expansion routines.
 * Build excludes the separately compiled keygen.c, so definitions remain unique. */
#include "keygen.c"
extern prng p;
static void seed_fixed(unsigned i) {
    inner_shake256_context sc;
    const char label[]="antrag-rebuild-sign-validation-v1";
    unsigned char counter[4]={i&255,(i>>8)&255,(i>>16)&255,(i>>24)&255};
    inner_shake256_init(&sc);
    inner_shake256_inject(&sc,(const unsigned char*)label,sizeof label-1);
    inner_shake256_inject(&sc,counter,4);
    inner_shake256_flip(&sc);
    Zf(prng_init)(&p,&sc);
}
int main(int argc,char **argv) {
    if(argc!=3){fprintf(stderr,"usage: rebuild_basis fg_input.bin expanded_output.bin\n");return 2;}
    FILE *in=fopen(argv[1],"rb"),*out=fopen(argv[2],"wb");
    if(!in||!out){perror("fopen");return 2;}
    unsigned index=0;
    while(1){
        secret_key sk; public_key pk; signature sig;
        uint8_t tmp[32*ANTRAG_D],message[MSG_BYTES];
        memset(&sk,0,sizeof sk);memset(&pk,0,sizeof pk);
        size_t got=fread(sk.f,1,ANTRAG_D,in);
        if(got==0)break;
        if(got!=ANTRAG_D||fread(sk.g,1,ANTRAG_D,in)!=ANTRAG_D)return 3;
        int lim=(1 << (Zf(max_FG_bits)[ANTRAG_LOG_D]-1))-1;
        int solved=Zf(solve_NTRU)(ANTRAG_LOG_D,sk.F,sk.G,sk.f,sk.g,lim,(uint32_t*)tmp);
        if(!solved){fprintf(stderr,"solve_NTRU failed at %u\n",index);return 4;}
        if(!Zf(compute_public)(pk.hint,sk.f,sk.g,ANTRAG_LOG_D,tmp))return 5;
        for(int i=0;i<ANTRAG_D;i++){
            sk.b10.coeffs[i].v=sk.f[i];sk.b11.coeffs[i].v=sk.g[i];
            sk.b20.coeffs[i].v=sk.F[i];sk.b21.coeffs[i].v=sk.G[i];
            pk.h.coeffs[i].v=pk.hint[i];
        }
        FFT(&sk.b10);FFT(&sk.b11);FFT(&sk.b20);FFT(&sk.b21);FFT(&pk.h);
        compute_GSO(&sk);compute_sigma(&sk);compute_beta_hat(&sk);
        seed_fixed(index);
        for(int j=0;j<MSG_BYTES;j++)message[j]=(unsigned char)(index+37*j);
        sign(message,&sk,&sig);
        int valid=verify(message,&pk,&sig);
        if(fwrite(&sk,sizeof sk,1,out)!=1||fwrite(pk.hint,sizeof pk.hint,1,out)!=1||
           fwrite(&valid,sizeof valid,1,out)!=1)return 6;
        index++;
    }
    fclose(in);fclose(out);fprintf(stderr,"Rebuilt and signed with %u keys\n",index);return 0;
}
