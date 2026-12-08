#include "hetero/semantic_window.hpp"
#include <array>
#include <iostream>
#include <stdexcept>
using namespace hetero;
namespace {unsigned checks=0;void need(bool v,const char* why){++checks;if(!v)throw std::runtime_error(why);}}
int main(){
    using W=WindowStatus;
    Credits c{};c[Resource::cpu_lanes]=c[Resource::task_slots]=c[Resource::event_slots]=1;
    std::array<Capability,1> caps{{{10,1,10,1,DeviceKind::cpu,1,8,false,false,false,c}}};
    DataVersion input{1,1,1},output{1,1,2};
    std::array<DeclaredVersion,2> vs{{{input,8,VersionOrigin::external,false,false},
        {output,8,VersionOrigin::produced,false,false}}};
    std::array<DataAccess,2> access{{{input,0,8,false},{output,0,8,true}}};
    std::array<TaskDeclaration,1> a{{{{1,10,7,1,{},access,1},10,caps}}};
    auto b=a;b[0].semantic.task=2;
    std::array<GraphDeclarationView,2> alternatives{{{{},a,{}},{{},b,{}}}};
    std::array<SemanticChoice,1> choices{{{1,alternatives,0}}};
    SealedExpansion e{{vs,{},{}},choices,true};
    auto x=expand_semantic_graph(e);need(x.graph&&x.graph->nodes.size()==1&&x.graph->nodes[0].task==1,"branch zero");
    choices[0].selected=1;x=expand_semantic_graph(e);need(x.graph&&x.graph->nodes[0].task==2,"branch one");
    choices[0].selected.reset();need(!expand_semantic_graph(e).graph,"unresolved decision");
    choices[0].selected=2;need(!expand_semantic_graph(e).graph,"invalid choice");
    choices[0].selected=0;e.sealed=false;need(!expand_semantic_graph(e).graph,"unsealed");
    e.sealed=true;
    std::array<SemanticChoice,2> duplicates{{choices[0],choices[0]}};
    auto dup=e;dup.choices=duplicates;need(!expand_semantic_graph(dup).graph,"duplicate choice");
    SemanticWindowCompiler stream(1);
    std::array<DataVersion,1> exports{output};
    need(stream.compile(2,e,exports).status==W::generation,"generation gap");
    auto first=stream.compile(1,e,exports);
    need(first.window&&first.window->required_predecessor==0&&first.window->exports[0].id==output,"first window");
    need(stream.compile(1,e,exports).status==W::generation,"replayed window");
    need(stream.compile(2,e,exports).status==W::stale_task,"reused task ID");
    a[0].semantic.task=3;a[0].semantic.sequence=2;
    need(stream.compile(2,e,exports).status==W::import,"old unexported input");
    vs[0].id=output;vs[1].id={1,1,3};access[0].data=vs[0].id;access[1].data=vs[1].id;
    exports[0]=vs[1].id;
    a[0].semantic.sequence=1;need(stream.compile(2,e,exports).status==W::commit_order,"stale commit");
    a[0].semantic.sequence=2;
    vs[0].bytes=16;need(stream.compile(2,e,exports).status==W::import,"mismatched imported extent");vs[0].bytes=8;
    vs[1].sealed_ephemeral=true;need(stream.compile(2,e,exports).status==W::export_version,"sealed export");
    vs[1].sealed_ephemeral=false;
    need(stream.generation()==1&&stream.tracked_objects()==1,"rejections atomic");
    auto second=stream.compile(2,e,exports);
    need(second.window&&second.window->required_predecessor==1&&second.window->graph.nodes[0].task==3,"exact prior export import");
    need(first.window->graph.nodes[0].task==1&&first.window->exports[0].id==output,"old snapshot immutable");
    for(Id gen=3;gen<=64;++gen){
        vs[0].id=vs[1].id;vs[1].id.version++;
        access[0].data=vs[0].id;access[1].data=vs[1].id;
        a[0].semantic.task=gen+1;a[0].semantic.sequence=gen;exports[0]=vs[1].id;
        auto w=stream.compile(gen,e,exports);
        need(w.window&&w.window->required_predecessor==gen-1&&stream.tracked_objects()==1,"bounded successive windows");
    }
    a[0].semantic.task=66;a[0].semantic.sequence=65;
    need(stream.compile(65,e,exports).status==W::import,"stale prior input");
    vs[0].id=vs[1].id;vs[1].id.version++;access[1].data=vs[1].id;exports[0]=vs[1].id;
    vs[0].id.session=2;access[0].data=vs[0].id;need(stream.compile(65,e,exports).status==W::session,"wrong session");
    vs[0].id.session=1;access[0].data=vs[0].id;
    need(stream.generation()==64,"last valid generation unchanged");
    auto last=stream.compile(65,e,exports);need(last.window&&last.window->required_predecessor==64,"retry valid window after rejection");
    std::cout<<"semantic windows: "<<checks<<" checks, 64 successive windows, one tracked object\n";
}
