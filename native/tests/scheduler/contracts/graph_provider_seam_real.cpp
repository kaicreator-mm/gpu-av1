#include "hetero/graph_provider_seam.hpp"
#include "hetero/cpu_graph.hpp"
#include <array>
#include <cstring>
#include <iostream>
#include <stdexcept>
using namespace hetero;
namespace {
unsigned checks=0;
void need(bool b,const char* why){++checks;if(!b)throw std::runtime_error(why);}
uint64_t get(std::span<const std::byte> b){if(b.size()!=8)throw std::runtime_error("read extent");uint64_t n;std::memcpy(&n,b.data(),8);return n;}
void put(std::span<std::byte> b,uint64_t n){if(b.size()!=8)throw std::runtime_error("write extent");std::memcpy(b.data(),&n,8);}
}
int main(){
    using A=VariantAdmission;
    auto host=discover_host(81);HostPolicy policy{};
    policy.reserve_bytes=8ULL*1024*1024*1024;
    policy.ceilings[Resource::host_bytes]=64*1024*1024;
    policy.ceilings[Resource::cpu_lanes]=2;
    policy.ceilings[Resource::task_slots]=policy.ceilings[Resource::event_slots]=2;
    auto p=admit_host(host,policy);
    need(p.cpu_ids.size()==2,"two admitted physical workers");
    std::array<HardwareDevice,1> hd{{{1,1,DeviceKind::cpu,true,2,{}}}};
    std::array<HardwareStorage,1> hs{{{1,Location::host,4096,64}}};
    HardwareProfileView hw{1,host,p,hd,hs,{}};
    Credits c{};c[Resource::cpu_lanes]=c[Resource::task_slots]=c[Resource::event_slots]=1;
    c[Resource::host_bytes]=4096;
    Capability cpu{10,1,10,1,DeviceKind::cpu,1,8,false,false,false,c};
    auto cuda=cpu;cuda.kind=DeviceKind::cuda;cuda.device=2;cuda.implementation=2;
    cuda.resources[Resource::cpu_lanes]=0;cuda.resources[Resource::device_bytes]=16;
    std::array<Capability,2> variants{cpu,cuda};
    std::array<RegisteredVariant,2> reg{{{cpu,{},ReaderProofMode::terminal},
        {cuda,{CpuIsa::scalar,ComputeCapability{7,0},true,true},ReaderProofMode::terminal}}};
    DataVersion in{1,1,1},l{1,2,1},r{1,3,1},out{1,4,1};
    std::array<DeclaredVersion,4> versions{{{in,8,VersionOrigin::external,false,true},
      {l,8,VersionOrigin::produced,false,true},{r,8,VersionOrigin::produced,false,true},
      {out,8,VersionOrigin::produced,false,true}}};
    std::array<DataAccess,2> a{{{in,0,8,false},{l,0,8,true}}},b{{{in,0,8,false},{r,0,8,true}}};
    std::array<DataAccess,3> z{{{l,0,8,false},{r,0,8,false},{out,0,8,true}}};
    std::array<Dependency,1> dep{{{1,DependencyKind::committed}}};
    std::array<TaskDeclaration,3> tasks{{{{1,10,9,1,{},a,1},10,variants},
       {{2,10,9,2,{},b,1},10,variants},{{3,10,9,3,dep,z,2},10,variants}}};
    GraphDeclarationView g{versions,tasks,{}};
    need(validate_declaration(g)==DeclarationStatus::valid,"declaration");
    need(admit_variant(hw,tasks[0],cpu,reg)==A::eligible,"registered CPU");
    need(admit_variant(hw,tasks[0],cuda,reg)==A::unavailable,"unavailable CUDA");
    need(admit_variant(hw,tasks[0],cpu,{})==A::unregistered,"missing registration");
    auto altered=reg;altered[0].capability.batch=true;
    need(admit_variant(hw,tasks[0],cpu,altered)==A::incompatible_registration,"altered registration");
    altered=reg;altered[1]=altered[0];
    need(admit_variant(hw,tasks[0],cpu,altered)==A::ambiguous,"duplicate registration");
    altered=reg;altered[0].reader_proof=ReaderProofMode::separate_provider_event;
    need(admit_variant(hw,tasks[0],cpu,altered)==A::unsupported_phase,"no metadata-only early release");
    auto unknown=cpu;unknown.implementation=99;
    need(admit_variant(hw,tasks[0],unknown,reg)==A::invalid_declaration,"not declared");
    // Thin TEST-ONLY adapter into existing PlanRequest. No physical DAG
    // supplied by the application. G01/G02/G03 own reusable lowering.
    std::array<Id,1> hostloc{1};
    std::vector<PlanData> data;
    for(auto v:g.versions)data.push_back({v.id,v.bytes,
        v.origin==VersionOrigin::external?std::span<const Id>(hostloc):std::span<const Id>{},v.sealed_ephemeral});
    std::array<std::vector<Variant>,3> legal;
    std::vector<PlanTask> pt;
    for(size_t i=0;i<tasks.size();++i){
        for(const auto& v:tasks[i].capabilities)if(admit_variant(hw,tasks[i],v,reg)==A::eligible)
            legal[i].push_back({v,{1000,CostKind::conservative}});
        need(legal[i].size()==1,"explicit candidate filtering");
        pt.push_back({tasks[i].semantic,tasks[i].equivalence,legal[i],{1000,CostKind::conservative}});
    }
    PlanStorage store{1,Location::host,4096};PlanDevice device{1,DeviceKind::cpu,1,2};
    PlanRequest request{p,1,std::span(&device,1),std::span(&store,1),data,{},pt,{}};
    uint64_t input=7;std::array<GraphInput,1> inputs{{{in,std::as_bytes(std::span(&input,1))}}};
    for(auto mode:{GraphExecution::epoch_barrier,GraphExecution::rolling}){
        std::vector<Id> commits;uint64_t output=0;
        auto handler=[&](int,std::span<const GraphAccess> v){
            if(v.size()==2){auto n=get(v[0].read);put(v[1].write,v[1].version==l?n*2:n+3);}
            else{if(v.size()!=3)throw std::runtime_error("handler arity");put(v[2].write,get(v[0].read)+get(v[1].read));}
        };
        auto commit=[&](Id id,std::span<const GraphAccess> v){
            commits.push_back(id);if(id==3)output=get(v.back().read);
        };
        auto s=execute_cpu_graph(request,16*1024*1024,inputs,{{1,handler}},commit,mode);
        need(output==24&&commits==std::vector<Id>{1,2,3},"independent oracle and ordered commit");
        need(s.computed==3&&s.committed==3&&s.proofs==6&&s.retired==4&&s.terminal==Credits{},"actual proof and retirement");
        need(s.provider.submitted==3&&s.provider.completed==3&&!s.provider.failed,"real provider execution");
        std::cout<<"mode="<<(mode==GraphExecution::rolling?"rolling":"epoch")<<" output="<<output<<" proofs="<<s.proofs<<" retired="<<s.retired<<"\n";
    }
    // Existing whole-version runtime requires a sealed finite horizon.
    // Do not silently lower persistent observable data to ephemeral.
    versions[3].observable=true;versions[3].sealed_ephemeral=false;
    need(validate_declaration(g)==DeclarationStatus::valid,"persistent observable declaration");
    data[3].sealed_ephemeral=false;unsigned launched=0;bool denied=false;
    try{execute_cpu_graph(request,16*1024*1024,inputs,{{1,[&](int,std::span<const GraphAccess>){++launched;}}},
        [](Id,std::span<const GraphAccess>){});}
    catch(const std::logic_error&){denied=true;}
    need(denied&&!launched,"persistent version unsupported before launch");
    need(swap_quiet(host,discover_host(82)),"swap quiet");
    std::cout<<"seam consumer checks passed; actual CPU operations=6, proofs=12, commits=6, oracle=24, terminal zero\n";
}
