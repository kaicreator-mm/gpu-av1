#include "hetero/graph_declaration.hpp"
#include <array>
#include <iostream>
#include <stdexcept>
using namespace hetero;
namespace {unsigned checks=0;void check(bool ok,const char* why){++checks;if(!ok)throw std::runtime_error(why);}}
int main(){
    using S=DeclarationStatus;
    DataVersion in{1,1,1},left{1,2,1},right{1,3,1},out{1,4,1};
    std::array<DeclaredVersion,4> versions{{
        {in,8,VersionOrigin::external,false,false},
        {left,8,VersionOrigin::produced,false,true},
        {right,8,VersionOrigin::produced,false,true},
        {out,8,VersionOrigin::produced,true,false}}};
    Credits c{};c[Resource::cpu_lanes]=1;c[Resource::task_slots]=1;c[Resource::event_slots]=1;
    std::array<Capability,2> variants{{{10,1,10,1,DeviceKind::cpu,1,8,false,true,false,c},
        {10,2,10,2,DeviceKind::cuda,1,8,false,true,false,c}}};
    variants[1].resources[Resource::cpu_lanes]=0;variants[1].resources[Resource::device_bytes]=16;
    std::array<DataAccess,2> a{{{in,0,8,false},{left,0,8,true}}}, b{{{in,0,8,false},{right,0,8,true}}};
    std::array<DataAccess,3> r{{{left,0,8,false},{right,0,8,false},{out,0,8,true}}};
    std::array<TaskDeclaration,3> tasks{{
        {{1,10,0,0,{},a,2},10,variants},{{2,10,0,0,{},b,2},10,variants},
        {{3,10,1,1,{},r,2},10,variants}}};
    std::array<VersionAlias,2> aliases{{{11,in},{12,in}}};
    GraphDeclarationView g{versions,tasks,aliases};
    auto expect=[&](S s,const char* why){check(validate_declaration(g)==s,why);};
    expect(S::valid,"fanout and reduction");
    check(resolve_alias(g,11)==in&&resolve_alias(g,12)==in,"canonical alias");
    check(!resolve_alias(g,13),"missing alias");
    aliases[1].name=11;expect(S::alias,"duplicate alias");check(!resolve_alias(g,11),"ambiguous alias");aliases[1].name=12;
    aliases[1].target={1,99,1};expect(S::alias,"unknown target");aliases[1].target=in;
    versions[3].sealed_ephemeral=true;expect(S::version,"observable retirement");versions[3].sealed_ephemeral=false;
    versions[2].id=left;expect(S::version,"duplicate version");versions[2].id=right;
    r[0].offset=5;r[0].bytes=4;expect(S::access,"read out of bounds");r[0]={left,2,4,false};expect(S::valid,"bounded read subrange");r[0]={left,0,8,false};
    a[1].bytes=4;expect(S::writer,"partial writer");a[1].bytes=8;
    a[1].data=in;expect(S::writer,"write external");a[1].data=left;
    b[1].data=left;expect(S::writer,"two writers");b[1].data=right;
    b[1].write=false;expect(S::writer,"missing producer");b[1].write=true;
    a[0].data=left;expect(S::writer,"own unpublished version");a[0].data=in;
    variants[1].equivalence=99;expect(S::capability,"mismatched equivalence");variants[1].equivalence=10;
    variants[1].kind=DeviceKind::io;expect(S::capability,"reserved IO");variants[1].kind=DeviceKind::cuda;
    variants[1].device=1;variants[1].implementation=1;expect(S::capability,"duplicate implementation");variants[1].device=2;variants[1].implementation=2;
    tasks[0].semantic.task=2;expect(S::task,"duplicate task");tasks[0].semantic.task=1;
    std::array<Dependency,1> dep{{{99,DependencyKind::computed}}};
    tasks[0].semantic.dependencies=dep;expect(S::dependency,"missing predecessor");
    dep[0].task=2;dep[0].kind=static_cast<DependencyKind>(99);expect(S::dependency,"unknown phase");
    dep[0].kind=DependencyKind::published;expect(S::valid,"explicit dependency");
    dep[0].task=3;expect(S::cycle,"implicit producer plus explicit cycle");tasks[0].semantic.dependencies={};
    a[0].data=right;b[0].data=left;expect(S::cycle,"producer cycle");a[0].data=in;b[0].data=in;
    tasks[0].semantic.commit_domain=1;tasks[0].semantic.sequence=1;expect(S::commit,"duplicate commit sequence");
    tasks[0].semantic.sequence=2;expect(S::cycle,"commit versus producer cycle");
    tasks[0].semantic.sequence=0;expect(S::valid,"ordered commit");
    tasks[0].semantic.commit_domain=0;tasks[0].semantic.sequence=0;
    std::vector<Capability> too_many(9,variants[0]);tasks[0].capabilities=too_many;expect(S::bounds,"variant budget");tasks[0].capabilities=variants;
    auto empty=g;empty.tasks={};check(validate_declaration(empty)==S::bounds,"empty frontier");
    expect(S::valid,"restored graph");
    std::cout<<"graph declaration contract: "<<checks<<" checks passed\n";
}
