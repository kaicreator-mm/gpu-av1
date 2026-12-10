#include "gav1/mixed_raster.hpp"
#include <algorithm>
#include <set>
#include <stdexcept>
namespace gav1 {
using namespace hetero;
namespace {void need(bool ok,const char* s){if(!ok)throw std::runtime_error(s);}}
MixedRasterReceipt execute_mixed_raster(const SemanticWindow& window,const InterFrontier& f,
    std::span<const Id> ids,const HostSnapshot& host,const ResourceProfile& profile){
    const auto& g=window.graph;
    need(f.split_rd&&!f.finalization&&f.tasks.size()==ids.size()&&g.nodes.size()==ids.size()&&
        (ids.size()==2||ids.size()==4||(f.numeric_group&&(ids.size()==6||ids.size()==8)))&&g.aliases.empty(),"mixed raster boundary");
    std::set<Id> completed;
    std::vector<InterStageTask> rd_tasks;
    std::vector<Id> rd_ids;
    for(size_t i=0;i<ids.size();i+=2){
        const auto& numeric=f.tasks[i];const auto& rd=f.tasks[i+1];
        auto it=std::find_if(g.nodes.begin(),g.nodes.end(),[&](auto& n){return n.task==ids[i];});
        need(numeric.stage==InterStage::numeric&&!numeric.commit&&rd.stage==InterStage::rd_context&&rd.commit&&
            numeric.ordinal==rd.ordinal&&it!=g.nodes.end()&&it->dependencies.empty()&&!it->commit_domain&&
            std::none_of(it->accesses.begin(),it->accesses.end(),[](auto& a){return a.write;}),"independent actual numeric phase");
        // This call executes actual anchor/draft, generated inverse
        // provider batch (if any), and actual candidate assembly. No
        // enclosing checked executor is active. Owner scope remains live.
        if(!f.numeric_group){numeric.run();need(completed.insert(ids[i]).second,"once numeric completion");}
        rd_tasks.push_back(rd);rd_ids.push_back(ids[i+1]);
    }
    if(f.numeric_group){
        // All group members have been checked as independent, immutable
        // numeric work. Only completion of the whole actual group releases RD.
        f.numeric_group();
        for(size_t i=0;i<ids.size();i+=2)need(completed.insert(ids[i]).second,"once grouped numeric completion");
    }
    auto nodes=g.nodes;
    nodes.erase(std::remove_if(nodes.begin(),nodes.end(),[&](auto& n){return completed.contains(n.task);}),nodes.end());
    std::vector<TaskDeclaration> declarations;
    for(auto& n:nodes){
        auto pos=std::find(rd_ids.begin(),rd_ids.end(),n.task);
        need(pos!=rd_ids.end(),"actual RD identity");
        size_t j=size_t(pos-rd_ids.begin()),removed=0;
        n.dependencies.erase(std::remove_if(n.dependencies.begin(),n.dependencies.end(),[&](auto d){
            if(!completed.contains(d.task))return false;
            need(d.task==ids[2*j]&&d.kind==DependencyKind::computed,"only proved numeric predecessor removed");
            ++removed;return true;
        }),n.dependencies.end());
        need(removed==1,"exact numeric predecessor");
        declarations.push_back(n.declaration());
    }
    auto projected=generate_semantic_graph({g.versions,declarations,{}});
    need(bool(projected.graph),"generated RD-only graph");
    std::vector<SemanticEdge> edges;
    for(auto& e:g.edges)if(!completed.contains(e.from)&&!completed.contains(e.to))edges.push_back(e);
    need(projected.graph->edges==edges,"unchanged actual RD dependency");
    SemanticWindow rd_window{window.generation,window.required_predecessor,std::move(*projected.graph),window.exports};
    InterFrontier rd_frontier{f.source_bytes,f.reference_bytes,rd_tasks,false,f.bindings,true};
    auto receipt=execute_cpu_raster(rd_window,rd_frontier,rd_ids,host,profile);
    need(receipt.normative_commits==rd_ids.size()&&receipt.computes==rd_ids.size(),"all actual RD committed");
    return {receipt,completed.size()};
}
}
