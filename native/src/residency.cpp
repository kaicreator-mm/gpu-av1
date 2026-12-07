#include "gav1/residency.hpp"
#include <algorithm>
#include <atomic>
#include <stdexcept>
namespace gav1 {
namespace {void need(bool b,const char* msg){if(!b)throw std::logic_error(msg);}size_t checked(size_t n){need(n&&n<=4096,"registry bound");return n;}
std::atomic<uint64_t> ids{1};
size_t loc(Location l){auto i=size_t(l);need(i<3,"location");return i;}}
Residency::Residency(size_t n,std::array<size_t,3> caps):slots_(checked(n)),caps_(caps),id_(ids.fetch_add(1)){need(id_!=0,"registry identity");}
Residency::Slot& Residency::get(Replica h){need(!failed_&&h.registry==id_&&h.slot<slots_.size(),"registry state");auto& s=slots_[h.slot];need(s.live&&s.gen==h.generation,"stale replica");return s;}
Replica Residency::reserve(DataId id,Location l,size_t b,uint64_t token){
    auto i=loc(l);need(!failed_&&id.session&&id.object&&id.version&&b&&token&&b<=caps_[i]-used_[i],"replica budget/identity");
    for(auto& s:slots_)if(s.live){
        need(s.info.token!=token,"duplicate allocation");
        if(s.info.data==id)need(s.info.location!=l&&s.info.bytes==b,"duplicate/mismatched replica");
    }
    for(uint32_t k=0;k<slots_.size();k++){auto& s=slots_[k];if(!s.live&&s.gen!=UINT64_MAX){
        ++s.gen;s.info={id,l,b,token};s.live=true;s.ready=false;s.event=0;s.readers={};used_[i]+=b;++live_;return {k,s.gen,id_};
    }}
    throw std::logic_error("registry slots");
}
Replica Residency::find(DataId id,Location l)const{
    need(!failed_,"registry poisoned");loc(l);
    for(uint32_t k=0;k<slots_.size();k++){auto& s=slots_[k];if(s.live&&s.info.data==id&&s.info.location==l)return {k,s.gen,id_};}
    throw std::logic_error("replica absent");
}
void Residency::publish(Replica h,uint64_t event){auto& s=get(h);need(!s.ready&&event,"producer completion");s.ready=true;s.event=event;}
ReplicaInfo Residency::begin_read(Replica h,uint64_t c){auto& s=get(h);need(s.ready&&c&&std::find(s.readers.begin(),s.readers.end(),c)==s.readers.end(),"read admission");auto it=std::find(s.readers.begin(),s.readers.end(),0);need(it!=s.readers.end(),"reader bound");*it=c;return s.info;}
void Residency::end_read(Replica h,uint64_t c){auto& s=get(h);need(c!=0,"consumer id");auto it=std::find(s.readers.begin(),s.readers.end(),c);need(it!=s.readers.end(),"unknown reader");*it=0;}
void Residency::retire(Replica h){auto& s=get(h);need(s.ready&&std::all_of(s.readers.begin(),s.readers.end(),[](auto x){return x==0;}),"unretired producer/readers");used_[loc(s.info.location)]-=s.info.bytes;s.live=false;--live_;}
}
