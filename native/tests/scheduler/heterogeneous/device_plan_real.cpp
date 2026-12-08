// Actual S02 step routing and replica authority witness. The neutral
// executor has no codec or CUDA dependency. This backend implements
// one bounded integer workload, using CPU workers and CUDA driver.
#include "hetero/device_plan.hpp"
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
constexpr uint64_t host_limit=256ULL*1024*1024,control_bytes=192ULL*1024*1024;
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
uint32_t input(size_t g,size_t j){return uint32_t((g+1)*1315423911ULL+j*2654435761ULL);}
uint32_t transform(uint32_t x){for(unsigned i=0;i<32;i++){x=x*1664525U+1013904223U;x^=x>>13;}return x;}
uint32_t oracle(uint32_t x){uint64_t y=x;for(size_t i=0;i<32*stages;i++){y=(y*1664525ULL+1013904223ULL)&0xffffffffULL;y^=y/8192ULL;}return uint32_t(y);}
struct Immediate final:CompletionEvent{
    explicit Immediate(const Operation& op):CompletionEvent(op){}
    EventStatus poll()override{return EventStatus::complete;}
    bool quiesce()noexcept override{return true;}
};
struct Backend final:DevicePlanBackend{
    struct Buffer{Location loc;std::vector<uint32_t> normal;void* pinned{};uint64_t device{};std::optional<ReplicaKey> owner;bool used{};};
    struct Binding{size_t slot;bool retired{};};
    struct Lane{void* stream{},*begin{},*end{};bool busy{};};
    struct Interval{char kind;double begin,end;};
    bool gpu,stopped{},safe{},destroyed{},poisoned{};
    bool fault;
    std::unique_ptr<CudaDriver> api;
    void *ctx{},*mod{},*kernel{},*origin{};
    std::map<ReplicaKey,Binding> buffers;
    std::vector<Buffer> pool;
    uint64_t reused{},host_slots{},device_slots{};
    std::map<Id,Location> locations;
    std::vector<Lane> compute,dma;
    std::unique_ptr<CpuProvider> cpu;
    std::vector<Interval> intervals;
    Clock::time_point clock_origin;
    double origin_uncertainty_ns{};
    uint64_t gpu_ops{},h2d{},d2h{},commits{},retired{},gpu_stage_resident_reads{};
    std::vector<uint64_t> digests=std::vector<uint64_t>(groups);
    std::vector<std::vector<uint32_t>> expected;
    explicit Backend(bool use_gpu,bool fail=false):gpu(use_gpu),fault(fail),expected(groups,std::vector<uint32_t>(n)){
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
        for(auto& s:req.storage)locations.emplace(s.id,s.location);
        std::map<DataVersion,uint64_t> sizes;
        for(auto& d:req.data)sizes.emplace(d.version,d.bytes);
        Credits allocated{};
        // Prepare fixed-size per-storage pool from the actual S02
        // epoch lifetime certificate. No driver allocation in dispatch.
        std::map<Id,std::vector<size_t>> free;
        std::map<Id,Id> device_storage;
        std::map<Id,const PlanTask*> tasks;
        std::set<ReplicaKey> live;
        std::map<ReplicaKey,const ReplicaRetirement*> retirements;
        for(auto& x:req.devices)device_storage.emplace(x.id,x.storage);
        for(auto& x:req.tasks)tasks.emplace(x.semantic.task,&x);
        for(auto& x:plan.retirements)need(retirements.emplace(ReplicaKey{x.version,x.storage},&x).second,"retirement identity");
        auto assign=[&](ReplicaKey k){
            need(sizes.at(k.first)==bytes&&live.insert(k).second,"replica layout");
            auto loc=locations.at(k.second);auto& available=free[k.second];size_t slot;
            if(!available.empty()){slot=available.back();available.pop_back();}
            else{
                slot=pool.size();pool.push_back({loc,{},nullptr,0,{},false});
                allocated[loc==Location::device?Resource::device_bytes:Resource::host_bytes]+=bytes;
                if(loc==Location::pinned)allocated[Resource::pinned_bytes]+=bytes;
                if(loc==Location::device)++device_slots;else ++host_slots;
            }
            need(buffers.emplace(k,Binding{slot,false}).second,"replica duplicate");
        };
        for(auto& d:req.data)for(auto l:d.initial_locations)assign({d.version,l});
        for(auto& ep:plan.epochs){
            for(size_t i=ep.first_step;i<ep.end_step;i++){
                auto& x=plan.steps.at(i);
                if(x.kind==StepKind::transfer)assign({x.version,x.to});
                else if(x.kind==StepKind::compute)
                    for(auto a:tasks.at(x.task)->semantic.accesses)if(a.write)assign({a.data,device_storage.at(x.device)});
            }
            for(auto k:ep.release){
                auto& x=*retirements.at(k);
                need(std::all_of(x.after.begin(),x.after.end(),[&](size_t i){return i<ep.end_step;}),"early epoch alias");
                need(live.erase(k)==1,"epoch release identity");free[k.second].push_back(buffers.at(k).slot);
            }
        }
        need(live.empty()&&buffers.size()==retirements.size()&&allocated==plan.resident,"exact physical allocation");
        for(size_t i=0;i<allocated.v.size();i++)need(allocated.v[i]<=req.profile.admitted.v[i],"physical cap");
        if(gpu){
            api=std::make_unique<CudaDriver>();
            check(api->init(0),"init");int dev;check(api->dev(&dev,0),"device");check(api->ctx_create(&ctx,0,dev),"context");
            check(api->load(&mod,ptx),"load");check(api->function(&kernel,mod,"transform"),"function");
            int local=0,shared=0;check(api->fn_attr(&local,3,kernel),"local");check(api->fn_attr(&shared,1,kernel),"shared");need(!local&&!shared,"scratch");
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
            auto group=d.version.object-1;need(group<groups&&d.version.version==1,"initial input");
            for(size_t j=0;j<n;j++)p[j]=input(group,j);
        }
        // Worker-only timing entries are preallocated by task identity.
        cpu_intervals.resize(groups*stages);
        cpu=std::make_unique<CpuProvider>(req.profile,CpuLimits{1,sizeof(Id),2},std::vector<CpuImplementation>{{1,[this](int,std::span<const DataAccess> a,std::span<const std::byte> payload){
            Id id;std::memcpy(&id,payload.data(),sizeof id);need(id&&id<=groups*stages&&a.size()==2,"CPU descriptor");
            auto begin=Clock::now();
            auto& src=std::as_const(*this).buffer({a[0].data,1});auto& dst=buffer({a[1].data,1});
            auto* in=host(src);auto* out=host(dst);
            for(size_t j=0;j<n;j++)out[j]=transform(in[j]);
            auto end=Clock::now();
            cpu_intervals[id-1]={ 'C',double(std::chrono::duration_cast<std::chrono::nanoseconds>(begin-clock_origin).count()),double(std::chrono::duration_cast<std::chrono::nanoseconds>(end-clock_origin).count()) };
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
            need(a.size()==2&&a[1].write,"commit descriptor");
            auto event=std::make_unique<Immediate>(op);
            // Event becomes visible only after synchronous commit returns.
            auto g=a[1].data.object-1;need(g<groups&&a[1].data.version==stages+1,"final version");
            auto* out=host(buffer({a[1].data,1}));uint64_t hash=1469598103934665603ULL;
            for(size_t j=0;j<n;j++){need(out[j]==expected[g][j],"element oracle");hash=(hash^out[j])*1099511628211ULL;}
            digests[g]=hash;++commits;return event;
        }
        if(s.kind==StepKind::transfer)claim({s.version,s.to});
        else if(s.kind==StepKind::compute)for(auto access:a)if(access.write)claim({access.data,s.device==1?1:2});
        if(s.device==1){
            need(s.kind==StepKind::compute&&s.implementation==1,"CPU route");
            return cpu->submit({1,op,a,std::as_bytes(std::span(&s.task,1))});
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
            if(fault&&kind=='G')throw std::runtime_error("injected after actual CUDA launch");
        },[this,l,kind]{
            need(!poisoned,"terminal device");int rc=api->query(l->end);if(rc==600)return false;check(rc,"query");
            float begin=0,end=0;check(api->elapsed(&begin,origin,l->begin),"begin timing");check(api->elapsed(&end,origin,l->end),"end timing");
            need(begin>=0&&end>=begin,"event interval");
            intervals.push_back({kind,double(begin)*1e6,double(end)*1e6});l->busy=false;return true;
        },[this]{poisoned=true;return !ctx||api->ctx_sync()==0;});
    }
    void retire(ReplicaKey k)override{auto& b=buffer(k);b.owner.reset();buffers.at(k).retired=true;++retired;}
    bool stop_cuda()noexcept{
        if(stopped)return safe;
        stopped=true;
        if(!ctx){safe=true;return true;}
        bool ok=api->ctx_sync()==0;
        if(ok){
            auto record=[&](int rc){ok=ok&&rc==0;};
            for(auto* v:{&compute,&dma})for(auto& l:*v){if(l.begin)record(api->event_destroy(l.begin));if(l.end)record(api->event_destroy(l.end));if(l.stream)record(api->stream_destroy(l.stream));}
            if(origin)record(api->event_destroy(origin));
            for(auto& b:pool){if(b.device)record(api->free(b.device));if(b.pinned)record(api->unpin(b.pinned));}
            if(mod)record(api->unload(mod));
        }
        auto rc=api->ctx_destroy(ctx);ctx=nullptr;safe=ok&&rc==0;destroyed=safe;return safe;
    }
    bool abort()noexcept override{cpu.reset();return stop_cuda();}
    void finish()override{
        need(retired==buffers.size()&&std::all_of(buffers.begin(),buffers.end(),[](auto& e){return e.second.retired;}),"live replicas");
        cpu.reset();need(stop_cuda(),"teardown");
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
int main(int argc,char** argv){try{
    using namespace hetero;
    need(argc>=3&&argc<=6,"usage: device_plan_real cpu|serial|mixed|fault 1|2 [full|epoch] [scan|queues]");
    std::string mode=argv[1];need(mode=="cpu"||mode=="serial"||mode=="mixed"||mode=="fault","mode");
    auto lanes=std::stoul(argv[2]);need(lanes==1||lanes==2,"lanes");
    bool gpu=mode!="cpu";
    std::string layout=argc>=4?argv[3]:"epoch",policy=argc>=5?argv[4]:"queues";
    need((layout=="full"||layout=="epoch")&&(policy=="scan"||policy=="queues"),"layout/policy");
    auto dispatch=policy=="scan"?DeviceDispatch::scan:DeviceDispatch::queues;
    std::string ordering=argc>=6?argv[5]:"barrier";need(ordering=="barrier"||ordering=="rolling","execution mode");
    auto execution=ordering=="rolling"?DeviceExecution::rolling:DeviceExecution::epoch_barrier;
    auto before=discover_host(1);HostPolicy h{};h.reserve_bytes=256*1024*1024;h.ceilings[Resource::cpu_lanes]=1;
    h.ceilings[Resource::host_bytes]=host_limit;h.ceilings[Resource::task_slots]=8;h.ceilings[Resource::event_slots]=8;
    auto profile=admit_host(before,h);need(profile.cpu_ids.size()==1&&profile.admitted[Resource::host_bytes]>=control_bytes+48*1024*1024,"host capacity");
    profile.gpu_admitted=gpu;
    profile.admitted[Resource::device_bytes]=gpu?32*1024*1024:0;
    profile.admitted[Resource::pinned_bytes]=gpu?48*1024*1024:0;
    profile.admitted[Resource::task_slots]=profile.admitted[Resource::event_slots]=1+2*lanes;
    std::array<PlanStorage,2> storage{{{1,gpu?Location::pinned:Location::host,48*1024*1024},{2,Location::device,32*1024*1024}}};
    std::array<PlanDevice,3> dev{{{1,DeviceKind::cpu,1,1},{2,DeviceKind::cuda,2,uint32_t(lanes)},{3,DeviceKind::dma,1,uint32_t(lanes)}}};
    std::array<PlanLink,2> links{{{1,2,3,8000,10000,CostKind::conservative},{2,1,3,8000,10000,CostKind::conservative}}};
    std::array<Id,1> loc{1};
    std::vector<PlanData> data;std::vector<PlanTask> tasks;
    std::array<std::array<DataAccess,2>,groups*stages> access{};
    Credits c{};c[Resource::cpu_lanes]=c[Resource::task_slots]=c[Resource::event_slots]=1;
    Credits d{};d[Resource::task_slots]=d[Resource::event_slots]=1;
    std::array<Variant,2> v{{{{1,1,1,1,DeviceKind::cpu,1,n,false,false,false,c},{5000000,CostKind::conservative}},
                             {{1,2,1,2,DeviceKind::cuda,1,n,false,false,false,d},{100000,CostKind::conservative}}}};
    for(size_t g=0;g<groups;g++){
        data.push_back({{1,g+1,1},bytes,loc,true});
        for(size_t stage=0;stage<stages;stage++){
            size_t i=g*stages+stage;DataVersion in{1,g+1,stage+1},out{1,g+1,stage+2};
            data.push_back({out,bytes,{},true});access[i]={DataAccess{in,0,bytes,false},DataAccess{out,0,bytes,true}};
            auto variants=std::span(v).first(gpu&&stage>0&&stage<3?2:1);
            bool commit=stage==stages-1;
            tasks.push_back({{i+1,1,commit?Id(g+1):0,commit?1U:0U,{},access[i],n},1,variants,commit?Cost{100000,CostKind::conservative}:Cost{}});
        }
    }
    PlanRequest req{profile,1,std::span(dev).first(gpu?3:1),std::span(storage).first(gpu?2:1),data,gpu?std::span<const PlanLink>(links):std::span<const PlanLink>{},tasks,{}};
    if(layout=="epoch"){
        req.limits.epoch_tasks=8;
        storage[0].bytes=gpu?10*1024*1024:12*1024*1024;
        storage[1].bytes=4*1024*1024;
    }
    Backend backend(gpu,mode=="fault");
    if(mode=="fault"){
        bool failed=false;try{execute_device_plan(req,control_bytes,backend,false,dispatch,false,execution);}catch(const std::logic_error&){failed=true;}
        need(failed&&backend.gpu_ops&&backend.destroyed&&!backend.commits,"actual launch fault quiescence");
        need(rss()<=profile.admitted[Resource::host_bytes],"process RSS over admitted envelope");
        std::cout<<"{\"mode\":\"fault\",\"actual_gpu_launch\":true,\"dependent_commit_denied\":true,\"context_destroyed\":true,\"peak_rss_bytes\":"<<rss()<<",\"host_limit_bytes\":"<<profile.admitted[Resource::host_bytes]<<"}\n";
        return 0;
    }
    auto s=execute_device_plan(req,control_bytes,backend,mode=="serial",dispatch,false,execution);
    need(s.computes==groups*stages&&s.commits==groups&&s.proofs==s.computes+s.commits+s.transfers&&s.terminal==Credits{}&&backend.retired==s.retired,"graph counts");
    need(backend.commits==groups,"commits");
    need(s.epochs==(layout=="epoch"?6:1)&&((layout=="epoch"&&backend.reused>0)||(layout=="full"&&!backend.reused)),"physical reuse");
    need(backend.reused+backend.pool.size()==s.retired,"all actual slot generations");
    if(layout=="epoch"){
        auto denied=req;denied.limits.epoch_tasks=0;
        auto reduced=denied;reduced.profile.admitted[Resource::host_bytes]-=control_bytes;
        need(generate_plan(reduced).status==PlanStatus::no_legal_plan,"full frontier denied");
    }
    for(size_t g=0;g<groups;g++){uint64_t want=1469598103934665603ULL;for(size_t j=0;j<n;j++)want=(want^oracle(input(g,j)))*1099511628211ULL;need(backend.digests[g]==want,"independent oracle");}
    need(s.h2d==backend.h2d&&s.d2h==backend.d2h&&swap_quiet(before,discover_host(2)),"actual DMA counts");
    if(gpu)need(backend.gpu_ops==2*groups&&backend.gpu_stage_resident_reads==groups&&s.transfers==2*groups&&s.h2d==groups*bytes&&s.d2h==groups*bytes&&backend.destroyed,"resident chain route");
    need(rss()<=profile.admitted[Resource::host_bytes],"process RSS over admitted envelope");
    std::cout<<"{\"mode\":\""<<mode<<"\",\"lanes\":"<<lanes<<",\"groups\":"<<groups<<",\"compute\":"<<s.computes<<",\"gpu_compute\":"<<backend.gpu_ops
        <<",\"transfers\":"<<s.transfers<<",\"commits\":"<<s.commits<<",\"proofs\":"<<s.proofs<<",\"retired\":"<<s.retired
        <<",\"reader_releases\":"<<s.reader_releases<<",\"resident_gpu_reads\":"<<backend.gpu_stage_resident_reads<<",\"h2d\":"<<s.h2d<<",\"d2h\":"<<s.d2h
        <<",\"host_resident\":"<<s.resident[Resource::host_bytes]<<",\"pinned_resident\":"<<s.resident[Resource::pinned_bytes]<<",\"device_resident\":"<<s.resident[Resource::device_bytes]
        <<",\"peak_rss_bytes\":"<<rss()<<",\"host_limit_bytes\":"<<profile.admitted[Resource::host_bytes]<<",\"control_reservation_bytes\":"<<control_bytes
        <<",\"layout\":\""<<layout<<"\",\"dispatch\":\""<<policy<<"\",\"epochs\":"<<s.epochs<<",\"reused\":"<<backend.reused
        <<",\"host_slots\":"<<backend.host_slots<<",\"device_slots\":"<<backend.device_slots
        <<",\"ready_probes\":"<<s.ready_probes<<",\"event_polls\":"<<s.event_polls<<",\"cpu_waits\":"<<s.cpu_waits
        <<",\"ordering\":\""<<ordering<<"\",\"dependency_edges\":"<<s.dependency_edges<<",\"alias_edges\":"<<s.alias_edges<<",\"physical_slots\":"<<s.physical_slots<<",\"cross_epoch_launches\":"<<s.cross_epoch_launches
        <<",\"peak_active\":"<<s.peak_active<<",\"denials\":"<<s.denials<<",\"planning_ns\":"<<s.planning_ns<<",\"setup_ns\":"<<s.setup_ns<<",\"dispatch_ns\":"<<s.dispatch_ns<<",\"wait_ns\":"<<s.wait_ns<<",\"wall_ns\":"<<s.wall_ns
        <<",\"anchor_bracket_ns\":"<<backend.origin_uncertainty_ns<<",\"estimated_cpu_gpu_overlap_ns\":"<<backend.overlap('G')<<",\"estimated_cpu_dma_overlap_ns\":"<<backend.overlap('T')
        <<",\"exact\":true,\"terminal_credits_zero\":true,\"swap_quiet\":true,\"context_destroyed\":"<<(backend.destroyed?"true":"false")<<"}\n";
    return 0;
}catch(const std::exception& e){std::cerr<<e.what()<<"\n";return 1;}}
