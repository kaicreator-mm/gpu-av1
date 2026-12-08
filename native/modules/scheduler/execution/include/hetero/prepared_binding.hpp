#pragma once
#include "hetero/mixed_frontier.hpp"
#include <algorithm>
#include <stdexcept>
#include <set>
namespace hetero {
// Narrow rolling adapter: bind read-only, pre-resident, internally
// consumed compute routes. Caller supplies all access/slot declarations
// and certifies backing; this is not a second allocator or planner.
inline Credits prepared_charge(const MixedWork& w){
    Credits c=w.work;
    for(size_t k=0;k<c.v.size();++k){
        if(w.release.v[k]>UINT64_MAX-w.kept.v[k])throw std::logic_error("prepared charge overflow");
        c.v[k]=std::max(c.v[k],w.kept.v[k]+w.release.v[k]);
    }
    return c;
}
struct PreparedBinding {
    MixedWork primary;
    std::optional<MixedWork> alternative;
};
using PreparedCertificate=std::function<bool(const PlanStep&,const SemanticTask&)>;
inline PreparedBinding bind_prepared_compute(const PlanTask& task,Id primary_device,const Credits& caps,
                                             const MixedResolver& resolve,const PreparedCertificate& certify,bool terminal_device=false){
    auto need=[](bool ok,const char* m){if(!ok)throw std::logic_error(m);};
    need(valid_task(task.semantic)&&task.equivalence&&primary_device&&caps.valid()&&resolve&&certify&&
         !task.semantic.commit_domain&&!task.variants.empty()&&task.variants.size()<=8,"prepared task");
    for(auto a:task.semantic.accesses)need(!a.write,"prepared external write");
    for(auto d:task.semantic.dependencies)need(d.kind!=DependencyKind::committed,"prepared commit dependency");
    const Variant* primary=nullptr;const Variant* alternate=nullptr;
    std::set<std::pair<Id,Id>> seen;
    for(const auto& v:task.variants){
        const auto& c=v.capability;
        need(seen.emplace(c.device,c.implementation).second&&c.equivalence==task.equivalence&&
             (c.kind==DeviceKind::cpu||c.kind==DeviceKind::cuda)&&eligible(task.semantic,c,caps),"prepared variant");
        need((c.kind==DeviceKind::cpu)==bool(c.resources[Resource::cpu_lanes]),"prepared device charge");
        if(c.device==primary_device){need(!primary,"ambiguous primary");primary=&v;}
        else if(c.kind==DeviceKind::cuda){
            need(!alternate,"ambiguous alternative");alternate=&v;
        }else throw std::logic_error("unsupported alternative");
    }
    need(primary&&(!alternate||primary->capability.kind==DeviceKind::cpu),"prepared route direction");
    auto bind=[&](const Variant& v){
        const auto& c=v.capability;
        PlanStep s{StepKind::compute,task.semantic.task,c.device,c.implementation,0,0,c.resources,{}};
        need(certify(s,task.semantic),"uncertified prepared backing");
        auto w=resolve(s);
        need(w.id==s.task&&w.available&&w.launch&&bool(w.retained)==bool(w.consume)&&
             w.work.valid()&&w.kept.valid()&&w.release.valid()&&prepared_charge(w)==s.charge,"prepared resolver contract");
        // Opt-in terminal device operation: no externally consumable
        // intermediate version, no release callback or release credits.
        // Dynamic alternatives remain the existing retained contract.
        if(terminal_device&&c.kind==DeviceKind::cuda&&!w.retained){
            need(!alternate&&w.kept==Credits{}&&w.release==Credits{}&&bool(w.finalize)&&
                 w.work[Resource::device_bytes]&&w.work[Resource::event_slots],"prepared terminal device route");
        }else need((c.kind==DeviceKind::cuda)==bool(w.retained),"prepared retained route");
        return w;
    };
    auto p=bind(*primary);std::optional<MixedWork> a;
    if(alternate)a=bind(*alternate);
    return {std::move(p),std::move(a)};
}
// Bounded owner-side observations. Samples include submission, actual
// proof detection and final result transfer; not isolated kernel time.
// A small cold-start exploration is permitted only by the existing
// physical admission and pressure policy. No predicted result is a proof.
class PreparedCostBook {
    struct Sample{uint64_t n{},ema{};};
    Sample cpu_,device_;
public:
    void observe(bool device,uint64_t ns){
        if(!ns||ns>1000000000)throw std::logic_error("prepared observation range");
        auto& s=device?device_:cpu_;s.ema=s.n?(7*s.ema+ns)/8:ns;++s.n;
    }
    bool prefer(const Credits& allowed,const Credits& used)const{
        if(cpu_.n<8||device_.n<8)return true;
        uint64_t lanes=std::max<uint64_t>(1,allowed[Resource::cpu_lanes]);
        uint64_t waves=std::min<uint64_t>(8,used[Resource::cpu_lanes]/lanes+1);
        // Conservative CPU completion estimate (queue waves, no ready
        // backlog). GPU observation already includes result exchange.
        return device_.ema<=cpu_.ema*waves;
    }
    uint64_t samples(bool device)const{return (device?device_:cpu_).n;}
    uint64_t cost(bool device)const{return (device?device_:cpu_).ema;}
};
}
