#include "hetero/epoch_slots.hpp"
#include <algorithm>
#include <map>
#include <set>
namespace hetero {
EpochSlotLayout make_epoch_slot_layout(const PlanRequest& r,const ExecutionPlan& plan){
    using Key=std::pair<DataVersion,Id>;
    using Pool=std::pair<Id,uint64_t>;
    EpochSlotLayout out;
    auto fail=[](EpochSlotStatus status){EpochSlotLayout x;x.status=status;return x;};
    if(plan.steps.size()>1024||plan.epochs.size()>1024||plan.retirements.size()>4096||
       r.data.size()>4096||r.storage.size()>4096||r.devices.size()>4096||r.tasks.size()>128)
        return fail(EpochSlotStatus::bounds);
    if(plan.status!=PlanStatus::ok||plan.steps.empty()||plan.epochs.empty())return out;
    std::map<DataVersion,uint64_t> sizes;
    std::map<Id,const PlanStorage*> stores;
    std::map<Id,Id> device_storage;
    std::map<Id,const PlanTask*> tasks;
    std::map<Key,const ReplicaRetirement*> retirements;
    size_t descriptors=0;
    for(const auto& d:r.data){
        if(!d.bytes||!sizes.emplace(d.version,d.bytes).second)return out;
        if(d.initial_locations.size()>4096-descriptors)return fail(EpochSlotStatus::bounds);
        descriptors+=d.initial_locations.size();
    }
    for(const auto& st:r.storage)if(!st.id||!stores.emplace(st.id,&st).second)return out;
    for(const auto& d:r.devices)if(!stores.contains(d.storage)||!device_storage.emplace(d.id,d.storage).second)return out;
    for(const auto& t:r.tasks){
        if(t.semantic.accesses.size()>4096-descriptors)return fail(EpochSlotStatus::bounds);
        descriptors+=t.semantic.accesses.size();
        if(!tasks.emplace(t.semantic.task,&t).second)return out;
    }
    size_t obligations=0;
    for(const auto& a:plan.retirements){
        if(!sizes.contains(a.version)||!stores.contains(a.storage)||
           !retirements.emplace(Key{a.version,a.storage},&a).second)return out;
        if(a.after.size()>32768-obligations)return fail(EpochSlotStatus::bounds);
        obligations+=a.after.size();
        std::set<size_t> seen;
        for(auto i:a.after)if(i>=plan.steps.size()||!seen.insert(i).second)return out;
    }
    std::map<Key,size_t> assigned;
    std::set<Key> live;
    std::map<Pool,std::vector<uint64_t>> free;
    std::map<Id,uint64_t> allocated;
    auto assign=[&](Key k){
        if(!retirements.contains(k)||assigned.contains(k)||!sizes.contains(k.first)||!stores.contains(k.second))return false;
        auto bytes=sizes.at(k.first);auto& pool=free[{k.second,bytes}];
        uint64_t slot;
        if(!pool.empty()){slot=pool.back();pool.pop_back();++out.reuses;}
        else{
            if(out.slots>=4096)return false;
            slot=++out.slots;
            auto& n=allocated[k.second];
            if(bytes>stores.at(k.second)->bytes-n)return false;
            n+=bytes;
            auto charge=[&](Resource res){auto& v=out.footprint[res];if(bytes>UINT64_MAX-v)return false;v+=bytes;return true;};
            auto loc=stores.at(k.second)->location;
            if(!charge(loc==Location::device?Resource::device_bytes:Resource::host_bytes)||
               (loc==Location::pinned&&!charge(Resource::pinned_bytes)))return false;
        }
        assigned.emplace(k,out.bindings.size());live.insert(k);
        out.bindings.push_back({k.first,k.second,slot,bytes});return true;
    };
    for(const auto& d:r.data)for(auto st:d.initial_locations)if(!assign({d.version,st}))return fail(EpochSlotStatus::invalid);
    size_t end=0,releases=0;
    for(const auto& ep:plan.epochs){
        if(ep.first_step!=end||ep.end_step<=end||ep.end_step>plan.steps.size())return fail(EpochSlotStatus::invalid);
        for(size_t i=end;i<ep.end_step;++i){
            const auto& st=plan.steps[i];
            if(st.kind==StepKind::transfer){if(!assign({st.version,st.to}))return fail(EpochSlotStatus::invalid);}
            else if(st.kind==StepKind::compute){
                if(!tasks.contains(st.task)||!device_storage.contains(st.device))return fail(EpochSlotStatus::invalid);
                for(const auto& a:tasks.at(st.task)->semantic.accesses)if(a.write&&!assign({a.data,device_storage.at(st.device)}))return fail(EpochSlotStatus::invalid);
            }
        }
        if(ep.release.size()>4096-releases)return fail(EpochSlotStatus::bounds);
        releases+=ep.release.size();
        for(auto k:ep.release){
            if(!live.contains(k)||!retirements.contains(k))return fail(EpochSlotStatus::invalid);
            const auto& a=retirements.at(k)->after;
            if(!std::all_of(a.begin(),a.end(),[&](size_t i){return i<ep.end_step;}))return fail(EpochSlotStatus::invalid);
            live.erase(k);const auto& b=out.bindings.at(assigned.at(k));
            free[{k.second,b.bytes}].push_back(b.slot);
        }
        end=ep.end_step;
    }
    if(end!=plan.steps.size()||!live.empty()||assigned.size()!=retirements.size())return fail(EpochSlotStatus::invalid);
    if(out.footprint!=plan.resident)return fail(EpochSlotStatus::unsupported);
    out.status=EpochSlotStatus::valid;return out;
}
}
