#include "hetero/cost_model.hpp"
#include "hetero/cpu_provider.hpp"
#include <algorithm>
#include <array>
#include <chrono>
#include <fstream>
#include <iostream>
#include <stdexcept>

using namespace hetero;
namespace {
constexpr size_t extent=65536, rounds=16;
constexpr Id implementation=101, operation=102, equivalence=103;
void need(bool b,const char* why){if(!b)throw std::runtime_error(why);}
using Bytes=std::array<uint8_t,extent>;
void input(Bytes& v,const char* path,size_t offset){
    std::ifstream f(path,std::ios::binary);
    f.seekg(static_cast<std::streamoff>(offset));
    f.read(reinterpret_cast<char*>(v.data()),v.size());
    need(bool(f),"real input extent");
}
uint64_t center(std::array<uint64_t,rounds> a){
    std::sort(a.begin(),a.end());
    return a[rounds/2-1]+(a[rounds/2]-a[rounds/2-1])/2;
}
uint64_t spread(const std::array<uint64_t,rounds>& a,uint64_t c){
    uint64_t u=0;for(auto v:a)u=std::max(u,v>c?v-c:c-v);return u;
}
void show(const std::array<uint64_t,rounds>& a){
    std::cout<<"[";for(size_t i=0;i<a.size();++i){if(i)std::cout<<",";std::cout<<a[i];}std::cout<<"]";
}
}
int main(int argc,char** argv){
    need(argc==3,"cost_real calibration.yuv holdout.yuv");
    // All IDs below are local to this actual bounded provider session.
    // The external receipt binds this executable, source and input hashes.
    // They are not global production registry IDs.
    auto host=discover_host(501);
    HostPolicy policy{};policy.reserve_bytes=8ULL*1024*1024*1024;
    policy.ceilings[Resource::host_bytes]=64*1024*1024;
    policy.ceilings[Resource::cpu_lanes]=1;
    policy.ceilings[Resource::task_slots]=policy.ceilings[Resource::event_slots]=1;
    auto p=admit_host(host,policy);need(p.cpu_ids.size()==1,"physical worker");
    std::array<HardwareDevice,1> devices{{{11,12,DeviceKind::cpu,true,1,{}}}};
    std::array<HardwareStorage,1> storage{{{12,Location::host,65536*4,64}}};
    HardwareProfileView hw{21,host,p,devices,storage,{}};
    Credits c{};c[Resource::cpu_lanes]=c[Resource::task_slots]=c[Resource::event_slots]=1;
    c[Resource::host_bytes]=2*extent;
    Capability cap{operation,implementation,equivalence,11,DeviceKind::cpu,extent,extent,false,false,false,c};
    std::array<Capability,1> caps{cap};
    std::array<RegisteredVariant,1> registry{{{cap,{},ReaderProofMode::terminal}}};
    DataVersion src{1,1,1},dst{1,2,1};
    std::array<DataAccess,2> access{{{src,0,extent,false},{dst,0,extent,true}}};
    TaskDeclaration task{{1,operation,0,0,{},access,extent},equivalence,caps};
    need(admit_variant(hw,task,cap,registry)==VariantAdmission::eligible,"real registered variant");
    Bytes a{},b{};
    CpuProvider provider(p,{1,64,2},{{implementation,[&](int,std::span<const DataAccess> x,std::span<const std::byte>){
        need(x.size()==2&&x[0].data==src&&x[1].data==dst&&!x[0].write&&x[1].write,"provider mapping");
        for(size_t i=0;i<a.size();++i)b[i]=static_cast<uint8_t>(a[i]+1);
    }}});
    CreditLedger ledger(p.admitted);Id serial=1000;
    auto execute=[&](){
        b.fill(0);
        auto start=std::chrono::steady_clock::now();
        auto op=ledger.operation(serial++);
        auto ticket=ledger.admit(cap.resources,op);need(bool(ticket),"actual admission");
        auto event=provider.submit({cap.implementation,op,access,{}});
        need(event->quiesce(),"actual wait");auto proof=event->proof();need(bool(proof),"actual proof");
        ledger.complete(*ticket,*proof);
        auto end=std::chrono::steady_clock::now();
        for(size_t i=0;i<a.size();++i)need(b[i]==static_cast<uint8_t>(a[i]+1),"independent byte oracle");
        need(ledger.used()==Credits{},"terminal credits");
        auto ns=std::chrono::duration_cast<std::chrono::nanoseconds>(end-start).count();
        need(ns>0,"positive duration");return static_cast<uint64_t>(ns);
    };
    // Two disjoint known video regions. Warmup outside recorded samples.
    // No fitting or reselection after reading holdout.
    std::array<uint64_t,rounds> cal{},eval{};
    input(a,argv[1],0);for(int i=0;i<4;++i)(void)execute();
    for(size_t i=0;i<rounds;++i){input(a,argv[1],i*extent);cal[i]=execute();}
    const auto m=center(cal),u=spread(cal,m);
    const bool representable=u<m&&u<=UINT64_MAX-m;
    input(a,argv[2],0);for(int i=0;i<4;++i)(void)execute();
    for(size_t i=0;i<rounds;++i){input(a,argv[2],i*extent);eval[i]=execute();}
    const auto em=center(eval),eu=spread(eval,em);
    const bool covered=representable&&std::all_of(eval.begin(),eval.end(),[&](auto v){return v>=m-u&&v<=m+u;});
    const bool qualified=covered&&eu<em&&eu<=UINT64_MAX-em;
    CostEvidenceKey key{};key.subject=CostSubject::compute;
    key.hardware=hw.hardware_identity;key.toolchain=31;key.driver=32;key.provider=33;
    key.implementation=implementation;key.equivalence=equivalence;key.operation=operation;key.device=11;
    key.shape=41;key.precision=42;key.layout=43;key.residency=44;key.pressure=45;key.protocol=46;
    key.work_units=extent;key.batch=1;key.workers=1;key.slots=0;key.link=0;key.bytes=0;
    const auto state=qualified?CostCurrentness::qualified:CostCurrentness::historical;
    ScopedCostRecord calibration{{key,601,701,m,rounds,u},801,p.snapshot,901,state,CostWindowKind::route_service,CostUse::calibration};
    ScopedCostRecord holdout{{key,602,702,em,rounds,eu},801,p.snapshot,902,state,CostWindowKind::route_service,CostUse::holdout};
    CostQuery q{key,p.snapshot,801,901,CostWindowKind::route_service};
    std::array<ScopedCostRecord,2> records{calibration,holdout};
    auto cost=resolve_compute_cost(q,hw,task,cap,registry,records);
    if(qualified){
        need(independent_holdout(calibration,holdout),"independent actual holdout");
        need(cost.status==CostResolution::measured&&cost.planner.ns==m+u&&cost.receipt==601,"actual scoped measurement");
    }else need(cost.status==CostResolution::unknown,"failed coverage remains unknown");
    q.calibration_dataset=902;
    need(resolve_compute_cost(q,hw,task,cap,registry,records).status==CostResolution::unknown,"holdout excluded");
    q.calibration_dataset=901;q.key.implementation=999;
    need(resolve_compute_cost(q,hw,task,cap,registry,records).status==CostResolution::unknown,"wrong implementation excluded");
    const auto stats=provider.stats();
    need(stats.submitted==40&&stats.completed==40&&!stats.failed,"actual proofs");
    need(swap_quiet(host,discover_host(502)),"swap quiet");
    std::cout<<"{\"calibration_ns\":";show(cal);std::cout<<",\"holdout_ns\":";show(eval);
    std::cout<<",\"center_ns\":"<<m<<",\"uncertainty_ns\":"<<u
        <<",\"holdout_center_ns\":"<<em<<",\"holdout_uncertainty_ns\":"<<eu
        <<",\"qualified_local_scope\":"<<(qualified?"true":"false")
        <<",\"covered\":"<<(covered?"true":"false")
        <<",\"planner_ns\":"<<cost.planner.ns<<",\"receipt\":"<<cost.receipt
        <<",\"operations\":"<<stats.completed<<",\"cpu_id\":"<<p.cpu_ids.front()
        <<",\"exact\":true,\"terminal_zero\":true}\n";
}
