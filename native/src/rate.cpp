#include "gav1/rate.h"
#include <array>
#include <cmath>
namespace {
const auto& rate_bits(){
    static constexpr std::array<double,32769> values{
#include "rate_bits.inc"
    };
    return values;
}
struct Sum {
    double hi{},lo{};
    void add(double x){
        double t=hi+x;
        if(std::abs(hi)>=std::abs(x))lo+=(hi-t)+x;
        else lo+=(x-t)+hi;
        hi=t;
    }
    double result()const{return lo!=0.0&&std::isfinite(lo)?hi+lo:hi;}
};
}
extern "C" gav1_status gav1_rate_sum(const uint16_t* widths,size_t n,double* out){
    if(!out||(!widths&&n)||n>3000000)return GAV1_INVALID;
    Sum s;auto& values=rate_bits();
    for(size_t i=0;i<n;i++){
        if(!widths[i]||widths[i]>32768)return GAV1_INVALID;
        s.add(values[widths[i]]);
    }
    *out=s.result();return GAV1_OK;
}
extern "C" gav1_status gav1_coeff_cost(const gav1_sparse_coeff* coeff,const gav1_rate_profile* p,gav1_coeff_cost_result* out){
    if(!coeff||!p||!out||!p->width_count||p->width_count>GAV1_RATE_TABLE_MAX)return GAV1_INVALID;
    std::array<gav1_coeff_row,GAV1_COEFF_ROWS_MAX> rows{};
    size_t n=0;uint8_t cul=0,dc=0;
    auto status=gav1_coeff_plan(coeff,p->skip,p->sign,p->inter,rows.data(),rows.size(),&n,&cul,&dc);
    if(status!=GAV1_OK)return status;
    Sum s;auto& values=rate_bits();
    for(size_t i=0;i<n;i++){
        auto& r=rows[i];
        if(r.field<0||r.field>=GAV1_RATE_FIELDS||r.context<0||r.context>=GAV1_RATE_CONTEXTS)return GAV1_INVALID;
        auto e=p->entry[r.field][r.context];
        if(e.count<2||e.count>32||e.offset>p->width_count||e.count>p->width_count-e.offset||r.symbol<0||r.symbol>=e.count)return GAV1_INVALID;
        // The entire selected CDF row must form a valid Q15 distribution.
        unsigned sum=0;
        for(unsigned k=0;k<e.count;k++){auto w=p->widths[e.offset+k];if(!w||w>32768)return GAV1_INVALID;sum+=w;}
        if(sum!=32768)return GAV1_INVALID;
        s.add(values[p->widths[e.offset+r.symbol]]);
    }
    *out={s.result(),uint16_t(n),cul,dc};return GAV1_OK;
}
