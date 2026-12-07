#include "gav1/cpu_score_adapter.hpp"
#include <algorithm>
#include <cstring>
#include <dlfcn.h>
#include <stdexcept>
namespace gav1 {
namespace {void need(bool b,const char* m){if(!b)throw std::logic_error(m);}}
CpuScoreAdapter::CpuScoreAdapter(const char* path,std::span<CpuScoreWork> w){
    work_.reserve(w.size());for(auto& x:w)work_.push_back(&x);load(path);
}
CpuScoreAdapter::CpuScoreAdapter(const char* path,std::span<CpuScoreWork* const> slots):work_(slots.begin(),slots.end()){
    for(auto* x:work_)need(x,"null score slot");
    load(path);
}
void CpuScoreAdapter::load(const char* path){
    need(path&&!work_.empty(),"score adapter inputs");library_=dlopen(path,RTLD_NOW|RTLD_LOCAL);need(library_,"algorithm load");
    inverse_=reinterpret_cast<Inverse>(dlsym(library_,"inverse_native_on_cpu"));
    if(!inverse_){dlclose(library_);throw std::runtime_error("algorithm symbol");}
}
CpuScoreAdapter::~CpuScoreAdapter(){dlclose(library_);}
hetero::CpuImplementation CpuScoreAdapter::implementation(hetero::Id id){
    return {id,[this](int cpu,std::span<const hetero::DataAccess> a,std::span<const std::byte> b){execute(cpu,a,b);}};
}
void CpuScoreAdapter::execute(int cpu,std::span<const hetero::DataAccess> a,std::span<const std::byte> b){
    size_t index{};need(b.size()==sizeof index&&a.size()==1,"score request shape");std::memcpy(&index,b.data(),sizeof index);
    need(index<work_.size(),"score slot");
    auto& g=*work_[index];auto expected=g.identity.session?g.identity:hetero::DataVersion{1,index+1,1};
    need(a[0].data==expected&&a[0].write&&a[0].offset==0&&
         a[0].bytes==sizeof(CpuScoreWork),"score request identity");
    unsigned n=g.coeff[0].tx_size,len=n*n,s=std::min(n,32u);
    need(g.count>=1&&g.count<=2&&g.qindex==208&&(n==16||n==32||n==64)&&g.pixels==len,"score group");
    std::array<int,2*5123> in{};std::array<int,2*9218> out{};
    for(unsigned i=0;i<g.count;i++){
        auto* v=in.data()+i*5123;v[0]=n;v[1]=g.qindex;v[2]=i;
        need(g.coeff[i].tx_size==n&&g.coeff[i].eob>=2&&gav1_coeff_unpack(&g.coeff[i],v+3,s*s)==GAV1_OK,"score coeff");
        for(unsigned j=0;j<len;j++)v[1027+j]=g.prediction[j];
    }
    need(inverse_(in.data(),out.data(),g.count,cpu)==0,"score inverse");
    for(unsigned i=0;i<g.count;i++){
        auto* v=out.data()+i*9218;auto& r=g.result[i];r={};
        need(v[0]==int(i)&&v[1]>=0,"score identity");r.error=v[1];
        if(r.error){
            int e=r.error-1,axis=e/(64*4096),vec=(e%(64*4096))/4096,rem=e%4096;
            need(axis<=1&&vec<int(n)&&rem>=1&&(rem-1)/128>=2&&(rem-1)/128<=31,"score arithmetic rejection");continue;
        }
        r.pixels=len;
        for(unsigned j=0;j<len;j++){int x=v[5122+j];need(x>=0&&x<=255,"score pixel");r.recon[j]=x;int d=int(g.source[j])-x;r.sse+=d*d;}
    }
}
}
