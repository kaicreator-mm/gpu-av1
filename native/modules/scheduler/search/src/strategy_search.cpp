#include "hetero/strategy_search.hpp"
#include <algorithm>
#include <array>
#include <set>
namespace hetero {
namespace {
using M=SearchMetrics;
auto values(const M& m){return std::array<uint64_t,6>{m.estimated_ns,m.device_bytes,m.host_bytes,m.pinned_bytes,m.transfer_bytes,m.transfers};}
bool dominates(const M& a,const M& b){
    const auto x=values(a),y=values(b);bool less=false;
    for(size_t i=0;i<x.size();++i){if(x[i]>y[i])return false;less|=x[i]<y[i];}
    return less;
}
bool metrics(const PhysicalResult& p,M& m){
    if(p.status!=PhysicalStatus::valid||!p.request||p.plan.status!=PlanStatus::ok||!p.plan.estimated_ns)return false;
    m.estimated_ns=p.plan.estimated_ns;
    const auto& c=p.plan.resident;
    m.device_bytes=c[Resource::device_bytes];m.host_bytes=c[Resource::host_bytes];m.pinned_bytes=c[Resource::pinned_bytes];
    for(const auto& s:p.plan.steps)if(s.kind==StepKind::transfer){
        if(s.bytes>UINT64_MAX-m.transfer_bytes)return false;
        m.transfer_bytes+=s.bytes;++m.transfers;
    }
    return true;
}
bool fits(const M& m,const SearchGoal& g){
    return m.estimated_ns<=g.max_estimated_ns&&m.device_bytes<=g.max_device_bytes&&
        m.host_bytes<=g.max_host_bytes&&m.pinned_bytes<=g.max_pinned_bytes&&
        m.transfer_bytes<=g.max_transfer_bytes&&m.transfers<=g.max_transfers;
}
uint64_t objective(const M& m,SearchObjective g){
    switch(g){
    case SearchObjective::estimated_latency:return m.estimated_ns;
    case SearchObjective::device_residence:return m.device_bytes;
    case SearchObjective::host_residence:return m.host_bytes;
    case SearchObjective::transfer_bytes:return m.transfer_bytes;
    }
    return UINT64_MAX;
}
const PhysicalResult* locate(const SearchScopeResult& s,const SearchCandidate& c)noexcept{
    const auto& o=s.optimization;
    switch(c.transform){
    case SearchTransform::identity:return &o.registered.baseline;
    case SearchTransform::certified_edges:return o.edge_plan?&*o.edge_plan:nullptr;
    case SearchTransform::registered_group:
        for(const auto& g:o.registered.groups)
            if(g.rule==c.rule&&g.status==GroupPhysicalStatus::valid)return &g.physical;
        return nullptr;
    }
    return nullptr;
}
}
const PhysicalResult* SearchPortfolio::physical(size_t i)const noexcept{
    if(status!=SearchStatus::valid||i>=candidates.size())return nullptr;
    const auto& c=candidates[i];
    if(c.disposition!=SearchDisposition::eligible||c.scope>=scopes.size())return nullptr;
    return locate(scopes[c.scope],c);
}
SearchPortfolio search_portfolio(const SemanticGraph& graph,const HardwareProfileView& hw,
    const OptimizationInput& common,std::span<const SearchScope> scopes,const SearchGoal& goal){
    SearchPortfolio out;
    if(scopes.size()>search_max_scopes||common.max_groups>search_max_groups||common.max_removals>search_max_removals){
        out.status=SearchStatus::bounds;return out;
    }
    if(scopes.empty()||scopes.front().epoch_tasks!=common.limits.epoch_tasks)return out;
    switch(goal.objective){
    case SearchObjective::estimated_latency:case SearchObjective::device_residence:
    case SearchObjective::host_residence:case SearchObjective::transfer_bytes:break;
    default:return out;
    }
    std::set<size_t> windows;std::set<Id> pressures;
    for(const auto& s:scopes){
        if(!s.pressure||s.epoch_tasks>common.limits.tasks||!windows.insert(s.epoch_tasks).second||
           !pressures.insert(s.pressure).second)return out;
        if(s.queries.size()>4096||s.group_queries.size()>4096||s.copies.size()>4096||
           s.commit_queries.size()>4096||s.records.size()>4096||s.fallback.size()>4096){
            out.status=SearchStatus::bounds;return out;
        }
        auto match=[&](const auto& qs){return std::all_of(qs.begin(),qs.end(),[&](const auto& q){return q.query.key.pressure==s.pressure;});};
        if(!match(s.queries)||!match(s.group_queries)||!match(s.copies)||!match(s.commit_queries))return out;
    }
    for(const auto& s:scopes){
        auto in=common;
        in.limits.epoch_tasks=s.epoch_tasks;in.queries=s.queries;in.group_queries=s.group_queries;
        in.copies=s.copies;in.commit_queries=s.commit_queries;in.records=s.records;in.fallback=s.fallback;
        out.scopes.push_back({s.epoch_tasks,s.pressure,optimize_frontier(graph,hw,in)});
        const size_t scope=out.scopes.size()-1;
        const auto& o=out.scopes.back().optimization;
        auto add=[&](SearchTransform t,Id rule,bool no_change=false){
            SearchCandidate c{scope,t,rule};
            const auto* p=locate(out.scopes.back(),c);
            if(no_change)c.disposition=SearchDisposition::no_change;
            else if(p&&metrics(*p,c.metrics))c.disposition=fits(c.metrics,goal)?SearchDisposition::eligible:SearchDisposition::goal_excluded;
            out.candidates.push_back(c);
        };
        add(SearchTransform::identity,0);
        if(!scope&&out.candidates.front().disposition==SearchDisposition::rejected){
            out.status=SearchStatus::no_baseline;return out;
        }
        add(SearchTransform::certified_edges,0,o.edges.status==EdgeRewriteStatus::valid&&o.edges.certificates.empty());
        for(const auto& score:o.registered.scores)if(score.rule)add(SearchTransform::registered_group,score.rule);
    }
    for(size_t i=0;i<out.candidates.size();++i)
        if(out.candidates[i].disposition==SearchDisposition::eligible)out.ranked.push_back(i);
    if(out.ranked.empty()){out.status=SearchStatus::no_match;return out;}
    // Stable declared order: exact objective ties retain baseline when eligible.
    std::stable_sort(out.ranked.begin(),out.ranked.end(),[&](size_t a,size_t b){
        return objective(out.candidates[a].metrics,goal.objective)<objective(out.candidates[b].metrics,goal.objective);
    });
    for(auto i:out.ranked){
        bool dominated=false;
        for(auto j:out.ranked)if(i!=j&&dominates(out.candidates[j].metrics,out.candidates[i].metrics)){dominated=true;break;}
        if(!dominated)out.pareto.push_back(i);
    }
    out.selected=out.ranked.front();out.status=SearchStatus::valid;return out;
}
}
