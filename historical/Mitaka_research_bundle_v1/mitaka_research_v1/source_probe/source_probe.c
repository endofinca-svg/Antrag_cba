#include <stdio.h>
#include <stddef.h>
#include <string.h>
#include <math.h>
#include "poly.h"
#include "precomp.h"
static double max(double a,double b){return a>b?a:b;}
int main(void){
 secret_key sk;precomp(&sk);
 double e20=0,e21=0,eg20=0,eg21=0,es1=0,es2=0;
 for(int j=0;j<MITAKA_D/2;j++){
  int k=j+MITAKA_D/2;double fr=sk.b10.coeffs[j].v,fi=sk.b10.coeffs[k].v,gr=sk.b11.coeffs[j].v,gi=sk.b11.coeffs[k].v;
  double S=fr*fr+fi*fi+gr*gr+gi*gi;
  e20=max(e20,max(fabs(sk.beta20.coeffs[j].v+gr/MITAKA_Q),fabs(sk.beta20.coeffs[k].v+gi/MITAKA_Q)));
  e21=max(e21,max(fabs(sk.beta21.coeffs[j].v-fr/MITAKA_Q),fabs(sk.beta21.coeffs[k].v-fi/MITAKA_Q)));
  eg20=max(eg20,max(fabs(sk.GSO_b20.coeffs[j].v+MITAKA_Q*gr/S),fabs(sk.GSO_b20.coeffs[k].v-MITAKA_Q*gi/S)));
  eg21=max(eg21,max(fabs(sk.GSO_b21.coeffs[j].v-MITAKA_Q*fr/S),fabs(sk.GSO_b21.coeffs[k].v+MITAKA_Q*fi/S)));
  es1=max(es1,fabs(sk.sigma1.coeffs[j].v*sk.sigma1.coeffs[j].v+R_SQUARE-SIGMA_SQUARE/S));
  es2=max(es2,fabs(sk.sigma2.coeffs[j].v*sk.sigma2.coeffs[j].v+R_SQUARE-SIGMA_SQUARE*S/(MITAKA_Q*MITAKA_Q)));
 }
 printf("{\"n\":%d,\"sizeof_fpr\":%zu,\"sizeof_poly\":%zu,\"sizeof_sk\":%zu,\"align_sk\":%zu,\"GSO_b1_identical\":%s,\"beta20_max_abs_error\":%.17g,\"beta21_max_abs_error\":%.17g,\"GSO20_max_abs_error\":%.17g,\"GSO21_max_abs_error\":%.17g,\"sigma1_identity_error\":%.17g,\"sigma2_identity_error\":%.17g}\n",MITAKA_D,sizeof(fpr),sizeof(poly),sizeof(secret_key),_Alignof(secret_key),memcmp(&sk.b10,&sk.GSO_b10,sizeof(poly))==0&&memcmp(&sk.b11,&sk.GSO_b11,sizeof(poly))==0?"true":"false",e20,e21,eg20,eg21,es1,es2);
 return 0;
}
