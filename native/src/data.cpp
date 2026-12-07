#include "gav1/data.h"
#include <algorithm>
#include <array>
#include <cstring>
#include <new>
#include <vector>
struct gav1_frame {
    gav1_frame_view view{};
    std::vector<uint8_t> pixels;
};
namespace {
constexpr std::array<int,16> scan32{0,1,32,64,33,2,3,34,65,96,128,97,66,35,4,5};
bool valid_tx(unsigned n){return n==16||n==32||n==64;}
int index(unsigned n,unsigned i){int s=std::min(n,32u);return scan32[i]/32*s+scan32[i]%32;}
bool valid_value(int v,unsigned i){int cap=i==0?1023:63;return v>=-cap&&v<=cap;}
}
extern "C" uint32_t gav1_data_abi_version(){return 1;}
extern "C" gav1_status gav1_frame_create(uint32_t w,uint32_t h,uint64_t epoch,const uint8_t *in,size_t len,gav1_frame **out){
    if(!out||*out||!in)return GAV1_INVALID;
    if(!((w==640&&h==384)||(w==1920&&h==1080)))return GAV1_UNSUPPORTED;
    if(len!=size_t(w)*h*3/2)return GAV1_INVALID;
    uint32_t ph=h==1080?1088:h;
    try{
        auto *f=new gav1_frame;
        try{f->pixels.resize(size_t(w)*ph*3/2);}catch(...){delete f;throw;}
        auto &v=f->view;v.visible_width=w;v.visible_height=h;v.padded_width=w;v.padded_height=ph;v.epoch=epoch;
        size_t src=0,dst=0;
        for(unsigned p=0;p<3;p++){
            size_t s=p?2:1,pw=w/s,vh=h/s,hh=ph/s,n=pw*vh;
            auto *d=f->pixels.data()+dst;
            std::memcpy(d,in+src,n);
            for(size_t j=vh;j<hh;j++)std::memcpy(d+j*pw,d+(vh-1)*pw,pw);
            v.plane[p]=d;v.stride[p]=pw;v.bytes[p]=pw*hh;
            src+=n;dst+=v.bytes[p];
        }
        *out=f;return GAV1_OK;
    }catch(const std::bad_alloc&){return GAV1_NO_MEMORY;}catch(...){return GAV1_INVALID;}
}
extern "C" gav1_status gav1_frame_get_view(const gav1_frame *f,gav1_frame_view *out){
    if(!f||!out)return GAV1_INVALID;
    *out=f->view;return GAV1_OK;
}
extern "C" void gav1_frame_destroy(gav1_frame *f){delete f;}
extern "C" gav1_status gav1_coeff_pack(uint16_t n,const int32_t *dense,size_t len,gav1_sparse_coeff *out){
    if(!valid_tx(n))return GAV1_UNSUPPORTED;
    size_t s=std::min<unsigned>(n,32);
    if(!dense||!out||len!=s*s)return GAV1_INVALID;
    gav1_sparse_coeff c{};c.tx_size=n;
    std::array<bool,1024> admitted{};
    for(unsigned i=0;i<16;i++){
        int p=index(n,i),v=dense[p];
        if(!valid_value(v,i))return GAV1_INVALID;
        admitted[p]=true;c.scan[i]=static_cast<int16_t>(v);
        if(v)c.eob=i+1;
    }
    for(size_t i=0;i<len;i++)if(!admitted[i]&&dense[i])return GAV1_INVALID;
    *out=c;return GAV1_OK;
}
extern "C" gav1_status gav1_coeff_unpack(const gav1_sparse_coeff *c,int32_t *dense,size_t len){
    if(!c||!dense)return GAV1_INVALID;
    unsigned n=c->tx_size;if(!valid_tx(n))return GAV1_UNSUPPORTED;
    size_t s=std::min(n,32u);
    if(len!=s*s||c->eob>16)return GAV1_INVALID;
    unsigned eob=0;
    for(unsigned i=0;i<16;i++){
        if(!valid_value(c->scan[i],i))return GAV1_INVALID;
        if(c->scan[i])eob=i+1;
    }
    if(eob!=c->eob)return GAV1_INVALID;
    std::fill(dense,dense+len,0);
    for(unsigned i=0;i<16;i++)dense[index(n,i)]=c->scan[i];
    return GAV1_OK;
}
