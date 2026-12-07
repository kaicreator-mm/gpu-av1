#include "hetero/cpu_graph.hpp"
#include "hetero/host_profile.hpp"
#include <cstring>
#include <iostream>
#include <map>
#include <set>
#include <stdexcept>
using namespace hetero;
namespace {
void need(bool b,const char* m){if(!b)throw std::runtime_error(m);}
constexpr size_t n=4096, bytes=n*sizeof(uint64_t), count=96;
uint64_t load(std::span<const std::byte> b,size_t j){uint64_t x;std::memcpy(&x,b.data()+8*j,8);return x;}
void store(std::span<std::byte> b,size_t j,uint64_t x){std::memcpy(b.data()+8*j,&x,8);}
void run(ResourceProfile profile,GraphExecution mode){
    std::vector<uint64_t> seed(n);for(size_t j=0;j<n;++j)seed[j]=j*3+17;
    std::array<Id,1> loc{1};
    std::vector<PlanData> data{{{1,1000,1},bytes,loc,true}};
    std::vector<std::array<DataAccess,3>> accesses(count);
    std::vector<PlanTask> tasks;
    PlanStorage storage{1,Location::host,12*bytes};
    PlanDevice device{1,DeviceKind::cpu,1,uint32_t(profile.cpu_ids.size())};
    Credits c{};c[Resource::cpu_lanes]=c[Resource::task_slots]=c[Resource::event_slots]=1;
    c[Resource::host_bytes]=4096;
    Variant v{{1,1,1,1,DeviceKind::cpu,1,n,false,false,false,c},{100000,CostKind::conservative}};
    for(size_t i=0;i<count;++i){
        Id id=i+1, parent=i<2?1000:id-2;
        data.push_back({{1,id,1},bytes,{},true});
        accesses[i]={DataAccess{{1,parent,1},0,bytes,false},DataAccess{{1,1000,1},0,bytes,false},DataAccess{{1,id,1},0,bytes,true}};
        tasks.push_back({{id,1,1+i%2,1+i/2,{},accesses[i],n},1,std::span(&v,1),{1000,CostKind::conservative}});
    }
    // The seed is a persistent reader across every window. Each lane
    // chain also carries the last version from one epoch to the next.
    GraphInput input{{1,1000,1},std::as_bytes(std::span(seed))};
    PlanRequest req{profile,1,std::span(&device,1),std::span(&storage,1),data,{},tasks,{}};
    auto denied=req;denied.profile.admitted[Resource::host_bytes]-=16*1024*1024;
    need(generate_plan(denied).status==PlanStatus::no_legal_plan,"whole frontier must not fit");
    req.limits.epoch_tasks=8;
    std::set<const std::byte*> addresses;
    std::array<Id,2> last{};
    auto handler=[](int,std::span<const GraphAccess> a){
        auto id=a[2].version.object;
        for(size_t j=0;j<n;++j)store(a[2].write,j,load(a[0].read,j)+load(a[1].read,j)+id);
    };
    auto commit=[&](Id id,std::span<const GraphAccess> a){
        auto lane=(id-1)%2, k=(id+1)/2;
        need(last[lane]+(last[lane]?2:lane+1)==id,"commit order");last[lane]=id;
        for(size_t j=0;j<n;++j){
            auto expected=(k+1)*seed[j]+k*(lane+k);
            need(load(a[2].read,j)==expected&&load(a[1].read,j)==seed[j],"independent per-byte oracle");
        }
        addresses.insert(a[2].read.data());
    };
    auto s=execute_cpu_graph(req,16*1024*1024,std::span(&input,1),{{1,handler}},commit,mode);
    need(s.computed==count&&s.committed==count&&s.proofs==2*count&&s.retired==count+1&&s.epochs==12&&s.terminal==Credits{},"epoch counts");
    need(s.arena_bytes<=storage.bytes&&s.logical_version_bytes==(count+1)*bytes&&s.reused_bytes>0&&addresses.size()<count&&s.zeroed_output_bytes==count*bytes,"actual address reuse");
    need(s.provider.submitted==count&&s.provider.completed==count&&!s.provider.failed,"persistent provider");
    std::cout<<"{\"mode\":\""<<(mode==GraphExecution::rolling?"rolling":"epoch")<<"\",\"workers\":"<<profile.cpu_ids.size()<<",\"epochs\":"<<s.epochs<<",\"computed\":"<<s.computed<<",\"committed\":"<<s.committed
      <<",\"proofs\":"<<s.proofs<<",\"retired\":"<<s.retired<<",\"logical_version_bytes\":"<<s.logical_version_bytes
      <<",\"resident_peak_bytes\":"<<s.resident_bytes<<",\"arena_bytes\":"<<s.arena_bytes<<",\"reused_bytes\":"<<s.reused_bytes
      <<",\"distinct_output_addresses\":"<<addresses.size()<<",\"copied_input_bytes\":"<<s.copied_input_bytes
      <<",\"zeroed_output_bytes\":"<<s.zeroed_output_bytes<<",\"planning_ns\":"<<s.planning_ns<<",\"dispatch_ns\":"<<s.dispatch_ns
      <<",\"wait_ns\":"<<s.wait_ns<<",\"retirement_ns\":"<<s.retirement_ns<<",\"wall_ns\":"<<s.wall_ns
      <<",\"alias_edges\":"<<s.alias_edges<<",\"early_retirements\":"<<s.early_retirements<<",\"cross_epoch_launches\":"<<s.cross_epoch_launches<<",\"ready_wait_ns\":"<<s.ready_wait_ns<<",\"max_ready_wait_ns\":"<<s.max_ready_wait_ns<<",\"setup_ns\":"<<s.setup_ns
      <<",\"whole_frontier_denied\":true,\"oracle_exact\":true,\"terminal_credits_zero\":true}\n";
    // Failure after one completed epoch must stop subsequent epochs.
    if(mode==GraphExecution::rolling)return;
    unsigned commits=0;bool failed=false;
    try{execute_cpu_graph(req,16*1024*1024,std::span(&input,1),{{1,[&](int cpu,std::span<const GraphAccess> a){
        if(a[2].version.object==9)throw std::runtime_error("actual second epoch failure");
        handler(cpu,a);
    }}},[&](Id id,std::span<const GraphAccess>){need(id<17&&id!=9,"failed or future commit");++commits;});}
    catch(const std::logic_error&){failed=true;}
    need(failed&&commits>=8&&commits<16,"epoch fault stops future windows");
}
}
int main(){try{
    auto before=discover_host(1);HostPolicy p{};p.reserve_bytes=256*1024*1024;
    p.ceilings[Resource::host_bytes]=64*1024*1024;p.ceilings[Resource::task_slots]=p.ceilings[Resource::event_slots]=2;
    p.ceilings[Resource::cpu_lanes]=1;auto one=admit_host(before,p);
    run(one,GraphExecution::epoch_barrier);run(one,GraphExecution::rolling);
    p.allow_smt=true;p.ceilings[Resource::cpu_lanes]=2;auto two=admit_host(before,p);
    if(two.cpu_ids.size()==2){run(two,GraphExecution::epoch_barrier);run(two,GraphExecution::rolling);}else std::cout<<"two_lane_NOT_RUN\n";
    need(swap_quiet(before,discover_host(2)),"swap quiet");std::cout<<"epoch fault/actual reuse PASS\n";return 0;
}catch(const std::exception& e){std::cerr<<e.what()<<"\n";return 1;}}
