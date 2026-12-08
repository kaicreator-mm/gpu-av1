#include "hetero/device_plan.hpp"
#include "hetero/cpu_provider.hpp"
#include "hetero/host_profile.hpp"
#include <array>
#include <atomic>
#include <chrono>
#include <cstring>
#include <iostream>
#include <stdexcept>
#include <thread>
using namespace hetero;
namespace {
void need(bool b,const char* m){if(!b)throw std::logic_error(m);}
DataVersion version(Id id){return {1,id,1};}
struct Backend final:DevicePlanBackend{
    std::unique_ptr<CpuProvider> cpu;
    std::array<uint64_t,3> backing{7,0,0};
    std::array<Id,3> owners{100,0,0};
    std::atomic<bool> release_first=false;
    bool gate{},finished{},aborted{},cross{};
    unsigned invalid{},launches{},retired{};
    std::array<bool,5> completed{};
    std::array<size_t,5> binding{0,1,2,2,1};
    explicit Backend(bool gated,unsigned bad=0):gate(gated),invalid(bad){}
    Credits prepare(const PlanRequest& r,const ExecutionPlan& p)override{
        need(p.epochs.size()==2&&p.resident[Resource::host_bytes]==sizeof(backing),"exact actual pool");
        cpu=std::make_unique<CpuProvider>(r.profile,CpuLimits{2,sizeof(Id),2},
            std::vector<CpuImplementation>{{1,[&](int,std::span<const DataAccess>,std::span<const std::byte> payload){
                Id id;std::memcpy(&id,payload.data(),sizeof id);need(id>=1&&id<=4,"worker id");
                if(id==1&&gate){
                    auto end=std::chrono::steady_clock::now()+std::chrono::seconds(3);
                    while(!release_first&&std::chrono::steady_clock::now()<end)std::this_thread::yield();
                    need(release_first,"later window never advanced");
                }
                backing[binding[id]]=backing[0]*id+11;
            }}});
        Credits c{};c[Resource::host_bytes]=sizeof(backing);return c;
    }
    std::vector<ReplicaSlot> replica_slots()const override{
        std::vector<ReplicaSlot> r{{{version(100),1},1,8}};
        for(Id id=1;id<=4;++id)r.push_back({{version(id),1},binding[id]+1,8});
        if(invalid==1)r[2].slot=r[1].slot; // same epoch
        if(invalid==2)r.pop_back(); // incomplete
        if(invalid==3)r[3].bytes=16; // wrong extent
        if(invalid==4)r[3].slot=4; // extra physical footprint
        if(invalid==5)r[3].slot=1; // shared initial input remains live
        return r;
    }
    bool available(const PlanStep&)const override{return cpu->available();}
    std::unique_ptr<CompletionEvent> submit(const PlanStep& s,const Operation& op,std::span<const DataAccess> a)override{
        auto id=s.task;need(!owners[binding[id]],"slot previous owner not retired");
        owners[binding[id]]=id;++launches;
        if(id==3){need(completed[2],"explicit dependency");cross=!completed[1];}
        if(id==4)need(completed[1]&&completed[2],"physical and semantic predecessors");
        return cpu->submit({1,op,a,std::as_bytes(std::span(&id,1))});
    }
    void finalize(const PlanStep& s)override{
        auto id=s.task;need(backing[binding[id]]==7*id+11,"actual numeric result");
        completed[id]=true;
        if(id==3)release_first=true;
    }
    std::optional<uint64_t> cpu_epoch()const override{return cpu->completion_epoch();}
    void wait_cpu(uint64_t e)override{cpu->wait_completion(e);}
    void retire(ReplicaKey k)override{
        auto id=k.first.object;auto slot=id==100?0:binding[id];
        need(owners[slot]==id,"actual slot owner");
        if(id!=100)need(completed[id],"retire before proof");
        owners[slot]=0;++retired;
    }
    void finish()override{
        need(cpu->stats().completed==4&&retired==5&&owners==std::array<Id,3>{},"all real operations retired");
        cpu.reset();finished=true;
    }
    bool abort()noexcept override{release_first=true;cpu.reset();aborted=true;return true;}
};
}
int main(){try{
    auto before=discover_host(1);HostPolicy hp{};hp.allow_smt=true;hp.reserve_bytes=256*1024*1024;
    hp.ceilings[Resource::host_bytes]=32*1024*1024;
    hp.ceilings[Resource::cpu_lanes]=hp.ceilings[Resource::task_slots]=hp.ceilings[Resource::event_slots]=2;
    auto p=admit_host(before,hp);
    if(p.cpu_ids.size()!=2){std::cout<<"NOT_RUN two admitted logical workers required\n";return 77;}
    PlanDevice dev{1,DeviceKind::cpu,1,2};PlanStorage store{1,Location::host,24};Id loc=1;
    std::vector<PlanData> data{{version(100),8,std::span(&loc,1),true}};
    std::array<std::array<DataAccess,2>,4> access{};
    std::array<Dependency,2> deps{{{2,DependencyKind::computed},{2,DependencyKind::published}}};
    Credits c{};c[Resource::cpu_lanes]=c[Resource::task_slots]=c[Resource::event_slots]=1;
    Variant v{{1,1,1,1,DeviceKind::cpu,1,1,false,false,false,c},{10000,CostKind::conservative}};
    std::vector<PlanTask> tasks;
    for(Id id=1;id<=4;++id){
        data.push_back({version(id),8,{},true});
        access[id-1]={DataAccess{version(100),0,8,false},DataAccess{version(id),0,8,true}};
        std::span<const Dependency> dep;if(id>=3)dep=std::span(&deps[id-3],1);
        tasks.push_back({{id,1,0,0,dep,access[id-1],1},1,std::span(&v,1),{}});
    }
    PlanRequest req{p,1,std::span(&dev,1),std::span(&store,1),data,{},tasks,{}};
    req.limits.epoch_tasks=2;
    Backend control(false);auto barrier=execute_device_plan(req,8*1024*1024,control,false,DeviceDispatch::queues,true);
    need(control.finished&&!control.cross&&!barrier.cross_epoch_launches&&barrier.proofs==4,"barrier control");
    Backend actual(true);auto rolling=execute_device_plan(req,8*1024*1024,actual,false,DeviceDispatch::queues,true,DeviceExecution::rolling);
    need(actual.finished&&actual.cross&&rolling.cross_epoch_launches>0&&rolling.proofs==4&&rolling.retired==5&&rolling.physical_slots==3&&rolling.alias_edges==1&&rolling.terminal==Credits{},"actual cross window");
    need(rolling.trace[2].done_ns<rolling.trace[0].done_ns&&rolling.trace[3].admit_ns>=rolling.trace[0].done_ns&&rolling.trace[2].admit_ns>=rolling.trace[1].done_ns,"exact proof order");
    unsigned denied=0;
    for(unsigned bad=1;bad<=5;++bad){
        Backend invalid(false,bad);bool failed=false;
        try{execute_device_plan(req,8*1024*1024,invalid,false,DeviceDispatch::queues,true,DeviceExecution::rolling);}
        catch(const std::logic_error&){failed=true;}
        need(failed&&invalid.aborted&&!invalid.launches&&!invalid.finished,"bad certificate must fail before actual launch");++denied;
    }
    need(swap_quiet(before,discover_host(2)),"swap quiet");
    std::cout<<"{\"actual_proofs\":"<<rolling.proofs<<",\"physical_slots\":"<<rolling.physical_slots<<",\"replicas_retired\":"<<rolling.retired<<",\"barrier_edges\":"<<barrier.dependency_edges<<",\"rolling_edges\":"<<rolling.dependency_edges<<",\"alias_edges\":"<<rolling.alias_edges<<",\"cross_epoch_launches\":"<<rolling.cross_epoch_launches<<",\"bad_certificates_rejected\":"<<denied<<",\"workers\":2,\"physical_cores\":"<<p.physical_cores<<",\"exact\":true,\"terminal_zero\":true}\n";
    return 0;
}catch(const std::exception& e){std::cerr<<e.what()<<'\n';return 1;}}
