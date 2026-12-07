#include "gav1/rate.h"
#include <math.h>
#define CHECK(x) do{if(!(x))return __LINE__;}while(0)
int main(void){
    uint16_t widths[]={16384,8192,32768,4096};
    double r=0.0;CHECK(gav1_rate_sum(widths,4,&r)==GAV1_OK&&r==6.0);
    widths[0]=0;r=9;CHECK(gav1_rate_sum(widths,4,&r)==GAV1_INVALID&&r==9);
    gav1_sparse_coeff c={32,0,{0}};
    gav1_rate_profile p={0};p.width_count=2;p.widths[0]=p.widths[1]=16384;p.entry[0][0].count=2;
    gav1_coeff_cost_result z={0};
    CHECK(gav1_coeff_cost(&c,&p,&z)==GAV1_OK&&z.bits==1&&z.symbols==1&&z.cul==0&&z.dc==0);
    p.widths[0]=16383;z.bits=77;CHECK(gav1_coeff_cost(&c,&p,&z)==GAV1_INVALID&&z.bits==77);
    return 0;
}
