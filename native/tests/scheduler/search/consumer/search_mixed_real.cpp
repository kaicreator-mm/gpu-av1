#include "hetero/session_choice.hpp"
#include "hetero/epoch_slots.hpp"
#include "hetero/prefetch_window.hpp"
// Derived from accepted G03 generated_real.cpp; reuse its actual provider witness.
// Actual S02 step routing and replica authority witness. The neutral
// executor has no codec or CUDA dependency. This backend implements
// one bounded integer workload, using CPU workers and CUDA driver.
#include "hetero/device_plan.hpp"
#include "hetero/physical_graph.hpp"
#include <fstream>
#include "hetero/cpu_provider.hpp"
#include "hetero/cuda_driver.hpp"
#include "hetero/cuda_completion.hpp"
#include "hetero/host_profile.hpp"
#include <algorithm>
#include <chrono>
#include <cstring>
#include <iostream>
#include <stdexcept>
#include <string>
#include <thread>
#include <utility>
#include <set>
#include <sys/resource.h>
namespace {
using namespace hetero;
using Clock=std::chrono::steady_clock;
void need(bool b,const char* m){if(!b)throw std::logic_error(m);}
void check(int rc,const char* m){if(rc)throw std::runtime_error(std::string(m)+":"+std::to_string(rc));}
constexpr size_t n=131072,bytes=n*4,groups=12,stages=4;
// Separate actual process budget from planned replica allocation. The
// earlier 128 MiB diagnostic exceeded its whole-process RSS envelope.
// This is a conservative, explicit calibration reservation, not a
// change to the product resource policy.
constexpr uint64_t host_limit=256ULL*1024*1024,control_bytes=192ULL*1024*1024+device_priority_control_bytes;
uint64_t rss(){
    rusage usage{};need(getrusage(RUSAGE_SELF,&usage)==0,"RSS observation");
    return uint64_t(usage.ru_maxrss)*1024;
}
constexpr char ptx[]=R"ptx(
.version 6.0
.target sm_70
.address_size 64
.visible .entry transform(.param .u64 src,.param .u64 dst,.param .u32 n) {
.reg .pred %p;
.reg .b32 %r<10>;
.reg .b64 %d<6>;
ld.param.u64 %d0,[src];
ld.param.u64 %d3,[dst];
ld.param.u32 %r0,[n];
mov.u32 %r1,%ctaid.x;
mov.u32 %r2,%ntid.x;
mov.u32 %r3,%tid.x;
mad.lo.u32 %r4,%r1,%r2,%r3;
setp.ge.u32 %p,%r4,%r0;
@%p bra DONE;
mul.wide.u32 %d1,%r4,4;
add.u64 %d2,%d0,%d1;
add.u64 %d4,%d3,%d1;
ld.global.u32 %r5,[%d2];
mov.u32 %r8,32;
LOOP:
mul.lo.u32 %r6,%r5,1664525;
add.u32 %r7,%r6,1013904223;
shr.u32 %r9,%r7,13;
xor.b32 %r5,%r7,%r9;
sub.u32 %r8,%r8,1;
setp.ne.u32 %p,%r8,0;
@%p bra LOOP;
st.global.u32 [%d4],%r5;
DONE: ret;
}
)ptx";
std::vector<uint32_t> media(groups*n);
uint32_t input(size_t g,size_t j){return media.at(g*n+j);}
uint32_t transform(uint32_t x){for(unsigned i=0;i<32;i++){x=x*1664525U+1013904223U;x^=x>>13;}return x;}
uint32_t oracle(uint32_t x){uint64_t y=x;for(size_t i=0;i<32*stages;i++){y=(y*1664525ULL+1013904223ULL)&0xffffffffULL;y^=y/8192ULL;}return uint32_t(y);}
struct Immediate final:CompletionEvent{
    explicit Immediate(const Operation& op):CompletionEvent(op){}
    EventStatus poll()override{return EventStatus::complete;}
    bool quiesce()noexcept override{return true;}
};
// Test-consumer owner, not a new runtime/provider ABI. Only immutable
// CUDA context and module survive a successfully retired window.
struct DriverSession {
    std::unique_ptr<CudaDriver> api;
    void *ctx{},*mod{},*kernel{};
    bool busy{},closed{};
    size_t creations{},fault_launches{};
    void acquire(){
        need(!closed&&!busy,"session ownership");
        busy=true;
        if(ctx)return;
        api=std::make_unique<CudaDriver>();
        check(api->init(0),"init");int dev;check(api->dev(&dev,0),"device");check(api->ctx_create(&ctx,0,dev),"context");
        ++creations;
        check(api->load(&mod,ptx),"load");check(api->function(&kernel,mod,"transform"),"function");
        int local=0,shared=0;check(api->fn_attr(&local,3,kernel),"local");check(api->fn_attr(&shared,1,kernel),"shared");need(!local&&!shared,"scratch");
    }
    bool close()noexcept{
        if(closed)return !ctx;
        closed=true;busy=false;
        if(!ctx)return true;
        bool ok=api->ctx_sync()==0;
        if(ok&&mod)ok=api->unload(mod)==0;
        const auto rc=api->ctx_destroy(ctx);
        if(rc==0)ctx=nullptr;
        return ok&&rc==0;
    }
    ~DriverSession(){close();}
};
struct Backend final:DevicePlanBackend{
    struct Buffer{Location loc;std::vector<uint32_t> normal;void* pinned{};uint64_t device{};std::optional<ReplicaKey> owner;bool used{};};
    struct Binding{size_t slot;bool retired{};};
    struct Lane{void* stream{},*begin{},*end{};bool busy{};};
    struct Interval{char kind;double begin,end;};
    bool gpu,stopped{},safe{},destroyed{},poisoned{};
    bool fault;
    bool boundary{};
    std::vector<uint64_t> verified=std::vector<uint64_t>(groups);
    std::vector<uint8_t> verified_ready=std::vector<uint8_t>(groups);
    const ExecutionPlan* expected_plan{};
    const std::vector<PhysicalCommitTrace>* expected_commits{};
    DriverSession& session;
    const Id window_id;
    const bool keep_context;
    CudaDriver* api{};
    void *ctx{},*kernel{},*origin{};
    uint64_t finish_ns{};
    bool window_released{};
    std::map<ReplicaKey,Binding> buffers;
    std::vector<Buffer> pool;
    uint64_t reused{},host_slots{},device_slots{},expected_reuses{};
    std::map<Id,Location> locations;
    std::vector<Lane> compute,dma;
    std::unique_ptr<CpuProvider> cpu;
    std::vector<Interval> intervals;
    Clock::time_point clock_origin;
    double origin_uncertainty_ns{};
    uint64_t gpu_ops{},h2d{},d2h{},commits{},retired{},gpu_stage_resident_reads{};
    std::vector<uint64_t> digests=std::vector<uint64_t>(groups);
    std::vector<std::vector<uint32_t>> expected;
    explicit Backend(bool use_gpu,DriverSession& owner,Id id,bool keep,bool fail=false):gpu(use_gpu),fault(fail),session(owner),window_id(id),keep_context(keep),expected(groups,std::vector<uint32_t>(n)){
        for(size_t g=0;g<groups;g++)for(size_t j=0;j<n;j++)expected[g][j]=oracle(input(g,j));
    }
    ~Backend()override{abort();}
    Buffer& buffer(ReplicaKey k){auto& b=buffers.at(k);auto& x=pool.at(b.slot);need(!b.retired&&x.owner==k,"retired or foreign backing");return x;}
    const Buffer& buffer(ReplicaKey k)const{auto& b=buffers.at(k);auto& x=pool.at(b.slot);need(!b.retired&&x.owner==k,"retired or foreign backing");return x;}
    void claim(ReplicaKey k){
        auto& b=buffers.at(k);auto& x=pool.at(b.slot);
        need(!b.retired&&!x.owner,"physical slot still live");
        if(x.used)++reused;
        x.used=true;x.owner=k;
    }
    uint32_t* host(Buffer& b){need(b.loc!=Location::device,"host access");return b.pinned?static_cast<uint32_t*>(b.pinned):b.normal.data();}
    const uint32_t* host(const Buffer& b)const{need(b.loc!=Location::device,"host access");return b.pinned?static_cast<const uint32_t*>(b.pinned):b.normal.data();}
    Credits prepare(const PlanRequest& req,const ExecutionPlan& plan)override{
        need(!cpu&&!api&&!stopped&&req.profile.gpu_admitted==gpu,"prepare authority");
        need(expected_plan&&plan.steps.size()==expected_plan->steps.size()&&plan.estimated_ns==expected_plan->estimated_ns&&
            plan.resident==expected_plan->resident&&plan.retirements==expected_plan->retirements&&plan.epochs==expected_plan->epochs,"generated plan identity");
        for(size_t i=0;i<plan.steps.size();++i){
            const auto& a=plan.steps[i];const auto& b=expected_plan->steps[i];
            need(a.kind==b.kind&&a.task==b.task&&a.device==b.device&&a.implementation==b.implementation&&
                a.start_ns==b.start_ns&&a.end_ns==b.end_ns&&a.charge==b.charge&&a.predecessors==b.predecessors&&
                a.version==b.version&&a.from==b.from&&a.to==b.to&&a.bytes==b.bytes,"generated exact step");
        }
        for(auto& s:req.storage)locations.emplace(s.id,s.location);
        // Use the same generic physical slot assignment as CPU witnesses.
        // Existing backend still owns actual driver allocation and proof.
        auto layout=make_epoch_slot_layout(req,plan);
        need(layout.status==EpochSlotStatus::valid,"generic epoch layout");
        Credits allocated=layout.footprint;expected_reuses=layout.reuses;
        for(const auto& x:layout.bindings){
            need(x.bytes==bytes&&x.slot&&x.slot<=pool.size()+1,"exact whole slot");
            auto loc=locations.at(x.storage);
            if(x.slot==pool.size()+1){
                pool.push_back({loc,{},nullptr,0,{},false});
                if(loc==Location::device)++device_slots;else ++host_slots;
            }else need(pool.at(x.slot-1).loc==loc,"same slot location");
            need(buffers.emplace(ReplicaKey{x.version,x.storage},Binding{x.slot-1,false}).second,"replica duplicate");
        }
        need(pool.size()==layout.slots&&allocated==plan.resident,"exact physical allocation");
        for(size_t i=0;i<allocated.v.size();i++)need(allocated.v[i]<=req.profile.admitted.v[i],"physical cap");
        if(gpu){
            session.acquire();api=session.api.get();ctx=session.ctx;kernel=session.kernel;
            for(auto& d:req.devices)if(d.kind==DeviceKind::cuda||d.kind==DeviceKind::dma){
                auto& v=d.kind==DeviceKind::cuda?compute:dma;v.resize(d.lanes);
                for(auto& x:v){check(api->stream_create(&x.stream,1),"stream");check(api->event_create(&x.begin,0),"begin");check(api->event_create(&x.end,0),"end");}
            }
            check(api->event_create(&origin,0),"origin");
        }
        for(auto& b:pool){
            if(b.loc==Location::device){need(gpu,"device authority");check(api->alloc(&b.device,bytes),"device buffer");}
            else if(b.loc==Location::pinned){need(gpu,"pinned authority");check(api->pin(&b.pinned,bytes,0),"pinned buffer");}
            else b.normal.resize(n);
        }
        for(auto& d:req.data)for(auto loc:d.initial_locations){
            claim({d.version,loc});auto& b=buffer({d.version,loc});auto* p=host(b);
            auto group=d.version.object-1;need(group<groups&&d.version.session==window_id&&d.version.version==1,"initial input");
            for(size_t j=0;j<n;j++)p[j]=input(group,j);
        }
        // Worker-only timing entries are preallocated by task identity.
        cpu_intervals.resize(groups*(stages+1));
        cpu=std::make_unique<CpuProvider>(req.profile,CpuLimits{1,sizeof(Id),2},std::vector<CpuImplementation>{{1,[this](int,std::span<const DataAccess> a,std::span<const std::byte> payload){
            Id id;std::memcpy(&id,payload.data(),sizeof id);need(id&&id<=groups*stages&&a.size()==2,"CPU descriptor");
            auto begin=Clock::now();
            auto& src=std::as_const(*this).buffer({a[0].data,1});auto& dst=buffer({a[1].data,1});
            auto* in=host(src);auto* out=host(dst);
            for(size_t j=0;j<n;j++)out[j]=transform(in[j]);
            auto end=Clock::now();
            cpu_intervals[id-1]={ 'C',double(std::chrono::duration_cast<std::chrono::nanoseconds>(begin-clock_origin).count()),double(std::chrono::duration_cast<std::chrono::nanoseconds>(end-clock_origin).count()) };
        }},{4,[this](int,std::span<const DataAccess> a,std::span<const std::byte> payload){
            Id id;std::memcpy(&id,payload.data(),sizeof id);
            need(boundary&&id>groups*stages&&id<=groups*(stages+1)&&a.size()==1&&!a[0].write,"verify descriptor");
            auto g=id-groups*stages-1;
            need(a[0].data==DataVersion{window_id,g+1,stages+1}&&a[0].bytes==bytes&&!a[0].offset,"verify final extent");
            auto begin=Clock::now();
            const auto* out=host(std::as_const(*this).buffer({a[0].data,1}));
            uint64_t hash=1469598103934665603ULL;
            for(size_t j=0;j<n;++j){need(out[j]==expected[g][j],"element oracle");hash=(hash^out[j])*1099511628211ULL;}
            verified[g]=hash;verified_ready[g]=1;
            auto end=Clock::now();
            cpu_intervals[id-1]={'C',double(std::chrono::duration_cast<std::chrono::nanoseconds>(begin-clock_origin).count()),double(std::chrono::duration_cast<std::chrono::nanoseconds>(end-clock_origin).count())};
        }}});
        clock_origin=Clock::now();
        if(gpu){check(api->record(origin,compute.at(0).stream),"anchor");check(api->ctx_sync(),"anchor sync");origin_uncertainty_ns=double(std::chrono::duration_cast<std::chrono::nanoseconds>(Clock::now()-clock_origin).count());}
        return allocated;
    }
    std::vector<ReplicaSlot> replica_slots()const override{
        std::vector<ReplicaSlot> out;out.reserve(buffers.size());
        for(auto& [k,b]:buffers)out.push_back({k,b.slot+1,bytes});
        return out;
    }
    std::vector<Interval> cpu_intervals;
    std::optional<uint64_t> cpu_epoch()const override{return cpu?std::optional<uint64_t>(cpu->completion_epoch()):std::nullopt;}
    void wait_cpu(uint64_t e)override{cpu->wait_completion(e);}
    bool available(const PlanStep& s)const override{
        if(stopped||poisoned)return false;
        if(s.device==1)return s.kind==StepKind::commit||cpu->available();
        const auto& lanes=s.kind==StepKind::transfer?dma:compute;
        return std::any_of(lanes.begin(),lanes.end(),[](auto& l){return !l.busy;});
    }
    std::unique_ptr<CompletionEvent> submit(const PlanStep& s,const Operation& op,std::span<const DataAccess> a)override{
        need(!stopped&&!poisoned,"stopped provider");
        if(s.kind==StepKind::commit){
            need(boundary?(a.size()==1&&!a[0].write):(a.size()==2&&a[1].write),"commit descriptor");
            need(expected_commits&&std::count_if(expected_commits->begin(),expected_commits->end(),[&](const auto& x){
                return x.selected&&x.task==s.task&&x.device==s.device&&x.implementation==(boundary?5:3);
            })==1,"registered commit binding");
            auto event=std::make_unique<Immediate>(op);
            // Event becomes visible only after synchronous commit returns.
            const auto& final=a[boundary?0:1];
            auto g=final.data.object-1;need(g<groups&&final.data.session==window_id&&final.data.version==stages+1,"final version");
            if(boundary){need(verified_ready[g],"actual verifier proof");digests[g]=verified[g];++commits;return event;}
            auto* out=host(buffer({a[1].data,1}));uint64_t hash=1469598103934665603ULL;
            for(size_t j=0;j<n;j++){need(out[j]==expected[g][j],"element oracle");hash=(hash^out[j])*1099511628211ULL;}
            digests[g]=hash;++commits;return event;
        }
        if(s.kind==StepKind::transfer)claim({s.version,s.to});
        else if(s.kind==StepKind::compute)for(auto access:a)if(access.write)claim({access.data,s.device==1?1:2});
        if(s.device==1){
            need(s.kind==StepKind::compute&&(s.implementation==1||(boundary&&s.implementation==4)),"CPU route");
            return cpu->submit({s.implementation,op,a,std::as_bytes(std::span(&s.task,1))});
        }
        need(gpu&&api,"GPU authority");
        auto& lanes=s.kind==StepKind::transfer?dma:compute;
        auto it=std::find_if(lanes.begin(),lanes.end(),[](auto& l){return !l.busy;});need(it!=lanes.end(),"lane pressure");
        auto* l=&*it;
        char kind=s.kind==StepKind::compute?'G':s.from==1?'U':'D';
        return std::make_unique<CudaCompletion>(op,[&,l,kind]{
            l->busy=true;check(api->record(l->begin,l->stream),"begin");
            if(s.kind==StepKind::transfer){
                need(s.device==3&&s.bytes==bytes,"DMA route");
                auto& src=buffer({s.version,s.from});auto& dst=buffer({s.version,s.to});
                if(kind=='U'){
                    need(src.loc==Location::pinned&&dst.loc==Location::device,"H2D replica");
                    check(api->h2d(dst.device,src.pinned,bytes,l->stream),"H2D");h2d+=bytes;
                }else{
                    need(src.loc==Location::device&&dst.loc==Location::pinned,"D2H replica");
                    check(api->d2h(dst.pinned,src.device,bytes,l->stream),"D2H");d2h+=bytes;
                }
            }else{
                need(s.device==2&&s.implementation==2&&a.size()==2,"CUDA route");
                auto& src=buffer({a[0].data,2});auto& dst=buffer({a[1].data,2});
                need(src.loc==Location::device&&dst.loc==Location::device,"CUDA resident read/write");
                auto num=uint32_t(n);void* args[]{&src.device,&dst.device,&num};
                check(api->launch(kernel,(num+255)/256,1,1,256,1,1,0,l->stream,args,nullptr),"launch");
                if(a[0].data.version==3)++gpu_stage_resident_reads;
                ++gpu_ops;
            }
            check(api->record(l->end,l->stream),"end");
            // Actual device work has been enqueued, then inject owner
            // failure, not a hardware fault. CudaCompletion aborts.
            if(fault&&kind=='G'){++session.fault_launches;throw std::runtime_error("injected after actual CUDA launch");}
        },[this,l,kind]{
            need(!poisoned,"terminal device");int rc=api->query(l->end);if(rc==600)return false;check(rc,"query");
            float begin=0,end=0;check(api->elapsed(&begin,origin,l->begin),"begin timing");check(api->elapsed(&end,origin,l->end),"end timing");
            need(begin>=0&&end>=begin,"event interval");
            intervals.push_back({kind,double(begin)*1e6,double(end)*1e6});l->busy=false;return true;
        },[this]{poisoned=true;return !ctx||api->ctx_sync()==0;});
    }
    void retire(ReplicaKey k)override{auto& b=buffer(k);b.owner.reset();buffers.at(k).retired=true;++retired;}
    bool stop_cuda(bool sealed=false)noexcept{
        if(stopped)return safe;
        stopped=true;
        if(!ctx){safe=session.close();return safe;}
        bool ok=api->ctx_sync()==0;
        if(ok){
            auto record=[&](int rc){ok=ok&&rc==0;};
            for(auto* v:{&compute,&dma})for(auto& l:*v){
                ok=ok&&!l.busy;
                if(l.begin)record(api->event_destroy(l.begin));
                if(l.end)record(api->event_destroy(l.end));
                if(l.stream)record(api->stream_destroy(l.stream));
            }
            if(origin)record(api->event_destroy(origin));
            for(auto& b:pool){
                ok=ok&&!b.owner;
                if(b.device)record(api->free(b.device));
                if(b.pinned)record(api->unpin(b.pinned));
            }
        }
        ctx=nullptr;
        window_released=ok&&sealed;
        if(ok&&sealed&&keep_context){session.busy=false;safe=true;return true;}
        const bool closed_ok=session.close();
        destroyed=closed_ok;
        safe=ok&&closed_ok;return safe;
    }
    bool abort()noexcept override{cpu.reset();return stop_cuda();}
    void finish()override{
        const auto begin=Clock::now();
        need(retired==buffers.size()&&reused==expected_reuses&&std::all_of(buffers.begin(),buffers.end(),[](auto& e){return e.second.retired;}),"live replicas or reuse mismatch");
        cpu.reset();need(stop_cuda(true),"teardown");
        finish_ns=std::chrono::duration_cast<std::chrono::nanoseconds>(Clock::now()-begin).count();
    }
    // Estimate correlated intervals from one device timestamp anchor,
    // with the host bracket reported. Not a formal cross-clock bound.
    double overlap(char kind)const{
        double total=0;
        std::vector<std::pair<double,double>> device;
        for(auto x:intervals)if(x.kind==kind|| (kind=='T'&&(x.kind=='U'||x.kind=='D')))device.emplace_back(x.begin+origin_uncertainty_ns,x.end);
        for(auto c:cpu_intervals)if(c.kind=='C'){
            std::vector<std::pair<double,double>> overlap;
            for(auto [a,b]:device){double lo=std::max(c.begin,a),hi=std::min(c.end,b);if(hi>lo)overlap.emplace_back(lo,hi);}
            std::sort(overlap.begin(),overlap.end());
            double last=0;
            for(auto [a,b]:overlap){a=std::max(a,last);if(b>a)total+=b-a;last=std::max(last,b);}
        }
        return total;
    }
};
}
void run_window(int argc,char** argv,Id window_id,DriverSession& session,bool keep_context,SealedSessionGuard& guard,bool inject=false){
    need(guard.begin(window_id),"owner window admission");
    try{
    using namespace hetero;
    const auto whole_begin=Clock::now();
    need(argc==4||argc==5,"search_mixed_real arm decoded.yuv chain|boundary [cold|warm]");
    const std::string arm=argv[1],family=argv[3];
    need(family=="chain"||family=="boundary","family");
    need(arm=="12-serial"||arm=="12-barrier"||arm=="12-rolling"||arm=="12-priority"||arm=="24-rolling"||arm=="24-priority","arm");
    const bool priority=arm=="12-priority"||arm=="24-priority";
    const bool serial=arm=="12-serial",barrier=arm=="12-barrier";
    const bool gpu=true,feedback=false,boundary=family=="boundary",observe=false,prefetch=true;
    const std::string mode="mixed";
    uint32_t gpu_lanes=1,dma_lanes=1;size_t window=12;
    const auto read_begin=Clock::now();
    std::ifstream f(argv[2],std::ios::binary);
    f.seekg(std::streamoff((window_id-1)*media.size()*sizeof(uint32_t)));
    f.read(reinterpret_cast<char*>(media.data()),media.size()*sizeof(uint32_t));
    need(bool(f),"actual decoded input extent");
    const auto read_end=Clock::now();
    auto before=discover_host(window_id);HostPolicy h{};
    h.reserve_bytes=8ULL*1024*1024*1024;h.ceilings[Resource::cpu_lanes]=1;
    h.ceilings[Resource::host_bytes]=host_limit;h.ceilings[Resource::task_slots]=8;h.ceilings[Resource::event_slots]=8;
    auto profile=admit_host(before,h);need(profile.cpu_ids.size()==1&&profile.admitted[Resource::host_bytes]>=control_bytes+48*1024*1024,"host capacity");
    profile.gpu_admitted=gpu;profile.admitted[Resource::device_bytes]=gpu?32*1024*1024:0;
    profile.admitted[Resource::pinned_bytes]=gpu?48*1024*1024:0;
    profile.admitted[Resource::task_slots]=profile.admitted[Resource::event_slots]=1+gpu_lanes+dma_lanes;
    std::array<HardwareStorage,2> storage{{{1,gpu?Location::pinned:Location::host,32*1024*1024,4},{2,Location::device,24*1024*1024,4}}};
    std::array<HardwareDevice,3> dev{{{1,1,DeviceKind::cpu,true,1,{}},{2,2,DeviceKind::cuda,gpu,gpu_lanes,{}},{3,0,DeviceKind::dma,gpu,dma_lanes,{}}}};
    std::array<HardwareLink,2> links{{{41,1,2,3,4,4},{42,2,1,3,4,4}}};
    HardwareProfileView hw{7,before,profile,dev,storage,links};
    Credits c{};c[Resource::cpu_lanes]=c[Resource::task_slots]=c[Resource::event_slots]=1;
    Credits d{};d[Resource::task_slots]=d[Resource::event_slots]=1;
    std::array<Capability,2> caps{{{1,1,1,1,DeviceKind::cpu,1,n,false,false,false,c},{1,2,1,2,DeviceKind::cuda,1,n,false,false,false,d}}};
    Capability callback{boundary?Id(5):Id(2),boundary?Id(5):Id(3),boundary?Id(5):Id(2),1,DeviceKind::cpu,1,n,false,false,false,c};
    Capability verifier{4,4,4,1,DeviceKind::cpu,1,n,false,false,false,c};
    std::array<RegisteredVariant,4> registry{{{caps[0],{},ReaderProofMode::terminal},{caps[1],{},ReaderProofMode::terminal},{callback,{},ReaderProofMode::terminal},{verifier,{},ReaderProofMode::terminal}}};
    auto key=[&](Capability cap){CostEvidenceKey k{};k.subject=CostSubject::compute;k.hardware=7;k.toolchain=k.driver=k.provider=1;
        k.operation=cap.operation;k.implementation=cap.implementation;k.equivalence=cap.equivalence;k.device=cap.device;
        k.shape=k.precision=k.layout=k.residency=k.pressure=Id(1000+100*gpu_lanes+10*dma_lanes+window/12);k.protocol=1;k.work_units=n;k.batch=1;k.workers=cap.device==1?1:0;k.slots=cap.device==2?gpu_lanes:0;k.link=0;k.bytes=0;return k;};
    const auto ck=key(caps[0]),dk=key(caps[1]),cc=key(callback),vk=key(verifier);
    auto up=dk;up.subject=CostSubject::transfer;up.device=3;up.link=41;up.bytes=bytes;up.work_units=1;up.slots=dma_lanes;
    auto down=up;down.link=42;
    auto query=[&](CostEvidenceKey k,CostWindowKind kind){return CostQuery{k,profile.snapshot,11,12,kind};};
    // Explicit test-only policy, not a qualified current performance model.
    // Uniform by implementation for every task, no stage-specific route.
    std::array<ConservativeCost,5> policies{{
        {ck,profile.snapshot,101,CostWindowKind::route_service,220000},
        {dk,profile.snapshot,102,CostWindowKind::route_service,100000},
        {cc,profile.snapshot,103,CostWindowKind::route_service,100000},
        {up,profile.snapshot,104,CostWindowKind::transfer_host,100000},
        {down,profile.snapshot,105,CostWindowKind::transfer_host,100000}}};
    if(feedback){
        // Explicit finite research policy from frozen calibration maxima,
        // not a current measured receipt or a guaranteed latency bound.
        for(size_t i=0;i<policies.size();++i){
            std::string value=argv[4+i];size_t parsed=0;
            auto ns=std::stoull(value,&parsed);
            need(parsed==value.size()&&ns>0&&ns<=1000000000,"bounded experimental price");
            policies[i].upper_ns=ns;policies[i].policy=201+i+(argc==13?1000+100*gpu_lanes+10*dma_lanes+window/12:0);
        }
    }
    std::vector<ConservativeCost> experimental(policies.begin(),policies.end());
    if(boundary){
        // Separate, explicitly experimental scope for verifier and
        // publish-only callback. Do not claim old commit receipt applies.
        experimental[2].policy=305+(argc==13?1000+100*gpu_lanes+10*dma_lanes+window/12:0);
        experimental.push_back({vk,profile.snapshot,Id(304+(argc==13?1000+100*gpu_lanes+10*dma_lanes+window/12:0)),CostWindowKind::route_service,policies[2].upper_ns});
    }
    std::array<TransferCostQuery,2> copies{{{41,bytes,query(up,CostWindowKind::transfer_host)},{42,bytes,query(down,CostWindowKind::transfer_host)}}};
    std::vector<DeclaredVersion> versions;std::vector<TaskDeclaration> tasks;
    std::vector<InitialReplica> replicas;std::vector<RouteCostQuery> queries;
    std::vector<RegisteredCommit> commits;std::vector<CommitCostQuery> commit_queries;
    std::array<std::array<DataAccess,2>,groups*stages> access{};
    std::array<DataAccess,groups> verify_access{};
    for(size_t g=0;g<groups;++g){
        DataVersion initial{window_id,g+1,1};versions.push_back({initial,bytes,VersionOrigin::external,false,true});replicas.push_back({initial,1});
        for(size_t stage=0;stage<stages;++stage){
            size_t i=g*stages+stage;DataVersion in{window_id,g+1,stage+1},out{window_id,g+1,stage+2};
            versions.push_back({out,bytes,VersionOrigin::produced,false,true});access[i]={DataAccess{in,0,bytes,false},DataAccess{out,0,bytes,true}};
            const bool last=stage==stages-1&&!boundary;
            tasks.push_back({{i+1,1,last?Id(50):0,last?Id(g+1):0,{},access[i],n},1,caps});
            queries.push_back({i+1,query(ck,CostWindowKind::route_service)});
            queries.push_back({i+1,query(dk,CostWindowKind::route_service)});
            if(last)commit_queries.push_back({i+1,query(cc,CostWindowKind::route_service)});
        }
    }
    if(boundary)for(size_t g=0;g<groups;++g){
        Id id=groups*stages+g+1;
        verify_access[g]={{window_id,g+1,stages+1},0,bytes,false};
        tasks.push_back({{id,verifier.operation,50,g+1,{},std::span(&verify_access[g],1),n},verifier.equivalence,std::span(&verifier,1)});
        queries.push_back({id,query(vk,CostWindowKind::route_service)});
        commit_queries.push_back({id,query(cc,CostWindowKind::route_service)});
    }
    commits.push_back({50,callback});
    PlanLimits limits{};limits.epoch_tasks=window;
    auto graph=generate_semantic_graph({versions,tasks,{}});need(bool(graph.graph),"semantic graph");
    auto q24=queries;auto c24=copies;auto commit24=commit_queries;auto price24=experimental;
    const Id next_pressure=1112;
    for(auto& q:q24)q.query.key.pressure=next_pressure;
    for(auto& q:c24)q.query.key.pressure=next_pressure;
    for(auto& q:commit24)q.query.key.pressure=next_pressure;
    // Explicit research-only distinct prices, deliberately lower to
    // exercise candidate selection, not a qualified cost measurement.
    for(auto& p:price24){p.key.pressure=next_pressure;p.policy+=1000;p.upper_ns/=2;}
    OptimizationInput iq{};iq.variants=registry;iq.replicas=replicas;iq.commits=commits;iq.limits=limits;iq.control_bytes=control_bytes;
    std::array<SearchScope,2> scopes{{{12,1111,queries,{},copies,commit_queries,{},experimental},{24,1112,q24,{},c24,commit24,{},price24}}};
    const auto search_begin=Clock::now();
    auto portfolio=search_portfolio(*graph.graph,hw,iq,scopes,{});
    const auto search_ns=std::chrono::duration_cast<std::chrono::nanoseconds>(Clock::now()-search_begin).count();
    need(portfolio.status==SearchStatus::valid&&portfolio.selected&&portfolio.scopes.size()==2,"generated portfolio");
    const size_t scope=arm.rfind("24-",0)==0?1:0;
    const auto it=std::find_if(portfolio.candidates.begin(),portfolio.candidates.end(),[&](const auto& c){
        return c.scope==scope&&c.transform==SearchTransform::identity&&c.disposition==SearchDisposition::eligible;
    });
    need(it!=portfolio.candidates.end(),"eligible identity candidate");
    const size_t index=size_t(it-portfolio.candidates.begin());
    const auto* chosen=portfolio.physical(index);need(chosen,"owning candidate");
    window=portfolio.scopes[scope].epoch_tasks;
    auto result=*chosen;
    const auto baseline_estimate=portfolio.candidates.front().metrics.estimated_ns;
    const size_t estimate_choice=*portfolio.selected, pareto_count=portfolio.pareto.size();
    const Id pressure=portfolio.scopes[scope].pressure;
    // Release all other owning plans before checked execution. The selected
    // request is independently owned and the executor rebuilds it.
    portfolio=SearchPortfolio{};
    need(result.request&&result.request->execution_view().limits.epoch_tasks==window,"selected immutable request");
    need(result.status==PhysicalStatus::valid&&result.request,"generated physical request");
    // Destroy all borrowed semantic source vectors before execution.
    graph.graph.reset();versions.clear();tasks.clear();queries.clear();replicas.clear();commit_queries.clear();commits.clear();
    size_t cpu_steps=0,gpu_steps=0,transfers=0;
    for(const auto& step:result.plan.steps){
        if(step.kind==StepKind::compute){cpu_steps+=step.device==1;gpu_steps+=step.device==2;}
        if(step.kind==StepKind::transfer)++transfers;
    }
    need(cpu_steps+gpu_steps==groups*(stages+size_t(boundary))&&(feedback||cpu_steps)&&(!gpu||(gpu_steps&&transfers)),"generated route");
    need(gpu||(!gpu_steps&&!transfers),"generated CPU only");
    const auto oracle_begin=Clock::now();
    Backend backend(gpu,session,window_id,keep_context,inject);backend.boundary=boundary;backend.expected_plan=&result.plan;backend.expected_commits=&result.commits;
    const auto oracle_end=Clock::now();
    auto req=result.request->execution_view();
    std::vector<DeviceObservation> observations;observations.reserve(result.plan.steps.size());
    DeviceObserver observer;
    if(observe)observer=[&](const DeviceObservation& o){
        need(o.step<result.plan.steps.size()&&o.elapsed_ns&&!o.retained,"actual observation");
        const auto& step=result.plan.steps[o.step];
        need(o.kind==step.kind&&o.task==step.task&&o.device==step.device&&o.implementation==step.implementation&&
            o.from==step.from&&o.to==step.to&&o.bytes==step.bytes,"exact observed route");
        observations.push_back(o);
    };
    auto path=analyze_critical_path(result.plan);need(path.valid,"actual exact path");
    std::vector<uint64_t> ranks(result.plan.steps.size());
    for(const auto& p:path.priorities)ranks.at(p.step)=p.remaining_ns;
    PrefetchWindow candidate;
    if(prefetch){
        candidate=planned_prefetch_window(req,result.plan);
        need(candidate.status==PrefetchStatus::candidate&&!candidate.copies.empty(),"planned prefetch candidate");
        need(planned_prefetch_window(req,result.plan,0).status==PrefetchStatus::budget,"zero copy budget");
        need(planned_prefetch_window(req,result.plan,64,0).status==PrefetchStatus::budget,"zero byte budget");
        auto malformed=result.plan;malformed.epochs.front().end_step=0;
        need(planned_prefetch_window(req,malformed).status==PrefetchStatus::invalid,"malformed epoch");
        const auto& first=candidate.copies.front();
        malformed=result.plan;malformed.steps.at(first.consumer).predecessors.push_back(first.step);
        need(planned_prefetch_window(req,malformed).status==PrefetchStatus::invalid,"duplicate copy dependency");
        malformed=result.plan;malformed.steps.at(first.step).device=1;
        need(planned_prefetch_window(req,malformed).status==PrefetchStatus::invalid,"unregistered DMA engine");
        malformed=result.plan;malformed.steps.at(first.step).from=malformed.steps.at(first.step).to;
        need(planned_prefetch_window(req,malformed).status==PrefetchStatus::invalid,"invalid copy direction");
    }
    uint64_t plan_digest=1469598103934665603ULL;
    auto mix=[&](uint64_t x){plan_digest=(plan_digest^x)*1099511628211ULL;};
    for(const auto& step:result.plan.steps){
        mix(uint64_t(step.kind));mix(step.task);mix(step.device);mix(step.implementation);mix(step.bytes);mix(step.from);mix(step.to);
        mix(step.version.session);mix(step.version.object);mix(step.version.version);
        mix(step.start_ns);mix(step.end_ns);mix(step.predecessors.size());
        for(auto p:step.predecessors)mix(p);
    }
    const auto exec_begin=Clock::now();
    const auto s=priority?execute_device_plan_prioritized(req,result.request->control_bytes(),result.plan,backend,{ranks,32},true,observer):
        execute_device_plan_checked(req,result.request->control_bytes(),result.plan,backend,serial,DeviceDispatch::queues,true,(barrier||serial)?DeviceExecution::epoch_barrier:DeviceExecution::rolling,observer);
    const auto exec_end=Clock::now();
    std::vector<size_t> launch_order(s.trace.size());for(size_t i=0;i<launch_order.size();++i)launch_order[i]=i;
    std::sort(launch_order.begin(),launch_order.end(),[&](auto a,auto b){return s.trace[a].admit_ns!=s.trace[b].admit_ns?s.trace[a].admit_ns<s.trace[b].admit_ns:a<b;});
    uint64_t launch_digest=1469598103934665603ULL;
    for(auto i:launch_order)launch_digest=(launch_digest^i)*1099511628211ULL;
    need(priority||(!s.priority_passes&&!s.priority_reorders),"default priority disabled");
    size_t early_copies=0;uint64_t early_bytes=0,lead_ns=0;
    for(const auto& c:candidate.copies){
        const auto& t=s.trace.at(c.step);
        const auto& consumer=s.trace.at(c.consumer);
        need(t.admit_ns&&t.final_proof_ns&&t.done_ns&&t.done_ns<=consumer.admit_ns,"actual transfer before consumer");
        uint64_t earlier_done=0;
        for(size_t i=0;i<result.plan.epochs[c.epoch].first_step;++i)
            earlier_done=std::max(earlier_done,s.trace.at(i).done_ns);
        if(t.admit_ns<earlier_done){++early_copies;early_bytes+=c.bytes;lead_ns+=earlier_done-t.admit_ns;}
    }
    need((!barrier&&!serial)||!early_copies,"barrier no early copy");
    if(observe){
        need(observations.size()==s.proofs,"complete observation coverage");
        std::set<size_t> seen;
        for(const auto& o:observations)need(seen.insert(o.step).second,"unique observed step");
    }
    need(s.computes==groups*(stages+size_t(boundary))&&s.commits==groups&&s.transfers==transfers&&s.proofs==s.computes+s.commits+s.transfers&&s.terminal==Credits{}&&backend.retired==s.retired,"actual proof counts");
    need(backend.gpu_ops==gpu_steps&&backend.commits==groups&&s.epochs==result.plan.epochs.size()&&backend.reused>0,"actual generated routes");
    need(backend.reused+backend.pool.size()==s.retired,"actual slot generations");
    const auto verify_begin=Clock::now();
    uint64_t digest=1469598103934665603ULL;
    for(size_t g=0;g<groups;++g){uint64_t want=1469598103934665603ULL;for(size_t j=0;j<n;++j)want=(want^oracle(input(g,j)))*1099511628211ULL;need(backend.digests[g]==want,"independent oracle");digest=(digest^want)*1099511628211ULL;}
    const auto verify_end=Clock::now();
    need(s.h2d==backend.h2d&&s.d2h==backend.d2h&&swap_quiet(before,discover_host(window_id+1)),"actual DMA and swap");
    need(backend.window_released&&(!gpu||(keep_context?!session.busy&&session.ctx!=nullptr:backend.destroyed)),"sealed CUDA window");
    need(rss()<=profile.admitted[Resource::host_bytes],"process RSS over admitted envelope");
    need(guard.seal(window_id,{s.terminal,s.proofs,s.completed_steps,s.retired},result.plan.steps.size(),backend.buffers.size(),backend.window_released,true),"owner window seal");
    const auto whole_end=Clock::now();
    const auto elapsed=[](auto a,auto b){return std::chrono::duration_cast<std::chrono::nanoseconds>(b-a).count();};
    const auto whole_ns=elapsed(whole_begin,whole_end);
    std::cout<<"{\"arm\":\""<<arm<<"\",\"family\":\""<<family<<"\",\"selected_index\":"<<estimate_choice<<",\"executed_index\":"<<index<<",\"baseline_estimate\":"<<baseline_estimate<<",\"pressure\":"<<pressure<<",\"pareto_count\":"<<pareto_count<<",\"search_ns\":"<<search_ns<<",\"whole_ns\":"<<whole_ns<<",\"window_id\":"<<window_id<<",\"session_creations\":"<<session.creations<<",\"window_released\":"<<(backend.window_released?"true":"false")<<",\"read_ns\":"<<elapsed(read_begin,read_end)<<",\"prepare_graph_ns\":"<<elapsed(read_end,oracle_begin)<<",\"reference_build_ns\":"<<elapsed(oracle_begin,oracle_end)<<",\"checked_total_ns\":"<<elapsed(exec_begin,exec_end)<<",\"finish_ns\":"<<backend.finish_ns<<",\"reference_recheck_ns\":"<<elapsed(verify_begin,verify_end)<<",\"phase_remainder_ns\":"<<(whole_ns-elapsed(read_begin,read_end)-elapsed(read_end,oracle_begin)-elapsed(oracle_begin,oracle_end)-elapsed(exec_begin,exec_end)-elapsed(verify_begin,verify_end))<<",\"plan_digest\":\""<<plan_digest<<"\",\"planning_ns\":"<<s.planning_ns<<",\"setup_ns\":"<<s.setup_ns<<",\"dispatch_ns\":"<<s.dispatch_ns<<",\"wait_ns\":"<<s.wait_ns<<",\"mode\":\""<<mode<<"\",\"boundary\":"<<(boundary?"true":"false")<<",\"gpu_lanes\":"<<gpu_lanes<<",\"dma_lanes\":"<<dma_lanes<<",\"window\":"<<window<<",\"groups\":"<<groups<<",\"cpu_compute\":"<<cpu_steps<<",\"gpu_compute\":"<<gpu_steps
        <<",\"prefetch_candidates\":"<<candidate.copies.size()<<",\"prefetch_candidate_bytes\":"<<candidate.bytes<<",\"early_copies\":"<<early_copies<<",\"early_bytes\":"<<early_bytes<<",\"early_lead_ns_sum\":"<<lead_ns<<",\"transfers\":"<<s.transfers<<",\"commits\":"<<s.commits<<",\"proofs\":"<<s.proofs<<",\"retired\":"<<s.retired
        <<",\"h2d_bytes\":"<<s.h2d<<",\"d2h_bytes\":"<<s.d2h<<",\"reused_slots\":"<<backend.reused
        <<",\"resident_host_bytes\":"<<s.resident[Resource::host_bytes]<<",\"resident_device_bytes\":"<<s.resident[Resource::device_bytes]<<",\"resident_pinned_bytes\":"<<s.resident[Resource::pinned_bytes]<<",\"peak_active\":"<<s.peak_active<<",\"wall_ns\":"<<s.wall_ns<<",\"peak_rss_bytes\":"<<rss()
        <<",\"priority_passes\":"<<s.priority_passes<<",\"priority_reorders\":"<<s.priority_reorders<<",\"priority_ns\":"<<s.priority_ns<<",\"launch_digest\":\""<<launch_digest<<"\""<<",\"estimated_ns\":"<<s.estimated_ns<<",\"cpu_gpu_overlap_estimate_ns\":"<<backend.overlap('G')
        <<",\"cpu_dma_overlap_estimate_ns\":"<<backend.overlap('T')<<",\"anchor_bracket_ns\":"<<backend.origin_uncertainty_ns
        <<",\"digest\":\""<<digest<<"\",\"exact\":true,\"plan_identity\":true,\"terminal_zero\":true,\"context_destroyed\":"<<(backend.destroyed?"true":"false")<<"}\n";
    if(observe){
        std::cout<<"{\"observations\":[";
        for(size_t i=0;i<observations.size();++i){
            const auto& o=observations[i];
            const auto& step=result.plan.steps[o.step];
            const char* category=o.kind==StepKind::commit?"commit":o.kind==StepKind::transfer?(o.from==1?"h2d":"d2h"):(o.device==1?(o.implementation==4?"verify":"cpu"):"gpu");
            const Id implementation=o.kind==StepKind::commit?callback.implementation:o.kind==StepKind::transfer?Id(2):o.implementation;
            const Id operation=o.kind==StepKind::commit?callback.operation:o.kind==StepKind::transfer?Id(1):o.operation;
            if(i)std::cout<<",";
            std::cout<<"{\"step\":"<<o.step<<",\"task\":"<<o.task<<",\"category\":\""<<category
                <<"\",\"device\":"<<o.device<<",\"implementation\":"<<implementation<<",\"operation\":"<<operation
                <<",\"from\":"<<o.from<<",\"to\":"<<o.to<<",\"items\":"<<o.items<<",\"bytes\":"<<o.bytes
                <<",\"lanes\":"<<o.lanes<<",\"raw_implementation\":"<<o.implementation<<",\"raw_operation\":"<<o.operation<<",\"elapsed_ns\":"<<o.elapsed_ns
                <<",\"planned_ns\":"<<step.end_ns-step.start_ns<<"}";
        }
        std::cout<<"],\"device_events\":[";
        for(size_t i=0;i<backend.intervals.size();++i){
            auto x=backend.intervals[i];if(i)std::cout<<",";
            std::cout<<"{\"kind\":\""<<x.kind<<"\",\"begin_ns\":"<<x.begin<<",\"end_ns\":"<<x.end<<"}";
        }
        std::cout<<"],\"cpu_body_intervals\":[";
        bool first=true;
        for(size_t i=0;i<backend.cpu_intervals.size();++i){
            auto x=backend.cpu_intervals[i];if(x.kind!='C')continue;
            if(!first)std::cout<<",";
            first=false;
            std::cout<<"{\"task\":"<<i+1<<",\"begin_ns\":"<<x.begin<<",\"end_ns\":"<<x.end<<"}";
        }
        std::cout<<"],\"policy_ns\":[";
        for(size_t i=0;i<experimental.size();++i){if(i)std::cout<<",";std::cout<<experimental[i].upper_ns;}
        std::cout<<"],\"policy_ids\":[";
        for(size_t i=0;i<experimental.size();++i){if(i)std::cout<<",";std::cout<<experimental[i].policy;}
        std::cout<<"],\"planning_ns\":"<<s.planning_ns<<",\"setup_ns\":"<<s.setup_ns
            <<",\"dispatch_ns\":"<<s.dispatch_ns<<",\"wait_ns\":"<<s.wait_ns
            <<",\"event_polls\":"<<s.event_polls<<",\"cpu_waits\":"<<s.cpu_waits
            <<",\"dependency_edges\":"<<s.dependency_edges<<",\"alias_edges\":"<<s.alias_edges
            <<",\"cross_epoch_launches\":"<<s.cross_epoch_launches<<",\"physical_slots\":"<<s.physical_slots
            <<",\"cpu_id\":"<<profile.cpu_ids.front()<<",\"snapshot\":"<<profile.snapshot<<"}\n";
    }
    }catch(...){guard.fail();session.close();throw;}
}
int main(int argc,char** argv){try{
    need(argc==4||argc==5,"search_mixed_real arm decoded.yuv chain|boundary [cold|warm]");
    if(argc==4){DriverSession owner;SealedSessionGuard guard(1);run_window(argc,argv,1,owner,false,guard);need(guard.close(),"single seal");return 0;}
    std::string session_mode=argv[4];
    const std::string requested=session_mode;
    need((session_mode=="cold"||session_mode=="warm"||session_mode=="auto"||session_mode=="fault-first"||session_mode=="fault-second")&&std::string(argv[1])=="12-rolling","bounded sealed-window comparison");
    // Witness-specific registration, bound to slice3 exact records. No
    // extrapolation to a different provider/hardware/workload or window count.
    const SessionScope chain{7,1,1,1,1111,3,2},boundary_scope{7,1,1,2,1111,3,2};
    const std::array<SessionEvidence,2> evidence{{
        {chain,3461,3462,430,510,{933898,949568,954331},{940111,944112,959766}},
        {boundary_scope,3461,3462,430,510,{951659,954046,956697},{945210,949197,941062}}
    }};
    const auto scope=std::string(argv[3])=="chain"?chain:boundary_scope;
    const auto decision=choose_session(scope,{true,true,true,true,32ULL*1024*1024,32ULL*1024*1024},evidence);
    if(session_mode=="auto"){
        need(decision.choice!=SessionChoice::hold,"context unavailable");
        session_mode=decision.choice==SessionChoice::context_module?"warm":"cold";
    }
    if(session_mode=="fault-first"||session_mode=="fault-second"){
        DriverSession owner;SealedSessionGuard guard(2);
        const Id fail_at=session_mode=="fault-first"?1:2;
        bool rejected=false;
        try{for(Id id=1;id<=2;++id)run_window(argc,argv,id,owner,true,guard,id==fail_at);}
        catch(...){rejected=true;}
        need(rejected&&owner.fault_launches==1&&guard.poisoned()&&guard.completed()==fail_at-1,"actual injected failure latch");
        need(owner.closed&&!owner.ctx&&!owner.busy&&!guard.begin(fail_at+1),"no advance after fault");
        bool reacquire=false;try{owner.acquire();}catch(...){reacquire=true;}
        need(reacquire&&owner.creations==1,"closed owner cannot reacquire");
        std::cout<<"{\"fault_window\":"<<fail_at<<",\"completed\":"<<guard.completed()<<",\"fault_launches\":"<<owner.fault_launches<<",\"poisoned\":true,\"next_rejected\":true,\"reacquire_rejected\":true,\"context_destroyed\":true}\n";
        return 0;
    }
    const auto begin=Clock::now();
    size_t creations=0;uint64_t close_ns=0;SealedSessionGuard guard(2);
    if(session_mode=="warm"){
        DriverSession owner;
        for(Id id=1;id<=2;++id)run_window(argc,argv,id,owner,true,guard);
        need(owner.creations==1&&!owner.busy,"single sealed owner");
        const auto t=Clock::now();need(owner.close()&&!owner.ctx,"final context teardown");
        close_ns=std::chrono::duration_cast<std::chrono::nanoseconds>(Clock::now()-t).count();
        creations=owner.creations;
    }else{
        for(Id id=1;id<=2;++id){DriverSession owner;run_window(argc,argv,id,owner,false,guard);need(owner.closed&&!owner.ctx&&!owner.busy,"cold context teardown");creations+=owner.creations;}
        need(creations==2,"two cold contexts");
    }
    need(guard.close(),"both windows sealed");
    std::cout<<"{\"requested\":\""<<requested<<"\",\"decision_reason\":"<<unsigned(decision.reason)<<",\"session_mode\":\""<<session_mode<<"\",\"windows\":2,\"session_creations\":"<<creations<<",\"session_whole_ns\":"<<std::chrono::duration_cast<std::chrono::nanoseconds>(Clock::now()-begin).count()<<",\"final_close_ns\":"<<close_ns<<",\"context_destroyed\":true}\n";
    return 0;
}catch(const std::exception& e){std::cerr<<e.what()<<"\n";return 1;}}
