#include "gav1/entropy.h"
#include <algorithm>
#include <bit>
#include <stdexcept>
#include <vector>
#include <new>
namespace {
void need(bool b){if(!b)throw std::logic_error("entropy contract");}
unsigned cutoff(unsigned r,const uint16_t* c,unsigned n,int s){
    return s<0?r:(((r>>8)*((32768u-c[s])>>6))>>1)+4*(n-unsigned(s)-1);
}
// MSB-first bounded bit vector. Adding a small interval offset touches
// the tail and propagates carry only as far as needed; no big-int dependency.
void add(std::vector<uint8_t>& b,unsigned v){
    size_t p=b.size();
    while(v){need(p>0);--p;v+=b[p];b[p]=v&1;v>>=1;}
}
unsigned get(const std::vector<uint8_t>& b,size_t p,unsigned n){
    need(p+n<=b.size());unsigned v=0;
    for(unsigned i=0;i<n;i++)v=(v<<1)|b[p+i];
    return v;
}
}
extern "C" gav1_status gav1_entropy_encode(const gav1_symbol* s,size_t count,const uint16_t* cdf,size_t nc,uint8_t* payload,size_t cap,size_t* written,gav1_entropy_state* states){
    if(!s||!count||count>3000000||!cdf||!nc||!payload||!written||!states||cap<(15+13*count+7)/8)return GAV1_INVALID;
    try{
        std::vector<uint8_t> bits(15,0);bits.reserve(15+13*count+7);
        std::vector<gav1_entropy_state> st(count);
        unsigned range=32768;
        for(size_t i=0;i<count;i++){
            auto x=s[i];need(x.alphabet>=2&&x.alphabet<=32&&x.symbol<x.alphabet&&x.offset<=nc&&x.alphabet<=nc-x.offset);
            auto c=cdf+x.offset;need(c[x.alphabet-1]==32768&&c[0]>0);
            for(unsigned j=1;j<x.alphabet;j++)need(c[j]>c[j-1]);
            unsigned lower=cutoff(range,c,x.alphabet,x.symbol),upper=cutoff(range,c,x.alphabet,int(x.symbol)-1);
            need(upper>lower);unsigned width=upper-lower,shift=16-std::bit_width(width);
            need(shift<=13);add(bits,lower);bits.insert(bits.end(),shift,0);range=width<<shift;
            st[i]={uint32_t(bits.size()),uint16_t(range),0,uint8_t(shift)};
        }
        unsigned low=get(bits,bits.size()-15,15);
        unsigned delta=(16383u+32768u-low)%32768u;need(delta<range);add(bits,delta);
        size_t loaded=bits.size();
        for(auto& b:bits)b^=1;
        bits.resize((loaded+7)/8*8,0);
        unsigned value=32767u^get(bits,0,15);size_t pos=15;range=32768;
        for(size_t i=0;i<count;i++){
            auto x=s[i];auto c=cdf+x.offset;unsigned sym=0;
            while(sym<x.alphabet&&value<cutoff(range,c,x.alphabet,sym))++sym;
            need(sym==x.symbol);
            unsigned lower=cutoff(range,c,x.alphabet,sym);
            range=cutoff(range,c,x.alphabet,int(sym)-1)-lower;value-=lower;
            unsigned shift=16-std::bit_width(range);range<<=shift;
            value=get(bits,pos,shift)^(((value+1)<<shift)-1);pos+=shift;
            need(value<range&&range==st[i].range&&pos==st[i].loaded_bits);
            st[i].replay_value=uint16_t(value);
        }
        need(pos==loaded&&bits[pos-15]==1);
        for(size_t j=pos-14;j<bits.size();j++)need(!bits[j]);
        std::vector<uint8_t> out(bits.size()/8);
        for(size_t i=0;i<out.size();i++)out[i]=uint8_t(get(bits,i*8,8));
        need(out.size()>=2&&out.size()<=cap);
        std::copy(out.begin(),out.end(),payload);std::copy(st.begin(),st.end(),states);*written=out.size();return GAV1_OK;
    }catch(const std::bad_alloc&){return GAV1_NO_MEMORY;}catch(...){return GAV1_INVALID;}
}
