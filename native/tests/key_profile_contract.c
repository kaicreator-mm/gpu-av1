#include "gav1/key_profile.h"
#define CHECK(x) do{if(!(x))return __LINE__;}while(0)
int main(void){
    gav1_coeff_context a[2]={{4,2},{0,0}},l[2]={{1,1},{0,0}};
    uint8_t weights[4]={4,4,2,2};
    const gav1_rate_profile *p=0,*again=0;
    CHECK(gav1_key_profile(32,1,0,a,l,2,weights,&p)==GAV1_OK&&p&&p->skip==9&&p->sign==2&&!p->inter);
    CHECK(gav1_key_profile(32,2,0,a,l,2,weights,&again)==GAV1_OK&&again==p);
    CHECK(gav1_key_profile(32,0,1,a,l,1,0,&again)==GAV1_OK&&again->skip==5&&again->sign==0);
    p=again;
    CHECK(gav1_key_profile(16,0,0,a,l,1,0,&again)==GAV1_UNSUPPORTED&&again==p);
    CHECK(gav1_key_profile(64,0,0,a,l,1,0,&again)==GAV1_UNSUPPORTED&&again==p);
    a[0].cul_level=64;
    CHECK(gav1_key_profile(32,0,1,a,l,1,0,&again)==GAV1_INVALID&&again==p);
    a[0].cul_level=4;weights[0]=0;
    CHECK(gav1_key_profile(32,1,0,a,l,2,weights,&again)==GAV1_INVALID&&again==p);
    return 0;
}
