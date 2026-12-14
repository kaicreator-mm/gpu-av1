#include "gav1/key_profile.h"
#include "gav1/native_quantizer.hpp"
#include <algorithm>
#include <array>
#include <iterator>
#include <type_traits>
namespace {
unsigned configured_q=208;
bool configured=false;
struct Row {uint16_t f,c,offset,count;};
struct Record {uint16_t family,skip,sign,inter;uint32_t row_offset,row_count,width_offset,width_count;};
namespace c0 {
#include "r8_qcontext0.inc"
}
namespace c1 {
#include "r8_qcontext1.inc"
}
namespace c2 {
#include "r8_qcontext2.inc"
}
#include "key_profiles.inc"
template<class Records,class Rows,class Widths>
auto make_profiles(const Records& records,const Rows& rows,const Widths& widths){
    return [&]{
        std::array<gav1_rate_profile,std::extent_v<Records>> out{};
        for(size_t i=0;i<out.size();i++){
            const auto& r=records[i];auto& z=out[i];
            z.skip=r.skip;z.sign=r.sign;z.inter=r.inter;z.width_count=r.width_count;
            std::copy_n(widths+r.width_offset,r.width_count,z.widths);
            for(uint32_t j=0;j<r.row_count;j++){auto a=rows[r.row_offset+j];z.entry[a.f][a.c]={a.offset,a.count};}
        }
        return out;
    }();
}
const auto& profiles(){
 static const auto p0=make_profiles(c0::records,c0::rows,c0::widths);
 static const auto p1=make_profiles(c1::records,c1::rows,c1::widths);
 static const auto p2=make_profiles(c2::records,c2::rows,c2::widths);
 static const auto p3=make_profiles(records,rows,widths);
 switch(gav1::native_qcontext()){case 0:return p0;case 1:return p1;case 2:return p2;default:return p3;}
}
}
static gav1_status choose_profile(uint16_t tx,uint8_t p,uint8_t split,bool inter,
    const gav1_coeff_context* a,const gav1_coeff_context* l,size_t n,const uint8_t* weights,const gav1_rate_profile** out){
    if(!a||!l||!out||p>2||split>1)return GAV1_INVALID;
    int family=-1;
    if(inter&&!p){
        if(n!=tx/16)return GAV1_UNSUPPORTED;
        if(split){if(tx==32)family=6;else if(tx==16)family=7;}
        else if(tx==64)family=0;else if(tx==32)family=5;
    }
    else if(split){if(p==0&&tx==32&&n==1)family=4;}
    else if(!p){if(tx==64&&n==2)family=0;else if(tx==32&&n==1)family=1;}
    else{if(tx==32&&n==2)family=2;else if(tx==16&&n==1)family=3;}
    if(family<0)return GAV1_UNSUPPORTED;
    int top=0,left=0,sign=0;bool nz_a=false,nz_l=false;
    for(size_t i=0;i<n;i++){
        for(size_t side=0;side<2;side++){
            auto v=side?l[i]:a[i];int w=weights?weights[side*n+i]:1;
            if(v.cul_level>63||v.dc_category>2||w<1||w>16)return GAV1_INVALID;
            sign+=w*((v.dc_category==2)-(v.dc_category==1));
            if(side){left=std::max(left,int(v.cul_level));nz_l|=v.cul_level||v.dc_category;}
            else{top=std::max(top,int(v.cul_level));nz_a|=v.cul_level||v.dc_category;}
        }
    }
    sign=sign<0?1:sign>0?2:0;
    int skip=0;
    if(split)skip=!(top||left)?1:!(top&&left)?2+int(std::max(top,left)>3):std::max(top,left)<=3?4:std::min(top,left)<=3?5:6;
    else if(p)skip=7+int(nz_a)+int(nz_l);
    const auto& q=profiles();
    for(size_t i=0;i<std::size(records);i++)if(records[i].family==family&&records[i].skip==skip&&records[i].sign==sign){*out=&q[i];return GAV1_OK;}
    return GAV1_INVALID;
}

extern "C" gav1_status gav1_key_profile(uint16_t tx,uint8_t p,uint8_t split,const gav1_coeff_context* a,const gav1_coeff_context* l,size_t n,const uint8_t* weights,const gav1_rate_profile** out){
    return choose_profile(tx,p,split,false,a,l,n,weights,out);
}
extern "C" gav1_status gav1_inter_profile(uint16_t tx,uint8_t p,uint8_t split,const gav1_coeff_context* a,const gav1_coeff_context* l,size_t n,const uint8_t* weights,const gav1_rate_profile** out){
    return choose_profile(tx,p,split,true,a,l,n,weights,out);
}

extern "C" gav1_status gav1_set_native_qindex(unsigned q){
    if(configured)return GAV1_INVALID;
    switch(q){case 8:case 32:case 56:case 80:case 104:case 128:case 152:case 176:case 192:case 208:case 232:case 252:break;default:return GAV1_INVALID;}
    configured_q=q;configured=true;return GAV1_OK;
}
extern "C" unsigned gav1_get_native_qindex(void){return configured_q;}
