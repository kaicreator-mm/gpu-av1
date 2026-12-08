#include "hetero/semantic_graph.hpp"
#include <array>
#include <iostream>
#include <stdexcept>
using namespace hetero;
namespace {unsigned checks=0;void need(bool v,const char* why){++checks;if(!v)throw std::runtime_error(why);}}
int main(){
    DataVersion in{1,1,1},l{1,2,1},r{1,3,1},out{1,4,1},other{1,5,1};
    std::array<DeclaredVersion,5> vs{{{in,8,VersionOrigin::external,false,false},
        {l,8,VersionOrigin::produced,false,true},{r,8,VersionOrigin::produced,false,true},
        {out,8,VersionOrigin::produced,true,false},{other,8,VersionOrigin::produced,true,false}}};
    Credits c{};c[Resource::cpu_lanes]=c[Resource::task_slots]=c[Resource::event_slots]=1;
    std::array<Capability,1> caps{{{10,1,10,1,DeviceKind::cpu,1,8,false,false,false,c}}};
    std::array<DataAccess,2> a{{{in,0,8,false},{l,0,8,true}}},b{{{in,0,8,false},{r,0,8,true}}},d{{{in,0,8,false},{other,0,8,true}}};
    std::array<DataAccess,3> z{{{l,0,8,false},{r,0,8,false},{out,0,8,true}}};
    std::array<Dependency,2> explicit_dep{{{1,DependencyKind::computed},{1,DependencyKind::computed}}};
    std::array<TaskDeclaration,4> ts{{{{3,10,9,2,explicit_dep,z,2},10,caps},
        {{1,10,9,1,{},a,1},10,caps},{{4,10,8,1,{},d,1},10,caps},{{2,10,0,0,{},b,1},10,caps}}};
    std::array<VersionAlias,1> aliases{{{19,in}}};
    GraphDeclarationView view{vs,ts,aliases};
    auto generated=generate_semantic_graph(view);
    need(generated.status==DeclarationStatus::valid&&generated.graph.has_value(),"generated graph");
    auto& g=*generated.graph;
    need(g.nodes.size()==4&&g.versions.size()==5&&g.aliases.size()==1,"owned descriptors");
    need(g.topological_order==std::vector<Id>{1,2,3,4},"stable topological order");
    need(g.edges.size()==4,"typed edge count");
    need(std::count_if(g.edges.begin(),g.edges.end(),[](auto e){return e.origin==SemanticEdgeOrigin::data_publication&&e.phase==DependencyKind::published;})==2,"two generated producer edges");
    need(std::count_if(g.edges.begin(),g.edges.end(),[](auto e){return e.origin==SemanticEdgeOrigin::commit_order&&e.from==1&&e.to==3;})==1,"commit-only ordering");
    need(std::count_if(g.edges.begin(),g.edges.end(),[](auto e){return e.origin==SemanticEdgeOrigin::explicit_dependency&&e.phase==DependencyKind::computed;})==1,"preserve phase dedup");
    need(std::none_of(g.edges.begin(),g.edges.end(),[](auto e){return e.from==4||e.to==4;}),"independent domain");
    need(g.nodes[2].accesses[0].data==l&&g.nodes[2].accesses[1].data==r,"preserve access ABI order");
    need(g.nodes[2].declaration().semantic.dependencies.size()==1,"canonical explicit dependencies");
    std::reverse(ts.begin(),ts.end());std::reverse(vs.begin(),vs.end());
    auto again=generate_semantic_graph(view);
    need(again.graph&&again.graph->edges==g.edges&&again.graph->topological_order==g.topological_order,"deterministic regeneration");
    auto copy=g;auto moved=std::move(copy);
    need(moved.nodes[0].declaration().semantic.accesses[0].data==in,"owned copy/move view");
    a[0].data={1,1,99};
    need(generate_semantic_graph(view).status==DeclarationStatus::access,"undeclared stale version");
    need(g.nodes[0].accesses[0].data==in,"snapshot independent of caller");
    a[0].data=in;
    a[0].data=out;
    auto bad=generate_semantic_graph(view);need(bad.status==DeclarationStatus::cycle&&!bad.graph,"reject cycle atomically");
    a[0].data=in;aliases[0].target={1,99,1};
    bad=generate_semantic_graph(view);need(bad.status==DeclarationStatus::alias&&!bad.graph,"reject invalid alias");
    aliases[0].target=in;
    b[1].bytes=4;need(generate_semantic_graph(view).status==DeclarationStatus::writer,"reject partial write");b[1].bytes=8;
    auto empty=view;empty.tasks={};need(generate_semantic_graph(empty).status==DeclarationStatus::bounds,"bounded nonempty");
    // Independent numeric reference interpreter over GENERATED graph only.
    // This is a semantic oracle, not actual Provider execution.
    std::map<DataVersion,uint64_t> values{{in,7}};
    for(Id id:g.topological_order){
        const auto& n=*std::find_if(g.nodes.begin(),g.nodes.end(),[&](const auto& x){return x.task==id;});
        uint64_t v=values.at(n.accesses[0].data);
        if(id==1)v*=2;else if(id==2)v+=3;else if(id==3)v+=values.at(n.accesses[1].data);else v+=1;
        values.emplace(n.accesses.back().data,v);
    }
    need(values.at(out)==24&&values.at(other)==8,"numeric oracle");
    std::cout<<"semantic graph: "<<checks<<" checks, nodes=4 edges=4 oracle=24,8\n";
}
