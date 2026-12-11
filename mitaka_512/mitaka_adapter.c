#include <stdint.h>
#include <stddef.h>
#include <stdlib.h>
#include <string.h>
#include <math.h>
#include <stdio.h>
#include "poly.h"
#include "api.h"
#include "precomp.h"
#include "randombytes.h"
/* Only suppress the original diagnostic printing; leave verification intact. */
#define printf(...) ((int)0)
#include "sign.c"
#undef printf

size_t ma_object_size(void) {return sizeof(secret_key);}
size_t ma_fpr_size(void) {return sizeof(fpr);}
void ma_offsets(size_t *o) {
#define O(i,x) o[i]=offsetof(secret_key,x)
 O(0,b10);O(1,b11);O(2,b20);O(3,b21);
 O(4,GSO_b10);O(5,GSO_b11);O(6,GSO_b20);O(7,GSO_b21);
 O(8,beta10);O(9,beta11);O(10,beta20);O(11,beta21);O(12,sigma1);O(13,sigma2);
#undef O
}
double ma_sigma_square(void) {return SIGMA_SQUARE;}
void ma_snapshot(double *raw_basis,uint8_t *object,uint16_t *h) {
 const double *a[4]={precomp_b10,precomp_b11,precomp_b20,precomp_b21};
 for(int k=0;k<4;k++) memcpy(raw_basis+k*MITAKA_D,a[k],MITAKA_D*sizeof(double));
 secret_key sk;precomp(&sk);memcpy(object,&sk,sizeof(sk));
 for(int i=0;i<MITAKA_D;i++) h[i]=(uint16_t)precomp_h[i];
}
void ma_fft(double *a,int inverse) {
 if(inverse) invFFT((poly*)a);else FFT((poly*)a);
}
void ma_set_key(const double *a,const uint16_t *h) {
 double *p[4]={precomp_b10,precomp_b11,precomp_b20,precomp_b21};
 for(int k=0;k<4;k++) memcpy(p[k],a+k*MITAKA_D,MITAKA_D*sizeof(double));
 for(int i=0;i<MITAKA_D;i++) precomp_h[i]=(double)h[i];
}
void ma_expand(const double *a,uint8_t *object) {
 secret_key sk;memset(&sk,0,sizeof(sk));
 poly *p[4]={&sk.b10,&sk.b11,&sk.b20,&sk.b21};
 for(int k=0;k<4;k++) {
  for(int i=0;i<MITAKA_D;i++) p[k]->coeffs[i].v=a[k*MITAKA_D+i];
  FFT(p[k]);
 }
 precomp_GSO(&sk);precomp_sigma(&sk);precomp_beta_hat(&sk);
 memcpy(object,&sk,sizeof(sk));
}
int ma_sign_check(const uint8_t *object,const uint16_t *h) {
 secret_key sk;memcpy(&sk,object,sizeof(sk));
 public_key pk;signature s;
 for(int i=0;i<MITAKA_D;i++) pk.h.coeffs[i].v=(double)h[i];
 FFT(&pk.h);
 uint8_t msg[MSG_BYTES]={0},changed[MSG_BYTES]={0};changed[0]=1;
 srand(26012026);seed_rng();
 sign(msg,&sk,&s);
 int flags=verify(msg,&pk,&s)?1:0;
 if(!verify(changed,&pk,&s))flags|=2;
 s.s1.coeffs[0].v=1e8;
 if(!verify(msg,&pk,&s))flags|=4;
 return flags;
}
