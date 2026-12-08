#include "resident_provider.hpp"
#include "gav1/cpu_score_adapter.hpp"
#include "hetero/mixed_frontier.hpp"
#include "hetero/feedback.hpp"
#include "hetero/host_profile.hpp"
#include <sys/resource.h>
#include <algorithm>
#include <fstream>
#include <iostream>
#include <iterator>
#include <stdexcept>
#include <array>
#include <cstring>
#include <chrono>
#include <sched.h>
#include <thread>
#include <map>
#include <exception>
using namespace gav1;
using Bytes=std::vector<uint8_t>;
void need(bool v,const char* s){if(!v)throw std::runtime_error(s);}
Bytes read(const char* f){std::ifstream s(f,std::ios::binary);need(bool(s),"input file");return {std::istreambuf_iterator<char>(s),{}};}
bool equal(const gav1_score_result& a,const gav1_score_result& b){return a.error==b.error&&a.pixels==b.pixels&&a.sse==b.sse&&!std::memcmp(a.recon,b.recon,a.pixels);}
struct Group {Bytes src,pred;gav1_score_group g{};};
using Clock=std::chrono::steady_clock;
uint64_t elapsed(Clock::time_point t){return uint64_t(std::chrono::duration_cast<std::chrono::nanoseconds>(Clock::now()-t).count());}
// Owner-scoped worker/algorithm/scratch lifetime. Epoch handlers borrow only
// live frame data, and are rebound after all prior completion proofs.
struct CpuSession {
    hetero::ResourceProfile authority;
    std::string library;
    std::vector<CpuScoreWork> work;
    std::map<int,size_t> lanes;
    CpuScoreAdapter adapter;
    hetero::CpuImplementation score_impl;
    hetero::CpuHandler handler;
    std::unique_ptr<hetero::CpuProvider> cpu;
    explicit CpuSession(const hetero::ResourceProfile& p,const char* path,unsigned workers):
        authority(p),library(path),work(workers),adapter(path,work),score_impl(adapter.implementation(1)){
        for(size_t i=0;i<p.cpu_ids.size();++i)need(lanes.emplace(p.cpu_ids[i],i).second,"CPU slot identity");
        cpu=std::make_unique<hetero::CpuProvider>(p,hetero::CpuLimits{workers,sizeof(size_t),1},
             std::vector<hetero::CpuImplementation>{{1,[this](int lane,std::span<const hetero::DataAccess> a,std::span<const std::byte> b){
                 need(bool(handler),"CPU epoch not bound");handler(lane,a,b);
             }}});
    }
    void admit(const hetero::ResourceProfile& p,const char* path,unsigned workers)const{
        need(cpu&&library==path&&work.size()==workers&&authority.cpu_ids==p.cpu_ids&&p.snapshot&&p.admitted.valid(),"CPU session authority drift");
        for(auto k:{hetero::Resource::cpu_lanes,hetero::Resource::task_slots,hetero::Resource::event_slots,hetero::Resource::host_bytes})
            need(p.admitted[k]>=authority.admitted[k],"CPU session resource reduction");
        need(!handler,"CPU epoch already bound");
        auto st=cpu->stats();need(st.submitted==st.completed+st.failed&&!st.failed,"CPU session not drained");
    }
    struct Binding {
        CpuSession& session;hetero::CpuStats before;bool done{};
        Binding(CpuSession& s,hetero::CpuHandler h):session(s),before(s.cpu->stats()){
            need(!s.handler&&before.submitted==before.completed+before.failed&&!before.failed,"CPU epoch bind");
            s.handler=std::move(h);
        }
        Binding(const Binding&)=delete;Binding& operator=(const Binding&)=delete;
        // On exceptional exit, join workers while captured frame storage
        // is still alive. Never reuse an uncertain session.
        ~Binding(){if(!done){session.cpu.reset();session.handler={};}}
        void finish(uint64_t n){
            auto st=session.cpu->stats();
            need(st.submitted-before.submitted==n&&st.completed-before.completed==n&&st.failed==before.failed,"CPU epoch proof accounting");
            session.handler={};done=true;
        }
    };
};
int run_pair(int argc,char** argv,std::unique_ptr<ResidentProvider>* shared=nullptr,size_t epoch=0,bool last=true,std::string prefetch="none",std::unique_ptr<CpuSession>* cpu_shared=nullptr){
    try{
        need(argc>=8&&argc<=15,"usage: mixed_score cubin native.so source4.yuv ref.yuv selected.bin cpu|serial|mixed|adaptive slots [none|retained-fault|finalize-fault] [cpu-workers=1..8] [physical|smt] [mixed-shape|typed] [width height] [cost-file]");
        std::string layout=argc>=12?argv[11]:"mixed-shape";
        need(layout=="mixed-shape"||layout=="typed","batch layout");
        need(argc!=13,"width and height required");
        unsigned width=argc>=14?std::stoul(argv[12]):1920,height=argc>=14?std::stoul(argv[13]):1080;
        need(width>=128&&width<=1920&&height>=128&&height<=1080&&width%2==0&&height%2==0,"frame geometry");
        auto pair_start=Clock::now();auto raw=read(argv[3]),ref=read(argv[4]);const size_t luma=size_t(width)*height,frame=luma*3/2;
        need(raw.size()==4*frame&&ref.size()==frame,"fixture shape");
        auto source=std::span(raw).subspan(frame,frame);
        std::array<Group,64> groups;std::array<gav1_score_group,64> desc;std::array<ResidentGroup,64> rd;
        for(unsigned i=0;i<groups.size();i++){
            auto& x=groups[i];auto& d=rd[i];unsigned p=i%3,n=i%4==0?16:i%4==1?64:32;
            unsigned pw=p?width/2:width,ph=p?height/2:height;
            unsigned bx=(i*3)%(pw/n),by=(i*5)%(ph/n),rx=(bx+1)%(pw/n),ry=(by+2)%(ph/n);
            d.plane=p;d.src_x=bx*n;d.src_y=by*n;d.ref_x=rx*n;d.ref_y=ry*n;d.count=2;d.qindex=208;
            size_t off=p==0?0:p==1?luma:luma+luma/4;
            for(unsigned row=0;row<n;row++){
                size_t k=off+(by*n+row)*pw+bx*n,j=off+(ry*n+row)*pw+rx*n;
                x.src.insert(x.src.end(),source.begin()+k,source.begin()+k+n);
                x.pred.insert(x.pred.end(),ref.begin()+j,ref.begin()+j+n);
            }
            x.g.count=2;x.g.qindex=208;x.g.source=x.src.data();x.g.prediction=x.pred.data();x.g.pixels=n*n;
            for(unsigned j=0;j<2;j++){auto& c=x.g.coeff[j];c.tx_size=n;c.eob=4;c.scan[0]=int(i%5)-2;c.scan[1]=j?2:-1;c.scan[3]=p+1;d.coeff[j]=c;}
            desc[i]=x.g;
        }
        auto prepare_ns=elapsed(pair_start);auto oracle_start=Clock::now();
        std::vector<gav1_score_result> oracle;std::array<uint32_t,64> choice{};
        {
            cpu_set_t mask;CPU_ZERO(&mask);need(sched_getaffinity(0,sizeof mask,&mask)==0,"affinity");int cpu=-1;
            for(int i=0;i<CPU_SETSIZE;i++)if(CPU_ISSET(i,&mask)){cpu=i;break;}
            gav1_score_pool* pool=nullptr;need(cpu>=0&&gav1_score_create(argv[2],&cpu,1,&pool)==GAV1_OK,"CPU oracle");
            std::unique_ptr<gav1_score_pool,decltype(&gav1_score_destroy)> owner(pool,gav1_score_destroy);
            for(size_t i=0;i<desc.size();i++){
                uint64_t t=0;std::array<gav1_score_result,2> r{};
                need(gav1_score_submit(pool,&desc[i],1,&t)==GAV1_OK&&gav1_score_consume(pool,t,0,r.data(),2)==GAV1_OK,"CPU score");
                need(!r[0].error&&!r[1].error,"CPU arithmetic");choice[i]=r[1].sse<r[0].sse?1:0;
                oracle.insert(oracle.end(),r.begin(),r.end());
            }
        }



        auto oracle_ns=elapsed(oracle_start);auto profile_start=Clock::now();
        using namespace hetero;
        std::string mode=argv[6];unsigned slots=std::stoul(argv[7]);
        need((mode=="cpu"||mode=="serial"||mode=="mixed"||mode=="adaptive"||mode=="gpu-only")&&(slots==1||slots==2),"mode/slots");
        bool gpu=mode!="cpu";
        std::string fault=argc>=9?argv[8]:"none";
        unsigned workers=argc>=10?std::stoul(argv[9]):1;
        std::string topology=argc>=11?argv[10]:"physical";
        need(workers>=1&&workers<=8&&(topology=="physical"||topology=="smt"),"CPU worker configuration");
        need(fault=="none"||(mode=="mixed"&&(fault=="retained-fault"||fault=="finalize-fault")),"fault mode");
        auto before=discover_host(1);HostPolicy hp{};
        hp.reserve_bytes=256*1024*1024;
        hp.ceilings[Resource::host_bytes]=256*1024*1024;
        hp.allow_smt=topology=="smt";hp.ceilings[Resource::cpu_lanes]=workers;
        hp.ceilings[Resource::task_slots]=2*slots+workers;hp.ceilings[Resource::event_slots]=slots+workers;
        auto p=admit_host(before,hp);
        if(p.cpu_ids.size()!=workers){std::cerr<<"NOT_RUN requested CPU workers not admitted\n";return 77;}
        need(p.admitted[Resource::host_bytes]==256*1024*1024,"host authority");
        constexpr uint64_t control=192*1024*1024;
        auto caps=p.admitted;caps[Resource::host_bytes]-=control;
        ResourceProfile physical=p;physical.gpu_admitted=gpu;
        physical.admitted[Resource::host_bytes]=4*1024*1024+(prefetch=="none"?0:frame);
        physical.admitted[Resource::pinned_bytes]=512*1024+(prefetch=="none"?0:frame);
        physical.admitted[Resource::device_bytes]=12*1024*1024;
        physical.admitted[Resource::scratch_bytes]=4*1024*1024;
        physical.admitted[Resource::task_slots]=2*slots;physical.admitted[Resource::event_slots]=slots;
        auto profile_ns=elapsed(profile_start);auto gpu_setup_start=Clock::now();
        std::unique_ptr<ResidentProvider> local;auto& provider=shared?*shared:local;
        DataVersion source_id{1,epoch+2,1},ref_id{1,epoch+1,1};
        CudaFrontierStats previous{};
        CudaFrontierStats initial{};
        if(gpu){
            if(provider){
                previous=provider->stats();
                bool rejected=false;
                try{provider->advance_pair(source_id,source_id,source);}catch(const std::logic_error&){rejected=true;}
                need(rejected,"wrong reference must be rejected");
                rejected=false;
                try{provider->advance_pair(ref_id,ref_id,source);}catch(const std::logic_error&){rejected=true;}
                need(rejected,"nonmonotonic source must be rejected");
                if(prefetch!="none"){
                    auto incorrect=Bytes(source.begin(),source.end());incorrect[0]^=1;
                    rejected=false;
                    try{provider->advance_pair(source_id,ref_id,incorrect);}catch(const std::runtime_error&){rejected=true;}
                    need(rejected,"prefetched content mismatch must reject");
                }
                provider->advance_pair(source_id,ref_id,source);
            }
            else provider=std::make_unique<ResidentProvider>(argv[1],physical,source_id,ref_id,width,height,source,ref,slots,8,prefetch!="none");
            initial=provider->stats();
            need(initial.admitted_slots==slots&&initial.admitted_groups==8,"physical layout");
            need(initial.device_bytes+initial.scratch_bound<=physical.admitted[Resource::device_bytes]&&initial.pinned_bytes<=physical.admitted[Resource::pinned_bytes],"pool authority");
            // Fixed frame pair remains resident; slot resources charged
            // through the single owner ledger, not a second GPU ledger.
            caps[Resource::device_bytes]=initial.device_bytes-initial.frame_storage_bytes+initial.scratch_bound;
            caps[Resource::scratch_bytes]=initial.scratch_bound;
            caps[Resource::pinned_bytes]=initial.pinned_bytes-initial.frame_pinned_bytes;
            need(caps.valid(),"global caps");
        }
        auto gpu_setup_ns=elapsed(gpu_setup_start);
        constexpr size_t rounds=8,batch=8,total=rounds*64/batch;
        std::array<size_t,64> order{};
        for(size_t i=0;i<64;++i)order[i]=i;
        if(layout=="typed"){
            std::array<std::vector<size_t>,3> bins;
            for(size_t i=0;i<64;++i){auto n=rd[i].coeff[0].tx_size;bins[n==16?0:n==32?1:2].push_back(i);}
            std::array<size_t,3> pos{};size_t out=0;
            for(unsigned cls:{0u,1u,2u,1u,0u,1u,2u,1u})
                for(unsigned k=0;k<batch;++k)order[out++]=bins[cls].at(pos[cls]++);
            need(out==64,"typed batch coverage");
        }
        std::array<ResidentGroup,64> ordered_rd{};
        for(size_t k=0;k<64;++k)ordered_rd[k]=rd[order[k]];
        std::array<bool,total> launched{};
        std::optional<size_t> faulted;
        unsigned abort_calls=0;
        auto cpu_setup_start=Clock::now();
        std::unique_ptr<CpuSession> cpu_local;
        auto& cpu_session=cpu_shared?*cpu_shared:cpu_local;
        bool cpu_created=!cpu_session;
        if(cpu_created)cpu_session=std::make_unique<CpuSession>(p,argv[2],workers);
        cpu_session->admit(p,argv[2],workers);
        auto& cpu_work=cpu_session->work;auto& cpu_slots=cpu_session->lanes;
        auto& score_impl=cpu_session->score_impl;auto& cpu=*cpu_session->cpu;
        std::vector<uint64_t> worker_batches(workers);
        auto cpu_setup_ns=elapsed(cpu_setup_start);
        std::vector<Bytes> outputs(total);
        struct Batch {
            std::shared_ptr<const ResidentProvider::Score> score;
            std::shared_ptr<const ResidentProvider::Gather> gather;
        };
        std::vector<Batch> state(total);
        std::vector<std::pair<uint64_t,uint64_t>> cpu_intervals(total);
        auto origin=std::chrono::steady_clock::now();
        auto stamp=[&]{return uint64_t(std::chrono::duration_cast<std::chrono::nanoseconds>(std::chrono::steady_clock::now()-origin).count());};
        CpuSession::Binding binding(*cpu_session,[&](int lane,std::span<const DataAccess>,std::span<const std::byte> payload){
            size_t i;std::memcpy(&i,payload.data(),sizeof i);need(i<total,"batch identity");
            auto begin=stamp();auto start=(i*batch)%64;
            auto index=cpu_slots.at(lane);auto& out=outputs[i];auto& w=cpu_work[index];++worker_batches[index];
            for(size_t index_in_batch=start;index_in_batch<start+batch;++index_in_batch){
                auto k=order[index_in_batch];
                w={};w.identity={3,k+1,epoch*total+i+1};w.count=2;w.qindex=208;w.pixels=desc[k].pixels;
                std::copy(groups[k].src.begin(),groups[k].src.end(),w.source.begin());
                std::copy(groups[k].pred.begin(),groups[k].pred.end(),w.prediction.begin());
                for(unsigned j=0;j<2;j++)w.coeff[j]=desc[k].coeff[j];
                DataAccess a{w.identity,0,sizeof(w),true};
                score_impl.execute(lane,std::span(&a,1),std::as_bytes(std::span(&index,1)));
                for(unsigned j=0;j<2;j++)need(equal(w.result[j],oracle[k*2+j]),"CPU candidate oracle");
                auto chosen=w.result[1].sse<w.result[0].sse?1:0;
                auto& r=w.result[chosen];out.insert(out.end(),r.recon,r.recon+r.pixels);
            }
            cpu_intervals[i]={begin,stamp()};
        });
        Credits c{},work{},kept{},release{};
        c[Resource::cpu_lanes]=c[Resource::task_slots]=c[Resource::event_slots]=1;
        c[Resource::host_bytes]=256*1024;
        if(gpu){
            work[Resource::host_bytes]=2*1024*1024;
            work[Resource::pinned_bytes]=(initial.pinned_bytes-initial.frame_pinned_bytes)/slots;
            work[Resource::device_bytes]=(initial.device_bytes-initial.frame_storage_bytes+initial.scratch_bound)/slots;
            work[Resource::scratch_bytes]=initial.scratch_bound/slots;
            work[Resource::task_slots]=2;work[Resource::event_slots]=1;
            kept=work;kept[Resource::task_slots]=1;kept[Resource::event_slots]=0;
            release[Resource::task_slots]=release[Resource::event_slots]=1;
        }
        // Planner sees immutable pre-resident source/ref replicas;
        // each whole batch capability includes its internal gather
        // and host result consumption. Costs are conservative seeds
        // from slice04, not a new calibrated performance model.
        auto plan_profile=p;plan_profile.gpu_admitted=gpu;plan_profile.admitted=caps;
        plan_profile.admitted[Resource::host_bytes]+=2*frame;
        if(gpu)plan_profile.admitted[Resource::device_bytes]+=2*frame;
        std::array<Id,2> locations{1,2};
        auto initial_locations=std::span(locations).first(gpu?2:1);
        std::array<PlanData,2> data{{{source_id,frame,initial_locations,true},{ref_id,frame,initial_locations,true}}};
        std::array<PlanStorage,2> storage{{{1,Location::host,2*frame},{2,Location::device,2*frame}}};
        std::array<PlanDevice,2> devices{{{1,DeviceKind::cpu,1,workers},{2,DeviceKind::cuda,2,slots}}};
        std::array<DataAccess,2> inputs{{{source_id,0,frame,false},{ref_id,0,frame,false}}};
        std::array<Variant,2> variants{{{{1,1,1,1,DeviceKind::cpu,8,8,false,false,false,c},{680000,CostKind::conservative}},
                                        {{1,2,1,2,DeviceKind::cuda,8,8,false,false,false,work},{300000,CostKind::conservative}}}};
        std::map<std::pair<unsigned,Id>,uint64_t> calibrated;
        if(argc==15){
            need(layout=="typed"&&gpu&&mode!="gpu-only","calibrated typed route scope");
            std::ifstream f(argv[14]);need(bool(f),"cost file");
            unsigned n;Id device;uint64_t ns;
            while(f>>n>>device>>ns){
                need((n==16||n==32||n==64)&&(device==1||device==2)&&ns>=1000&&ns<=1000000000&&calibrated.emplace(std::make_pair(n,device),ns).second,"cost row");
            }
            need(f.eof()&&calibrated.size()==6,"complete typed costs");
        }
        std::array<std::array<Variant,2>,total> task_variants{};
        std::vector<PlanTask> tasks;
        std::array<Dependency,total> deps{};
        for(size_t i=0;i<total;i++){
            std::span<const Dependency> pred;
            if(i>=8){deps[i]={i+1-8,DependencyKind::computed};pred=std::span(&deps[i],1);}
            task_variants[i]=variants;
            if(!calibrated.empty()){
                unsigned n=ordered_rd[(i*batch)%64].coeff[0].tx_size;
                for(auto& v:task_variants[i])v.cost={calibrated.at({n,v.capability.device}),CostKind::conservative};
            }
            auto vs=std::span(task_variants[i]).first(gpu?2:1);
            if(mode=="gpu-only")vs=vs.subspan(1);
            tasks.push_back({{i+1,1,0,0,pred,inputs,batch},1,vs,{}});
        }
        PlanRequest request{plan_profile,1,std::span(devices).first(gpu?2:1),std::span(storage).first(gpu?2:1),data,{},tasks,{}};
        using Shape=std::array<unsigned,9>;
        std::array<Id,total> classes{};
        std::map<Shape,Id> shapes;
        for(size_t i=0;i<total;++i){
            Shape shape{};
            for(size_t k=(i*batch)%64;k<(i*batch)%64+batch;++k){
                auto n=ordered_rd[k].coeff[0].tx_size;
                auto size=n==16?0u:n==32?1u:2u;
                need(ordered_rd[k].plane<3&&ordered_rd[k].count==2,"score shape");
                ++shape[ordered_rd[k].plane*3+size];
            }
            auto [at,inserted]=shapes.try_emplace(shape,shapes.size()+1);
            (void)inserted;classes[i]=at->second;
        }
        size_t gpu_batches=0,cpu_batches=0;
        bool prefetched=false;
        auto prefetch_next=[&]{
            auto next=std::span(raw).subspan(2*frame,frame);
            DataVersion v{1,epoch+3,1};
            bool rejected=false;
            try{provider->prefetch_pair(v,ref_id,next);}catch(const std::logic_error&){rejected=true;}
            need(rejected,"wrong prefetch reference");
            provider->prefetch_pair(v,source_id,next);prefetched=true;
            rejected=false;
            try{provider->prefetch_pair(v,source_id,next);}catch(const std::logic_error&){rejected=true;}
            need(rejected,"duplicate prefetch");
        };
        auto resolve=[&](const PlanStep& step)->MixedWork{
            size_t i=step.task-1;need(i<total,"planned batch identity");
            if(step.device==2&&step.implementation==2&&gpu){
                DataVersion v{2,i+1,epoch+1};
                return {i+1,work,kept,release,v,[]{return true;},
                    [&,i,v](const Operation& op){
                        ++gpu_batches;if(prefetch=="early"&&!last&&gpu_batches==2)prefetch_next();launched[i]=true;state[i].score=provider->stage_score(op,v,std::span(ordered_rd).subspan((i*batch)%64,batch));
                        if(shared&&gpu_batches==1){
                            bool rejected=false;
                            try{provider->advance_pair({1,epoch+3,1},source_id,source);}catch(const std::logic_error&){rejected=true;}
                            need(rejected,"staged score blocks advance");
                        }
                        auto event=provider->submit({ResidentProvider::score_id,op,provider->staged_accesses(),{}});
                        return event;
                    },
                    [&,i,v](const Operation& op){
                        auto s=state[i].score->summaries();need(s.size()==2*batch,"summary size");
                        if(shared){
                            bool rejected=false;
                            try{provider->advance_pair({1,epoch+3,1},source_id,source);}catch(const std::logic_error&){rejected=true;}
                            need(rejected,"retained result blocks advance");
                        }
                        auto start=(i*batch)%64;std::array<uint32_t,batch> choices{};
                        for(size_t k=0;k<batch;k++){
                            for(unsigned j=0;j<2;j++){
                                auto& x=s[2*k+j];auto& y=oracle[2*order[start+k]+j];
                                need(x.error==y.error&&x.pixels==y.pixels&&x.sse==y.sse,"GPU score oracle");
                            }
                            choices[k]=s[2*k+1].sse<s[2*k].sse?1:0;
                        }
                        if(fault=="retained-fault"){
                            faulted=i;throw std::logic_error("injected after actual score proof");
                        }
                        state[i].gather=provider->stage_gather(op,v,{4,i+1,epoch+1},choices);
                        return provider->submit({ResidentProvider::gather_id,op,provider->staged_accesses(),{}});
                    },[&,i]{
                        auto res=state[i].gather->results();need(res.size()==batch,"gather size");
                        for(size_t k=0;k<batch;k++){
                            size_t at=order[(i*batch)%64+k];auto& r=res[k];
                            need(equal(r,oracle[2*at+choice[at]]),"GPU gather oracle");
                            outputs[i].insert(outputs[i].end(),r.recon,r.recon+r.pixels);
                        }
                        if(fault=="finalize-fault"){
                            faulted=i;throw std::logic_error("injected after actual gather proof");
                        }
                        state[i].gather.reset();state[i].score.reset();
                    }};
            }
            need(step.device==1&&step.implementation==1,"CPU planned route");
            return {i+1,c,{},{},{},[&]{return cpu.available();},
                    [&,i](const Operation& op){++cpu_batches;launched[i]=true;return cpu.submit({1,op,{},std::as_bytes(std::span(&i,1))});},{}};
        };
        PlannedFrontierOptions options;
        options.trace=true;options.cpu_epoch=[&]{return cpu.completion_epoch();};options.wait_cpu=[&](uint64_t e){cpu.wait_completion(e);};
        if(provider)options.abort_provider=[&]{++abort_calls;return provider->abort();};
        // Diagnostic live feedback; same exact frame pair and batch shape.
        // Costs include the entire score/gather interval, not kernel time.
        FeedbackBook live_costs;
        auto cost_key=[&](Id task,Id implementation,Id device){
            need(task&&task<=total,"cost task identity");
            return FeedbackKey{1,implementation,device,classes[task-1],device==1?workers:slots};
        };
        for(auto& t:tasks)for(auto v:t.variants)live_costs.seed(cost_key(t.semantic.task,v.capability.implementation,v.capability.device),v.cost);
        std::vector<DeviceObservation> observations;observations.reserve(total);
        options.observe=[&](const DeviceObservation& o){
            observations.push_back(o);live_costs.observe(cost_key(o.task,o.implementation,o.device),o.elapsed_ns);
        };
        if(mode=="adaptive"){
            options.prepared_alternatives=true;
            options.select=[&](const PlanStep& step,std::span<const Variant> vs)->std::optional<DeviceRouteChoice>{
                auto cost=[&](const Variant& v){return live_costs.estimate(cost_key(step.task,v.capability.implementation,v.capability.device),v.cost).ns;};
                const Variant* current=nullptr;const Variant* best=nullptr;
                for(auto& v:vs){if(v.capability.device==step.device&&v.capability.implementation==step.implementation)current=&v;if(!best||cost(v)<cost(*best))best=&v;}
                if(current&&best&&cost(*best)*100<cost(*current)*85)return DeviceRouteChoice{best->capability.device,best->capability.implementation,live_costs.version()};
                return {};
            };
        }
        PlannedFrontierStats planned;
        try{planned=execute_planned_frontier(request,resolve,mode=="serial",std::move(options));}
        catch(const std::logic_error& e){
            if(fault=="none")throw;
            need(faulted&&abort_calls==1,"expected actual retained failure");
            need(std::string(e.what())==(fault=="retained-fault"?"injected after actual score proof":"injected after actual gather proof"),"fault identity");
            auto i=*faulted;need(launched[i],"actual producer launched");
            for(auto j=i+8;j<total;j+=8)need(!launched[j],"failed predecessor cannot launch descendants");
            auto stopped=provider->stats();
            need(stopped.context_destroyed&&!stopped.cleanup_errors&&!stopped.quarantined&&stopped.poisoned,"actual native teardown");
            need(stopped.batches&&stopped.summary_d2h,"actual score data movement");
            if(fault=="finalize-fault")need(stopped.selected_d2h&&!outputs[i].empty(),"actual gathered result");
            need(swap_quiet(before,discover_host(2)),"swap quiet");
            std::cout<<"{\"fault\":\""<<fault<<"\",\"actual_score_proof\":true,\"actual_gather_proof\":"<<(fault=="finalize-fault"?"true":"false")
                     <<",\"dependent_launch_denied\":true,\"provider_abort_calls\":"<<abort_calls<<",\"context_destroyed\":true,\"cleanup_errors\":0}\n";
            return 0;
        }
        need(fault=="none"&&!abort_calls,"unexpected successful fault run");
        if(prefetch!="none"&&!last){
            if(prefetch=="late")prefetch_next();
            need(prefetched,"missing prefetch launch");
            provider->finish_prefetch();
        }
        auto s=planned.execution;
        need(planned.dependency_edges==56&&planned.trace.size()==total,"dependency trace");
        std::map<Id,CompositeTrace> by_task;
        for(auto t:planned.trace){
            need(t.ready_ns&&t.ready_ns<=t.admit_ns&&t.admit_ns<=t.producer_proof_ns&&t.producer_proof_ns<=t.final_proof_ns&&t.final_proof_ns<=t.done_ns,"proof trace order");
            by_task.emplace(t.task,t);
        }
        for(size_t i=9;i<=total;++i)need(by_task.at(i-8).done_ns<=by_task.at(i).ready_ns,"dependent ready proof");
        std::ofstream trace(std::string(argv[5])+".trace.csv");
        trace<<"task,device,implementation,ready_ns,admit_ns,producer_proof_ns,release_submit_ns,final_proof_ns,done_ns\n";
        for(auto t:planned.trace)trace<<t.task<<','<<t.device<<','<<t.implementation<<','<<t.ready_ns<<','<<t.admit_ns<<','<<t.producer_proof_ns<<','<<t.release_submit_ns<<','<<t.final_proof_ns<<','<<t.done_ns<<'\n';
        trace.close();need(bool(trace),"trace output");
        need(planned.cpu_tasks==cpu_batches&&planned.cuda_tasks==gpu_batches&&(!gpu||mode=="adaptive"||mode=="gpu-only"||(cpu_batches&&gpu_batches)),"actual planned placement");
        uint64_t route_hash=1469598103934665603ULL;
        for(auto id:planned.route)route_hash=(route_hash^id)*1099511628211ULL;
        need(s.completed==total&&s.retired==gpu_batches&&s.proofs==total+gpu_batches&&s.terminal==Credits{},"terminal proof counts");
        Bytes canonical,got,want;
        for(size_t k=0;k<64;k++){auto& r=oracle[2*k+choice[k]];canonical.insert(canonical.end(),r.recon,r.recon+r.pixels);}
        for(size_t r=0;r<rounds;++r){
            std::array<Bytes,64> restored;
            for(size_t b=0;b<8;++b){
                auto& bytes=outputs[r*8+b];size_t off=0;
                for(size_t k=0;k<batch;++k){
                    auto at=order[b*batch+k];auto n=desc[at].pixels;
                    need(off+n<=bytes.size(),"batch output bounds");
                    restored[at].assign(bytes.begin()+off,bytes.begin()+off+n);off+=n;
                }
                need(off==bytes.size(),"batch output exact extent");
            }
            for(auto& bytes:restored)got.insert(got.end(),bytes.begin(),bytes.end());
        }
        for(size_t i=0;i<rounds;i++)want.insert(want.end(),canonical.begin(),canonical.end());
        need(got==want,"ordered exact output");
        binding.finish(cpu_batches);
        auto cpu_peak=cpu.stats().peak_active;
        uint64_t worker_total=0;for(auto n:worker_batches)worker_total+=n;
        need(worker_total==cpu_batches&&observations.size()==total,"worker and observation accounting");
        std::ofstream costs(std::string(argv[5])+".costs.csv");
        costs<<"task,shape,device,implementation,lanes,elapsed_ns,worker_ns,retained,route_cost_version\n";
        for(auto o:observations){
            auto i=o.task-1;auto [begin,end]=cpu_intervals[i];
            need(o.lanes==(o.device==1?workers:slots)&&end>=begin,"actual cost identity");
            costs<<o.task<<','<<classes[i]<<','<<o.device<<','<<o.implementation<<','<<o.lanes<<','<<o.elapsed_ns<<','<<end-begin<<','<<o.retained<<','<<o.route_cost_version<<'\n';
        }
        costs.close();need(bool(costs),"cost observations");
        std::ofstream shape_file(std::string(argv[5])+".shapes.csv");
        shape_file<<"shape,y16,y32,y64,u16,u32,u64,v16,v32,v64,candidates_per_group\n";
        for(auto [shape,id]:shapes){shape_file<<id;for(auto n:shape)shape_file<<','<<n;shape_file<<",2\n";}
        shape_file.close();need(bool(shape_file),"shape catalog");
        std::ofstream catalog(std::string(argv[5])+".catalog.csv");
        catalog<<"shape,device,implementation,lanes,kind,ns,samples,p50_ns,p90_ns,version\n";
        for(auto [k,e]:live_costs.snapshot())catalog<<k.items<<','<<k.device<<','<<k.implementation<<','<<k.lanes<<','<<unsigned(e.cost.kind)<<','<<e.cost.ns<<','<<e.samples<<','<<e.p50_ns<<','<<e.p90_ns<<','<<e.version<<'\n';
        catalog.close();need(bool(catalog),"cost catalog");
        CudaFrontierStats final{};
        if(gpu){
            final=provider->stats();
            need(final.batches-previous.batches==gpu_batches&&!final.cleanup_errors&&!final.poisoned,"physical epoch accounting");
            if(last||!shared){provider->close();final=provider->stats();need(final.context_destroyed&&!final.cleanup_errors,"physical teardown");}
            final.h2d-=previous.h2d;final.d2h-=previous.d2h;final.frame_h2d-=previous.frame_h2d;final.prefetches-=previous.prefetches;final.prefetch_ns-=previous.prefetch_ns;final.prefetch_score_overlap_ns-=previous.prefetch_score_overlap_ns;
        }
        rusage u{};need(!getrusage(RUSAGE_SELF,&u)&&uint64_t(u.ru_maxrss)*1024<=p.admitted[Resource::host_bytes],"RSS envelope");
        need(swap_quiet(before,discover_host(2)),"swap quiet");
        std::ofstream f(argv[5],std::ios::binary);f.write(reinterpret_cast<const char*>(got.data()),got.size());need(bool(f),"output");
        auto cpu_teardown_start=Clock::now();if(!cpu_shared||last)cpu_session.reset();auto cpu_teardown_ns=elapsed(cpu_teardown_start);
        auto pair_ns=elapsed(pair_start);
        std::cout<<"{\"mode\":\""<<mode<<"\",\"slots\":"<<slots<<",\"candidates\":"<<rounds*128<<",\"selected\":"<<rounds*64
            <<",\"width\":"<<width<<",\"height\":"<<height<<",\"layout\":\""<<layout<<"\",\"calibrated\":"<<(!calibrated.empty()?"true":"false")<<",\"cpu_workers\":"<<workers<<",\"cpu_physical_cores\":"<<p.physical_cores<<",\"cpu_peak_active\":"<<cpu_peak<<",\"shape_classes\":"<<shapes.size()<<",\"prepared_alternatives\":"<<planned.prepared_alternatives<<",\"route_changes\":"<<planned.route_changes<<",\"cross_storage_changes\":"<<planned.cross_storage_changes<<",\"cost_version\":"<<live_costs.version()<<",\"cpu_batches\":"<<cpu_batches<<",\"gpu_batches\":"<<gpu_batches<<",\"proofs\":"<<s.proofs<<",\"retired\":"<<s.retired
            <<",\"planning_ns\":"<<planned.planning_ns<<",\"estimated_ns\":"<<planned.estimated_ns<<",\"route_hash\":"<<route_hash<<",\"peak_active\":"<<s.peak_active<<",\"denials\":"<<s.denials<<",\"polls\":"<<s.polls<<",\"wall_ns\":"<<s.wall_ns<<",\"wait_ns\":"<<s.wait_ns
            <<",\"cpu_created\":"<<(cpu_created?"true":"false")<<",\"cpu_setup_ns\":"<<cpu_setup_ns<<",\"cpu_teardown_ns\":"<<cpu_teardown_ns<<",\"prepare_ns\":"<<prepare_ns<<",\"oracle_ns\":"<<oracle_ns<<",\"profile_ns\":"<<profile_ns<<",\"gpu_setup_ns\":"<<gpu_setup_ns<<",\"pair_ns\":"<<pair_ns<<",\"prefetches\":"<<final.prefetches<<",\"prefetch_ns\":"<<final.prefetch_ns<<",\"prefetch_score_overlap_ns\":"<<final.prefetch_score_overlap_ns<<",\"frame_storage_bytes\":"<<final.frame_storage_bytes<<",\"frame_pinned_bytes\":"<<final.frame_pinned_bytes<<",\"epoch\":"<<epoch<<",\"frame_h2d\":"<<final.frame_h2d<<",\"h2d\":"<<final.h2d<<",\"d2h\":"<<final.d2h<<",\"peak_reserved\":"<<final.peak_reserved<<",\"device_bytes\":"<<final.device_bytes
            <<",\"pinned_bytes\":"<<final.pinned_bytes<<",\"scratch_bound\":"<<final.scratch_bound<<",\"rss_bytes\":"<<uint64_t(u.ru_maxrss)*1024
            <<",\"worker_batches\":[";for(size_t i=0;i<workers;++i){if(i)std::cout<<',';std::cout<<worker_batches[i];}
        std::cout<<"],\"cpu_ids\":[";
        for(size_t i=0;i<p.cpu_ids.size();++i){if(i)std::cout<<',';std::cout<<p.cpu_ids[i];}
        std::cout<<"],\"exact\":true,\"terminal_credits_zero\":true,\"swap_quiet\":true,\"context_destroyed\":"<<(final.context_destroyed?"true":"false")<<"}\n";
        return 0;
    }catch(const std::exception& e){std::cerr<<e.what()<<"\n";return 1;}
}

int main(int argc,char**argv){
    if(argc<2||std::string(argv[1])!="--sequence")return run_pair(argc,argv);
    try{
        need(argc==9,"sequence: --sequence manifest cubin native.so prefix reload|rolling mode costs");
        std::string arm=argv[6],mode=argv[7];need(arm=="rolling"||arm=="reload"||arm=="early"||arm=="late"||arm=="cpu-recreate"||arm=="cpu-reuse","sequence arm");
        need(mode=="mixed"||mode=="serial"||mode=="cpu","sequence mode");
        std::ifstream manifest(argv[2]);need(bool(manifest),"manifest");
        std::vector<std::pair<std::string,std::string>> pairs;std::string a,b;
        while(manifest>>a>>b)pairs.emplace_back(a,b);
        need(manifest.eof()&&!pairs.empty()&&pairs.size()<=32,"sequence bound");
        constexpr size_t frame=608*1080*3/2;
        Bytes previous_source,previous_next;
        for(auto& pair:pairs){
            auto raw=read(pair.first.c_str()),ref=read(pair.second.c_str());
            need(raw.size()==4*frame&&ref.size()==frame&&std::equal(ref.begin(),ref.end(),raw.begin()),"manifest reference mismatch");
            need(previous_source.empty()||previous_source==ref,"manifest not adjacent");
            need(previous_next.empty()||std::equal(previous_next.begin(),previous_next.end(),raw.begin()+frame),"manifest prefetch mismatch");
            previous_source.assign(raw.begin()+frame,raw.begin()+2*frame);previous_next.assign(raw.begin()+2*frame,raw.begin()+3*frame);
        }
        std::unique_ptr<ResidentProvider> shared;std::unique_ptr<CpuSession> cpu_shared;
        auto begin=std::chrono::steady_clock::now();
        for(size_t i=0;i<pairs.size();i++){
            std::vector<std::string> v{argv[0],argv[3],argv[4],pairs[i].first,pairs[i].second,
                std::string(argv[5])+"-"+std::to_string(i)+".bin",mode,"2","none","4","physical","typed","608","1080",argv[8]};
            if(mode=="cpu")v.pop_back();
            std::vector<char*> args;for(auto& x:v)args.push_back(x.data());
            if(run_pair(int(args.size()),args.data(),arm!="reload"?&shared:nullptr,i,i+1==pairs.size(),(arm=="early"||arm=="late")?arm:"none",arm=="cpu-reuse"?&cpu_shared:nullptr))return 1;
        }
        std::cerr<<"sequence_wall_ns="<<std::chrono::duration_cast<std::chrono::nanoseconds>(std::chrono::steady_clock::now()-begin).count()<<"\n";
        return 0;
    }catch(const std::exception& e){std::cerr<<e.what()<<"\n";return 1;}
}
