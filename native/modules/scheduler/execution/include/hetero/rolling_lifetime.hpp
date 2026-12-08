#pragma once
#include "hetero/mixed_frontier.hpp"
#include <map>
#include <stdexcept>
#include <algorithm>
namespace hetero {
// Whole-slot rolling lifetime compiler. The producer enumerates ALL
// potential route accesses in logical order, before admitting a new fragment.
// Reuse closes the old reader set; late old-version readers are rejected.
// Publication and retirement edges are proof obligations, not time estimates.
// Physical slot ownership remains the provider's responsibility.
class RollingLifetimeCompiler {
    struct Slot {
        ReplicaSlot binding;
        Id writer{};
        MixedPhase publication=MixedPhase::finished;
        std::map<Id,MixedPhase> readers;
    };
    std::map<uint64_t,Slot> slots_;
    std::map<ReplicaKey,uint64_t> locations_;
    std::map<std::pair<Id,Id>,MixedPhase> edges_;
    size_t slot_limit_,reader_limit_,edge_limit_,peak_{};
    static void need(bool ok,const char* m){if(!ok)throw std::logic_error(m);}
    static bool valid(const ReplicaSlot& b){
        return b.slot&&b.bytes&&b.replica.second&&b.replica.first.session&&b.replica.first.object&&b.replica.first.version;
    }
    static bool phase(MixedPhase p){return size_t(p)<3;}
    void edge(Id from,Id to,MixedPhase p){
        if(!from)return;
        need(from<to&&phase(p),"lifetime edge order");
        auto key=std::pair{from,to};
        auto [it,added]=edges_.emplace(key,p);
        if(!added&&size_t(it->second)<size_t(p))it->second=p;
        need(edges_.size()<=edge_limit_,"lifetime edge bound");
    }
public:
    RollingLifetimeCompiler(size_t slots,size_t readers,size_t edges=65536):
      slot_limit_(slots),reader_limit_(readers),edge_limit_(edges){
        need(slots&&slots<=4096&&readers&&readers<=4096&&edges&&edges<=65536,"lifetime limits");
    }
    // Initial versions are already physically published by the provider.
    void initial(ReplicaSlot b){
        need(valid(b)&&slots_.size()<slot_limit_&&!slots_.contains(b.slot)&&!locations_.contains(b.replica),"initial slot identity");
        slots_.emplace(b.slot,Slot{b,0,MixedPhase::finished,{}});locations_.emplace(b.replica,b.slot);
    }
    // Empty physical slots can be introduced on their first actual producer.
    // Subsequent writes must preserve the slot's storage and byte extent.
    void publish(ReplicaSlot b,Id writer,MixedPhase publication){
        need(valid(b)&&writer&&phase(publication)&&!locations_.contains(b.replica),"publication identity");
        auto it=slots_.find(b.slot);
        if(it==slots_.end()){
            need(slots_.size()<slot_limit_,"physical slot bound");
            slots_.emplace(b.slot,Slot{b,writer,publication,{}});
        }else{
            auto& s=it->second;
            need(b.bytes==s.binding.bytes&&b.replica.second==s.binding.replica.second&&
                 b.replica.first.session==s.binding.replica.first.session&&
                 b.replica.first>s.binding.replica.first&&writer>s.writer,"slot reuse identity");
            edge(s.writer,writer,s.publication);
            for(auto [id,p]:s.readers)edge(id,writer,p);
            locations_.erase(s.binding.replica);
            s={b,writer,publication,{}};
        }
        locations_.emplace(b.replica,b.slot);
    }
    void read(const ReplicaKey& replica,Id reader,MixedPhase last_read){
        need(reader&&phase(last_read)&&last_read!=MixedPhase::submitted&&locations_.contains(replica),"unknown or stale reader");
        auto& s=slots_.at(locations_.at(replica));
        need(reader>s.writer&&s.readers.size()<reader_limit_,"reader bound or order");
        need(s.readers.emplace(reader,last_read).second,"duplicate reader");
        peak_=std::max(peak_,s.readers.size());
        edge(s.writer,reader,s.publication);
    }
    // Semantic ordering is independent of replica lifetime. Strongest
    // required proof wins if two obligations address the same task pair.
    void dependency(Id from,Id to,MixedPhase p){need(from&&to,"semantic edge identity");edge(from,to,p);}
    std::vector<MixedEdge> take_edges(){
        std::vector<MixedEdge> out;out.reserve(edges_.size());
        for(auto [key,p]:edges_)out.push_back({key.first,key.second,p});
        edges_.clear();return out;
    }
    size_t slots()const noexcept{return slots_.size();}
    size_t reader_peak()const noexcept{return peak_;}
};
}
