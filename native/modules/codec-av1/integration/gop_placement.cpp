// Coarse host-orchestrated GOP placement, using the existing neutral planner.
// Device kernels, DMA and reference versions remain owned by codec providers.
// This ABI emits placement estimates, not physical execution evidence.
#include "hetero/planner.hpp"
#include <array>
#include <limits>
#include <stdexcept>
#include <vector>
#include <algorithm>
using namespace hetero;
namespace {
using U=uint64_t;
constexpr U frame=1920ULL*1080*3/2, packet=16ULL*1024*1024;
constexpr size_t max_lanes=4,max_jobs=8,lane_fields=9,cap_fields=9;
void need(bool x,const char* msg){if(!x)throw std::runtime_error(msg);}
U add(U a,U b){need(b<=UINT64_MAX-a,"resource overflow");return a+b;}
struct Owned {
    std::array<DataAccess,2> accesses{};
    std::vector<Variant> variants;
};
}
extern "C" unsigned r5_gop_placement_abi() noexcept{return 1;}
static int placement(const U* caps,size_t nc,const U* lanes,size_t nl,
    const U* sizes,size_t nj,U* output,size_t no,bool long_gop,size_t gpu_sessions=1) noexcept {
 try{
    // caps: snapshot,cpu_lanes,host,pinned,device,scratch,tasks,events,gpu_admitted.
    // lanes: cpu,route,host,pinned,device,scratch,cost2,cost3,cost4.
    // output per job: lane index, estimated start, estimated end.
    need(caps&&lanes&&sizes&&output&&nc==cap_fields&&nl>=1&&nl<=max_lanes&&
         nj>=1&&nj<=max_jobs&&no==3*nj,"ABI extent");
    need(caps[0]&&caps[1]>=nl&&caps[1]<=64&&caps[6]>=nl&&caps[7]>=nl&&caps[8]<=1,"admission");
    ResourceProfile profile{};profile.snapshot=caps[0];profile.gpu_admitted=caps[8]!=0;
    for(size_t k=0;k<7;++k)profile.admitted.v[k]=caps[k+1];
    need(profile.admitted.valid()&&caps[2]>0,"resource envelope");
    std::vector<PlanDevice> devices;devices.reserve(nl);
    std::vector<Credits> charges;charges.reserve(nl);
    std::array<PlanStorage,1> storage{{{1,Location::host,caps[2]}}};
    Credits worst{};size_t gpu=0;
    for(size_t l=0;l<nl;++l){
        const U* p=lanes+lane_fields*l;
        need(p[0]<4096&&p[1]<=3&&p[2]>0&&p[3]<=p[2]&&p[5]<=p[4],"lane descriptor");
        need(p[6]&&p[7]&&p[8]&&p[6]<=900000000000ULL&&p[7]<=900000000000ULL&&p[8]<=900000000000ULL,"conservative cost domain");
        for(size_t k=0;k<l;++k)need(lanes[k*lane_fields]!=p[0],"duplicate CPU lane");
        if(p[1]==0)need(!p[4]&&!p[5],"CPU device credit");
        else{need(profile.gpu_admitted&&p[4]>0,"GPU not admitted");++gpu;}
        // Host-mediated implementation uses its real CPU lane and reserves its
        // complete provider footprint. No fictional GPU transfer plan.
        devices.push_back({l+1,DeviceKind::cpu,1,1});
        Credits c{};c[Resource::cpu_lanes]=c[Resource::task_slots]=c[Resource::event_slots]=1;
        c[Resource::host_bytes]=p[2];c[Resource::pinned_bytes]=p[3];
        c[Resource::device_bytes]=p[4];c[Resource::scratch_bytes]=p[5];
        need(c.valid(),"invalid lane credits");charges.push_back(c);
        for(size_t k=0;k<c.v.size();++k)worst.v[k]=add(worst.v[k],c.v[k]);
    }
    need(gpu<=gpu_sessions && (gpu_sessions==1 || (long_gop&&(gpu_sessions==2||gpu_sessions==3)&&gpu==gpu_sessions&&nl==gpu_sessions&&nj>=gpu_sessions)),"GPU session bound");
    if(gpu_sessions>1)for(size_t l=0;l<nl;++l)need(lanes[l*lane_fields+1]==3,"multi-session route");
    // Existing pipeline uses bounded source and result materialization. Plan a
    // conservative complete window and reserve all lanes simultaneously, not
    // rely on predicted times to prevent a real admission overflow.
    std::vector<Owned> owned(nj);
    std::vector<PlanTask> tasks;tasks.reserve(nj);
    std::vector<PlanData> data;data.reserve(2*nj);
    std::array<Id,1> host{{1}};
    for(size_t i=0;i<nj;++i){
        U n=sizes[i];need(long_gop?n==120:(n>=2&&n<=4),"GOP extent");
        U src=n*frame, dst=n*(frame+(long_gop?50000:packet)+12)+32;
        worst[Resource::host_bytes]=add(worst[Resource::host_bytes],add(src,dst));
        DataVersion a{1,2*i+1,1},b{1,2*i+2,1};
        data.push_back({a,src,host,true});data.push_back({b,dst,{},true});
        auto& o=owned[i];o.accesses={{{a,0,src,false},{b,0,dst,true}}};
        for(size_t l=0;l<nl;++l){
            const U* p=lanes+lane_fields*l;
            o.variants.push_back({{9401,9410+p[1],9401,l+1,DeviceKind::cpu,long_gop?120ULL:2ULL,long_gop?120ULL:4ULL,false,false,false,charges[l]},
                                  {p[long_gop?8:6+n-2],CostKind::conservative}});
        }
        tasks.push_back({{i+1,9401,0,0,{},o.accesses,n},9401,o.variants,{}});
    }
    for(size_t k=0;k<worst.v.size();++k)need(worst.v[k]<=profile.admitted.v[k],"simultaneous lane/window budget");
    PlanRequest request{profile,0,devices,storage,data,{},tasks,{}};
    auto result=generate_plan(request);
    need(result.status==PlanStatus::ok&&result.steps.size()==nj,"neutral planner rejected");
    std::vector<U> tmp(3*nj,UINT64_MAX);
    for(const auto& step:result.steps){
        need(step.kind==StepKind::compute&&step.task>=1&&step.task<=nj&&step.device>=1&&step.device<=nl&&step.end_ns>step.start_ns,"coarse plan shape");
        size_t i=step.task-1,l=step.device-1;
        need(tmp[3*i]==UINT64_MAX&&step.implementation==9410+lanes[l*lane_fields+1]&&step.charge==charges[l],"coarse plan binding");
        tmp[3*i]=l;tmp[3*i+1]=step.start_ns;tmp[3*i+2]=step.end_ns;
    }
    need(std::find(tmp.begin(),tmp.end(),UINT64_MAX)==tmp.end(),"missing planned GOP");
    std::copy(tmp.begin(),tmp.end(),output);return 0;
 }catch(...){return 1;}
}

extern "C" int r5_gop_placement(const U* caps,size_t nc,const U* lanes,size_t nl,
    const U* sizes,size_t nj,U* output,size_t no) noexcept {
    return placement(caps,nc,lanes,nl,sizes,nj,output,no,false);
}
extern "C" int r5_gop_placement_long(const U* caps,size_t nc,const U* lanes,size_t nl,
    const U* sizes,size_t nj,U* output,size_t no) noexcept {
    return placement(caps,nc,lanes,nl,sizes,nj,output,no,true);
}

extern "C" int r5_gop_placement_dual_long(const U* caps,size_t nc,const U* lanes,size_t nl,
    const U* sizes,size_t nj,U* output,size_t no) noexcept {
    return placement(caps,nc,lanes,nl,sizes,nj,output,no,true,2);
}

extern "C" int r5_gop_placement_triple_long(const U* caps,size_t nc,const U* lanes,size_t nl,
    const U* sizes,size_t nj,U* output,size_t no) noexcept {
    return placement(caps,nc,lanes,nl,sizes,nj,output,no,true,3);
}
