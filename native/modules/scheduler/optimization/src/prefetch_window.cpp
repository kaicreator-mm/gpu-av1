#include "hetero/prefetch_window.hpp"
#include <algorithm>
#include <map>
#include <set>
#include <tuple>
namespace hetero {
PrefetchWindow planned_prefetch_window(const PlanRequest& req,const ExecutionPlan& plan,size_t max_copies,uint64_t max_bytes){
    PrefetchWindow out;
    if(max_copies>1024||plan.steps.size()>1024||plan.epochs.size()>1024||
       req.tasks.size()>128||req.storage.size()>4096||req.devices.size()>4096||req.data.size()>4096||req.links.size()>4096){
        out.status=PrefetchStatus::budget;return out;
    }
    if(plan.status!=PlanStatus::ok||plan.steps.empty()||plan.epochs.empty())return out;
    std::map<Id,Location> storage;
    std::map<Id,Id> devices;
    std::set<Id> dma;
    std::set<std::tuple<Id,Id,Id,uint64_t>> links;
    std::map<Id,const PlanTask*> tasks;
    std::map<DataVersion,uint64_t> sizes;
    for(const auto& st:req.storage)if(!storage.emplace(st.id,st.location).second)return out;
    for(const auto& d:req.devices){
        if(!devices.emplace(d.id,d.storage).second)return out;
        if(d.kind==DeviceKind::dma)dma.insert(d.id);
    }
    for(const auto& l:req.links){
        if(!storage.contains(l.from)||!storage.contains(l.to)||l.from==l.to||!dma.contains(l.engine)||
           !links.emplace(l.from,l.to,l.engine,l.exact_bytes).second)return out;
    }
    for(const auto& d:req.data)if(!d.bytes||!sizes.emplace(d.version,d.bytes).second)return out;
    size_t accesses=0,edges=0,end=0;
    for(const auto& t:req.tasks){
        if(t.semantic.accesses.size()>4096-accesses||!tasks.emplace(t.semantic.task,&t).second)return out;
        accesses+=t.semantic.accesses.size();
    }
    std::vector<size_t> epoch(plan.steps.size());
    for(size_t e=0;e<plan.epochs.size();++e){
        const auto& ep=plan.epochs[e];
        if(ep.first_step!=end||ep.end_step<=end||ep.end_step>plan.steps.size())return out;
        for(size_t i=end;i<ep.end_step;++i)epoch[i]=e;
        end=ep.end_step;
    }
    if(end!=plan.steps.size())return out;
    // Each candidate must be an exact existing transfer with a
    // directly dependent consuming compute on its destination storage.
    // This is a prospect, not proof that overlap will occur.
    std::vector<size_t> consumer(plan.steps.size(),plan.steps.size());
    for(size_t i=0;i<plan.steps.size();++i){
        const auto& step=plan.steps[i];
        if(step.predecessors.size()>32768-edges)return out;
        edges+=step.predecessors.size();
        std::set<size_t> seen;
        for(auto p:step.predecessors){
            if(p>=i||!seen.insert(p).second)return out;
            const auto& copy=plan.steps[p];
            if(step.kind!=StepKind::compute||copy.kind!=StepKind::transfer||epoch[p]!=epoch[i])continue;
            if(!tasks.contains(step.task)||!devices.contains(step.device))return out;
            if(devices.at(step.device)!=copy.to)continue;
            const auto& a=tasks.at(step.task)->semantic.accesses;
            if(std::any_of(a.begin(),a.end(),[&](const auto& x){return !x.write&&x.data==copy.version;}))
                consumer[p]=std::min(consumer[p],i);
        }
    }
    for(size_t i=0;i<plan.steps.size();++i){
        const auto& st=plan.steps[i];
        if(st.kind!=StepKind::transfer)continue;
        if(!storage.contains(st.from)||!storage.contains(st.to)||st.from==st.to||
           !sizes.contains(st.version)||sizes.at(st.version)!=st.bytes||!dma.contains(st.device)||
           (!links.contains({st.from,st.to,st.device,st.bytes})&&!links.contains({st.from,st.to,st.device,0})))return {};
        if(!epoch[i]||consumer[i]==plan.steps.size()||storage.at(st.from)==Location::device||storage.at(st.to)!=Location::device)continue;
        if(out.copies.size()==max_copies||st.bytes>max_bytes-out.bytes){
            PrefetchWindow rejected;rejected.status=PrefetchStatus::budget;return rejected;
        }
        out.copies.push_back({i,epoch[i],consumer[i],st.bytes});out.bytes+=st.bytes;
    }
    out.status=out.copies.empty()?PrefetchStatus::no_change:PrefetchStatus::candidate;
    return out;
}
}
