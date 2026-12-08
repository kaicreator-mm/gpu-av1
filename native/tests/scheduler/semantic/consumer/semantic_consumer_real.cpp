#include "hetero/semantic_window.hpp"
#include "hetero/graph_provider_seam.hpp"
#include "hetero/cpu_graph.hpp"
#include <array>
#include <cstring>
#include <iostream>
#include <stdexcept>
using namespace hetero;
namespace {
void need(bool ok,const char* why){if(!ok)throw std::runtime_error(why);}
uint64_t get(std::span<const std::byte> v){need(v.size()==8,"read extent");uint64_t n;std::memcpy(&n,v.data(),8);return n;}
void put(std::span<std::byte> v,uint64_t n){need(v.size()==8,"write extent");std::memcpy(v.data(),&n,8);}
}
int main(){
    auto host=discover_host(81);HostPolicy policy{};
    policy.reserve_bytes=8ULL*1024*1024*1024;
    policy.ceilings[Resource::host_bytes]=64*1024*1024;
    policy.ceilings[Resource::cpu_lanes]=2;
    policy.ceilings[Resource::task_slots]=policy.ceilings[Resource::event_slots]=2;
    auto profile=admit_host(host,policy);
    need(profile.cpu_ids.size()==2,"two admitted lanes");
    std::array<HardwareDevice,1> hd{{{1,1,DeviceKind::cpu,true,2,{}}}};
    std::array<HardwareStorage,1> hs{{{1,Location::host,4096,64}}};
    HardwareProfileView hw{1,host,profile,hd,hs,{}};
    Credits c{};c[Resource::cpu_lanes]=c[Resource::task_slots]=c[Resource::event_slots]=1;
    c[Resource::host_bytes]=4096;
    std::array<Capability,5> caps{};
    for(size_t i=0;i<caps.size();++i)caps[i]={10+i,10+i,10+i,1,DeviceKind::cpu,1,8,false,false,false,c};
    std::vector<RegisteredVariant> reg;
    for(auto cap:caps)reg.push_back({cap,{},ReaderProofMode::terminal});
    uint64_t operations=0,proofs=0,retired=0,commits_total=0;
    for(auto mode:{GraphExecution::epoch_barrier,GraphExecution::rolling}){
        Id session=mode==GraphExecution::rolling?2:1;
        SemanticWindowCompiler compiler(session);
        for(Id gen=1;gen<=4;++gen){
            Id base=gen*10, seq=gen*2;
            DataVersion in{session,1,gen},l{session,2,gen},r{session,3,gen},out{session,4,gen},ind{session,5,gen};
            std::array<DeclaredVersion,5> vs{{{in,8,VersionOrigin::external,false,true},
                {l,8,VersionOrigin::produced,false,true},{r,8,VersionOrigin::produced,false,true},
                {out,8,VersionOrigin::produced,false,true},{ind,8,VersionOrigin::produced,false,true}}};
            std::array<DataAccess,2> a{{{in,0,8,false},{l,0,8,true}}},b{{{in,0,8,false},{r,0,8,true}}},d{{{in,0,8,false},{ind,0,8,true}}};
            std::array<DataAccess,3> z{{{l,0,8,false},{r,0,8,false},{out,0,8,true}}};
            std::array<TaskDeclaration,3> common{{
                {{base+1,10,9,seq,{},a,1},10,std::span(&caps[0],1)},
                {{base+3,13,9,seq+1,{},z,2},13,std::span(&caps[3],1)},
                {{base+4,14,7,gen,{},d,1},14,std::span(&caps[4],1)}}};
            std::array<TaskDeclaration,1> left{{{{base+2,11,8,gen,{},b,1},11,std::span(&caps[1],1)}}};
            std::array<TaskDeclaration,1> right{{{{base+5,12,8,gen,{},b,1},12,std::span(&caps[2],1)}}};
            std::array<GraphDeclarationView,2> alternatives{{{{},left,{}},{{},right,{}}}};
            std::array<SemanticChoice,1> choices{{{1,alternatives,static_cast<size_t>(gen%2)}}};
            auto w=compiler.compile(gen,{{vs,common,{}},choices,true},{});
            need(w.window&&w.window->required_predecessor==gen-1,"sealed window");
            const auto& g=w.window->graph;
            need(g.nodes.size()==4&&g.edges.size()==3,"generated data and commit edges");
            // Test-only lowering consumes generated typed dependency edges.
            // Commit-order edges remain in commit domains, never compute waits.
            std::array<Id,1> loc{1};
            std::vector<PlanData> data;
            for(const auto& v:g.versions)data.push_back({v.id,v.bytes,v.origin==VersionOrigin::external?
                std::span<const Id>(loc):std::span<const Id>{},v.sealed_ephemeral});
            std::vector<std::vector<Dependency>> deps(g.nodes.size());
            std::vector<std::vector<Variant>> legal(g.nodes.size());
            std::vector<PlanTask> tasks;
            for(size_t i=0;i<g.nodes.size();++i){
                auto decl=g.nodes[i].declaration();
                for(auto e:g.edges)if(e.to==decl.semantic.task&&e.origin!=SemanticEdgeOrigin::commit_order)
                    deps[i].push_back({e.from,e.phase});
                decl.semantic.dependencies=deps[i];
                for(auto cap:decl.capabilities)if(admit_variant(hw,decl,cap,reg)==VariantAdmission::eligible)
                    legal[i].push_back({cap,{1000,CostKind::conservative}});
                need(legal[i].size()==1,"registered candidate");
                tasks.push_back({decl.semantic,decl.equivalence,legal[i],{1000,CostKind::conservative}});
            }
            PlanStorage store{1,Location::host,4096};PlanDevice device{1,DeviceKind::cpu,1,2};
            PlanRequest request{profile,1,std::span(&device,1),std::span(&store,1),data,{},tasks,{}};
            uint64_t input=7+gen,got=0,independent=0;
            std::array<GraphInput,1> inputs{{{in,std::as_bytes(std::span(&input,1))}}};
            std::vector<Id> commits;
            std::vector<GraphImplementation> impls;
            for(Id id=10;id<=14;++id)impls.push_back({id,[id](int,std::span<const GraphAccess> v){
                auto n=get(v[0].read);
                if(id==10)n*=2;
                else if(id==11)n+=3;
                else if(id==12)n+=5;
                else if(id==13)n+=get(v[1].read);
                else n+=1;
                put(v.back().write,n);
            }});
            auto s=execute_cpu_graph(request,16*1024*1024,inputs,std::move(impls),
                [&](Id id,std::span<const GraphAccess> v){commits.push_back(id);if(id==base+3)got=get(v.back().read);if(id==base+4)independent=get(v.back().read);},mode);
            need(got==3*input+(gen%2?5:3)&&independent==input+1,"independent numeric oracle");
            need(commits.size()==4&&std::find(commits.begin(),commits.end(),base+1)<std::find(commits.begin(),commits.end(),base+3),"ordered commit");
            need(std::find(commits.begin(),commits.end(),base+(gen%2?2:5))==commits.end(),"inactive branch never committed");
            need(s.computed==4&&s.committed==4&&s.proofs==8&&s.retired==5&&s.terminal==Credits{},"actual proof and retire");
            need(s.provider.submitted==4&&s.provider.completed==4&&!s.provider.failed,"provider completion");
            operations+=s.computed;proofs+=s.proofs;retired+=s.retired;commits_total+=s.committed;
            std::cout<<"mode="<<(mode==GraphExecution::rolling?"rolling":"epoch")<<" gen="<<gen<<" branch="<<gen%2<<" oracle="<<got<<","<<independent<<" proofs="<<s.proofs<<"\n";
        }
    }
    need(swap_quiet(host,discover_host(82)),"swap quiet");
    std::cout<<"actual generated windows=8 operations="<<operations<<" proofs="<<proofs<<" commits="<<commits_total<<" retired="<<retired<<" terminal zero\n";
}
