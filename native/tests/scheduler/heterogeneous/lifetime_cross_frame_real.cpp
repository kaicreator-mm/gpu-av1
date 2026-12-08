#include "resident_provider.hpp"
#include "gav1/cpu_score_adapter.hpp"
#include "hetero/mixed_frontier.hpp"
#include "hetero/rolling_lifetime.hpp"
#include "hetero/prepared_binding.hpp"
#include "hetero/batch_partition.hpp"
#include "hetero/calibrated_layout.hpp"
#include "hetero/host_profile.hpp"
#include <algorithm>
#include <array>
#include <chrono>
#include <cstring>
#include <cstdlib>
#include <fstream>
#include <iostream>
#include <map>
#include <set>
#include <stdexcept>
#include <sys/resource.h>
using namespace gav1;
using namespace hetero;
using Bytes=std::vector<uint8_t>;
using Clock=std::chrono::steady_clock;
uint64_t ns(Clock::time_point t){return std::chrono::duration_cast<std::chrono::nanoseconds>(Clock::now()-t).count();}
void need(bool v,const char* m){if(!v)throw std::logic_error(m);}
constexpr unsigned W=608,H=1080,F=W*H*3/2,B=8,N=64;
constexpr size_t T=64;
struct Group{Bytes src,ref;ResidentGroup rd{};};
struct Pair{
    size_t epoch{};
    std::array<Group,N> groups;
    std::array<ResidentGroup,N> ordered{};
    std::array<unsigned,N> order{};
    std::array<Bytes,T> output;
    std::array<std::shared_ptr<const ResidentProvider::Score>,T> scores;
    std::array<std::shared_ptr<const ResidentProvider::Gather>,T> gathers;
    std::array<bool,T> launched{},finished{};
    std::array<unsigned,T> route{};
};
int main(int argc,char**argv){try{
    need(argc==10,"usage cubin native.so consecutive.yuv oracle-prefix pair-count barrier|continuous|queue|wake|hybrid|notify|notify-hybrid output-prefix");
    const bool monitoring=std::getenv("HPM_TRACE")!=nullptr;
    const char* worker_env=std::getenv("HPM_WORKERS");
    unsigned workers=worker_env?unsigned(std::stoul(worker_env)):4;
    need(workers==4||workers==6,"M68b worker range");
    const bool engine_trace=std::getenv("HPM_ENGINE")!=nullptr;
    need(!engine_trace||monitoring,"engine trace requires HPM");
    const bool fixed=std::getenv("HPM_FIXED")!=nullptr;
    bool chain=std::getenv("HPM_DEVICE_CHAIN")!=nullptr;
    bool fixed_primary=chain||std::getenv("HPM_FIXED_PRIMARY")!=nullptr;
    need(!fixed_primary||fixed,"fixed primary admission");
    need(!chain||(fixed&&!monitoring),"device chain fixed unmonitored route");
    const char* schedule_env=std::getenv("HPM_SCHEDULE");
    std::string schedule=schedule_env?schedule_env:"baseline";
    need(schedule=="baseline"||schedule=="independent"||schedule=="coalesce","schedule policy");
    bool independent=schedule!="baseline",coalesce=schedule=="coalesce";
    // This witness repeats identical immutable frame reads, with distinct
    // result locations for each round. No round consumes another round's
    // output. This caller certificate is NOT valid for arbitrary AV1 DAGs.
    need(!independent||fixed,"independent rounds require fixed route");
    need(workers==4||(fixed&&!monitoring),"six-worker experimental fixed unmonitored route");
    const bool serial_monitor=std::getenv("HPM_SERIAL")!=nullptr;
    need(!serial_monitor||fixed,"HPM serial requires fixed route");
    std::unique_ptr<PerformanceMonitor> monitor;
    if(monitoring)monitor=std::make_unique<PerformanceMonitor>(131072,workers,8192);
    auto policy_start=Clock::now();std::string mode=argv[6],pressure=argv[8];need(pressure=="tight"||pressure=="roomy","pressure");
    std::vector<std::pair<unsigned,unsigned>> admitted{{1,24},{2,16}};
    if(pressure=="roomy")admitted.push_back({2,24});
    bool serial=serial_monitor||mode=="serial"||mode=="stream-serial";bool streaming=true;need(mode=="compiled"||mode=="bound"||mode=="cost","M65 mode");bool compiled=true;bool bound=mode!="compiled";unsigned slots=0;size_t batch_limit=0;
    if(mode=="auto"||serial||streaming){
        std::ifstream f(argv[9]);need(bool(f),"calibration file");
        std::string profile;LayoutChoice x{};std::vector<LayoutChoice> measured;
        while(f>>profile>>x.slots>>x.groups>>x.cost_ns)if(profile==pressure)measured.push_back(x);
        need(f.eof(),"calibration format");
        auto selected=choose_calibrated_layout(measured,admitted);
        slots=selected.slots;batch_limit=selected.groups;
    }else{
        for(auto [a,b]:admitted)if(mode==std::to_string(a)+"x"+std::to_string(b)){slots=a;batch_limit=b;}
        need(slots&&batch_limit,"forced layout outside admission");
    }
    auto flexible=[](size_t i){return i%8==1;};
    auto is_gpu=[](size_t i){unsigned cls=std::array<unsigned,8>{0,1,2,1,0,1,2,1}[i%8];return !(cls==0||(cls==1&&i%8==1));};
    std::vector<BatchAtom> atoms;
    for(size_t i=0;i<T;i++)atoms.push_back({coalesce?0:i/8,is_gpu(i)?2u:1u,std::array<unsigned,8>{16,32,64,32,16,32,64,32}[i%8],1,B,is_gpu(i)});
    auto partition=partition_batches(atoms,batch_limit);
    std::array<std::vector<size_t>,T> members;
    std::array<size_t,T> leader{};
    size_t gpu_tasks=0,cpu_tasks=0;
    for(auto& part:partition){
        auto i=part.front();members[i]=part;for(auto j:part)leader[j]=i;
        if(is_gpu(i))++gpu_tasks;else ++cpu_tasks;
        need(independent||i<8||leader[i-8]==i-8,"prior round leader");
    }
    need(cpu_tasks==24&&gpu_tasks==(batch_limit==8?40:batch_limit==16?(coalesce?20:24):(coalesce?14:16)),"partition shape");
    auto policy_ns=ns(policy_start);
    auto read=[](const char* path){std::ifstream f(path,std::ios::binary|std::ios::ate);need(bool(f),"file");auto n=f.tellg();need(n>0,"size");Bytes b(static_cast<size_t>(n));f.seekg(0);f.read(reinterpret_cast<char*>(b.data()),n);need(bool(f),"read");return b;};
    size_t pairs=std::stoul(argv[5]);need(pairs>=2&&pairs<=(streaming?512:32)&&pairs%2==0,"even bounded pair count");
    std::ifstream input(argv[3],std::ios::binary);need(bool(input),"stream input");
    std::array<Bytes,3> frames;for(auto& f:frames)f.resize(F);
    auto next_frame=[&](Bytes& f){input.read(reinterpret_cast<char*>(f.data()),F);need(input.gcount()==F,"truncated frame");};
    next_frame(frames[0]);next_frame(frames[1]);
    std::array<Pair,3> pair;
    auto prepare=[&](size_t e){
        auto& p=pair[e%3];p=Pair{};p.epoch=e;auto src=std::span(frames[(e+1)%3]),ref=std::span(frames[e%3]);
        std::array<std::vector<unsigned>,3> bins;
        for(unsigned i=0;i<N;i++){
            auto& g=p.groups[i];auto& d=g.rd;unsigned pl=i%3,n=i%4==0?16:i%4==1?64:32;
            unsigned pw=pl?W/2:W,ph=pl?H/2:H;
            unsigned bx=(i*3)%(pw/n),by=(i*5)%(ph/n),rx=(bx+1)%(pw/n),ry=(by+2)%(ph/n);
            d.plane=pl;d.src_x=bx*n;d.src_y=by*n;d.ref_x=rx*n;d.ref_y=ry*n;d.count=2;d.qindex=208;
            size_t off=pl==0?0:pl==1?W*H:W*H+W*H/4;
            for(unsigned row=0;row<n;row++){size_t k=off+(by*n+row)*pw+bx*n,j=off+(ry*n+row)*pw+rx*n;g.src.insert(g.src.end(),src.begin()+k,src.begin()+k+n);g.ref.insert(g.ref.end(),ref.begin()+j,ref.begin()+j+n);}
            for(unsigned j=0;j<2;j++){auto& c=d.coeff[j];c.tx_size=n;c.eob=4;c.scan[0]=int(i%5)-2;c.scan[1]=j?2:-1;c.scan[3]=pl+1;}
            bins[n==16?0:n==32?1:2].push_back(i);
        }
        std::array<size_t,3> pos{};size_t out=0;
        for(unsigned cls:{0u,1u,2u,1u,0u,1u,2u,1u})for(unsigned k=0;k<B;k++){auto i=bins[cls].at(pos[cls]++);p.order[out]=i;p.ordered[out++]=p.groups[i].rd;}
        need(out==N,"coverage");
        // Frozen deterministic shape route: all 16 CPU, all 64 GPU, split 32.
        for(size_t i=0;i<T;i++){auto n=p.ordered[(i*B)%N].coeff[0].tx_size;p.route[i]=(n==16||(n==32&&i%8==1))?1:2;}
    };
    prepare(0);
    auto before=discover_host(1);HostPolicy hp{};hp.reserve_bytes=256*1024*1024;hp.ceilings[Resource::host_bytes]=256*1024*1024;hp.ceilings[Resource::cpu_lanes]=workers;hp.ceilings[Resource::task_slots]=workers+5;hp.ceilings[Resource::event_slots]=workers+3;auto profile=admit_host(before,hp);need(profile.cpu_ids.size()==workers,"physical workers");
    auto physical=profile;physical.gpu_admitted=true;physical.admitted[Resource::host_bytes]=5*1024*1024;physical.admitted[Resource::pinned_bytes]=(pressure=="tight"?560:1024)*1024+F;physical.admitted[Resource::device_bytes]=12*1024*1024;physical.admitted[Resource::scratch_bytes]=4*1024*1024;
    physical.admitted[Resource::task_slots]=2*slots;physical.admitted[Resource::event_slots]=slots;
    DataVersion f0{1,1,1},f1{1,2,1};
    ResidentProvider gpu(argv[1],physical,f1,f0,W,H,frames[1],frames[0],slots,batch_limit,true);
    if(engine_trace)gpu.enable_timeline(65536);
    bool device_notifying=mode=="notify"||mode=="notify-hybrid";
    bool cpu_only=true;
    bool notifying=device_notifying||cpu_only;
    auto signal=notifying?std::make_shared<CompletionSignal>():nullptr;
    if(device_notifying)gpu.enable_completion_signal(signal);
    auto initial=gpu.stats();need(initial.admitted_slots==slots&&initial.admitted_groups==batch_limit,"GPU layout");
    std::vector<CpuScoreWork> work(workers);CpuScoreAdapter adapter(argv[2],work);auto impl=adapter.implementation(1);
    std::map<int,size_t> lane;for(size_t i=0;i<workers;i++)lane.emplace(profile.cpu_ids[i],i);
    CpuProvider cpu(profile,{workers,sizeof(size_t),1},{{1,[&](int id,std::span<const DataAccess>,std::span<const std::byte> payload){
        size_t x;std::memcpy(&x,payload.data(),sizeof x);auto e=x/T,i=x%T;auto& p=pair.at(e%3);need(p.epoch==e,"worker epoch");auto index=lane.at(id);auto& w=work[index];auto& out=p.output[i];
        auto logical=Id(e*(T+1)+i+2);
        uint64_t cpu_begin=0;if(monitor){monitor->record(index+1,logical,HpmKind::worker_begin,id);cpu_begin=hpm_clock(CLOCK_THREAD_CPUTIME_ID);}
        for(size_t k=(i*B)%N;k<(i*B)%N+B;k++){auto& g=p.groups[p.order[k]];w={};w.identity={3,x+1,p.epoch*64+k+1};w.count=2;w.qindex=208;w.pixels=g.src.size();std::copy(g.src.begin(),g.src.end(),w.source.begin());std::copy(g.ref.begin(),g.ref.end(),w.prediction.begin());for(unsigned j=0;j<2;j++)w.coeff[j]=g.rd.coeff[j];DataAccess a{w.identity,0,sizeof(w),true};impl.execute(id,std::span(&a,1),std::as_bytes(std::span(&index,1)));need(!w.result[0].error&&!w.result[1].error,"CPU arithmetic");auto& r=w.result[w.result[1].sse<w.result[0].sse?1:0];out.insert(out.end(),r.recon,r.recon+r.pixels);}
        if(monitor){auto end=hpm_clock(CLOCK_THREAD_CPUTIME_ID);monitor->record(index+1,logical,HpmKind::worker_end,end>=cpu_begin&&cpu_begin?end-cpu_begin:0);}
    }}},signal);
    Credits caps=profile.admitted;caps[Resource::host_bytes]-=192*1024*1024;caps[Resource::device_bytes]=initial.device_bytes-initial.frame_storage_bytes+initial.scratch_bound;caps[Resource::pinned_bytes]=initial.pinned_bytes-initial.frame_pinned_bytes;caps[Resource::scratch_bytes]=initial.scratch_bound;
    Credits c{},g{},kept{},release{};c[Resource::cpu_lanes]=c[Resource::task_slots]=c[Resource::event_slots]=1;c[Resource::host_bytes]=256*1024;g[Resource::host_bytes]=2*1024*1024;g[Resource::device_bytes]=caps[Resource::device_bytes]/slots;g[Resource::pinned_bytes]=caps[Resource::pinned_bytes]/slots;g[Resource::scratch_bytes]=caps[Resource::scratch_bytes]/slots;g[Resource::task_slots]=2;g[Resource::event_slots]=1;kept=g;kept[Resource::task_slots]=1;kept[Resource::event_slots]=0;release[Resource::task_slots]=release[Resource::event_slots]=1;
    struct Epoch{std::array<bool,T> done{};size_t finished{},scores{};bool prepared{},dma_ready{};};
    std::vector<Epoch> epochs(streaming?8:pairs);auto epoch=[&](size_t e)->Epoch&{return epochs.at(e%epochs.size());};epoch(0).prepared=epoch(0).dma_ready=true;
    size_t switched=0;size_t current=0,uploaded=0,cpu_count=0,gpu_count=0,gpu_groups=0,dma_count=0,early_rotations=0,early_window_dma=0,early_window_compute=0,stale_denials=0,reader_denials=0;
    uint64_t validation_ns=0,prepare_ns=0,validated=0,validation_cpu_ns=0,prepare_cpu_ns=0;
    auto version=[](size_t frame){return DataVersion{1,frame+1,1};};
    auto validate=[&](size_t e){
        auto t=Clock::now();auto tick=monitor?hpm_clock(CLOCK_THREAD_CPUTIME_ID):0;auto& p=pair[e%3];need(p.epoch==e,"result epoch");Bytes result;
        for(size_t round=0;round<8;round++){
            std::array<Bytes,N> restored;
            for(size_t b=0;b<8;b++){auto& bytes=p.output[round*8+b];size_t off=0;
                for(size_t k=0;k<B;k++){auto at=p.order[b*B+k];auto n=p.groups[at].src.size();need(off+n<=bytes.size(),"extent");restored[at].assign(bytes.begin()+off,bytes.begin()+off+n);off+=n;}
                need(off==bytes.size(),"batch extent");
            }
            for(auto& b:restored)result.insert(result.end(),b.begin(),b.end());
        }
        auto oracle=read((std::string(argv[4])+std::to_string(e)+".bin").c_str());need(result==oracle,"frozen oracle mismatch");
        std::ofstream o(std::string(argv[7])+"-"+std::to_string(e)+".bin",std::ios::binary);o.write(reinterpret_cast<const char*>(result.data()),result.size());need(bool(o),"output");
        validation_ns+=ns(t);if(monitor)validation_cpu_ns+=hpm_clock(CLOCK_THREAD_CPUTIME_ID)-tick;
    };
    auto finish=[&](size_t e,size_t i){
        auto& q=epoch(e);need(!q.done[i],"duplicate completion");q.done[i]=true;
        if(++q.finished==T){need(q.scores==48,"epoch score coverage");validate(e);++validated;}
    };
    auto rotate=[&](size_t e,const Operation* probe){
        need(e==current+1&&epoch(e).dma_ready&&epoch(current).scores==48,"sealed old-pair GPU readers");
        if(epoch(current).finished<T)++early_rotations;
        gpu.rotate_after_readers(version(e+1),version(e),frames[(e+1)%3]);++current;
        if(probe){
            bool denied=false;
            try{gpu.stage_score_pair(*probe,{9,e+1,1},version(e),version(e-1),std::span(pair[e%3].ordered).first(B));}
            catch(const std::logic_error&){denied=true;}
            need(denied,"stale pair accepted after rotation");++stale_denials;
        }
    };
    Credits dma{};dma[Resource::task_slots]=dma[Resource::event_slots]=1;
    auto task_id=[](size_t e,size_t i){return Id(e*(T+1)+i+2);};
    auto dma_id=[](size_t e){return Id(e*(T+1)+1);};
    // Distinct storage domains: host pair-context lifetime, actual device
    // frame slot lifetime. Host extent is a conservative logical pair
    // context reservation, not a claim of a single contiguous allocation.
    RollingLifetimeCompiler lifetime(6,128);
    auto host_key=[](size_t e){return ReplicaKey{{10,e+1,1},1};};
    auto device_key=[&](size_t f){return ReplicaKey{version(f),2};};
    auto host_binding=[&](size_t e){return ReplicaSlot{host_key(e),1+e%3,64*1024*1024};};
    auto device_binding=[&](size_t f){return ReplicaSlot{device_key(f),4+f%3,F};};
    if(compiled){lifetime.initial(host_binding(0));lifetime.initial(device_binding(0));lifetime.initial(device_binding(1));}
    PreparedCostBook cost_book;size_t bound_tasks=0,bound_alternatives=0;
    auto observe=[&](MixedWork& w,bool device){
        auto started=std::make_shared<Clock::time_point>();
        auto launch=std::move(w.launch);auto finalize=std::move(w.finalize);
        w.launch=[started,launch=std::move(launch)](const Operation& op){*started=Clock::now();return launch(op);};
        w.finalize=[&,started,device,finalize=std::move(finalize)]{auto elapsed=ns(*started);if(finalize)finalize();cost_book.observe(device,elapsed);};
    };
    auto make_generation=[&](size_t first,size_t last){
    MixedGeneration fragment;auto& tasks=fragment.work;auto& edges=fragment.edges;
    tasks.reserve((last-first)*(T+1));
    if(streaming)for(size_t e=first;e<last;e++)if(e)epoch(e)=Epoch{};
    for(size_t e=std::max<size_t>(1,first);e<last;e++){
        tasks.push_back({dma_id(e),dma,{},{},{},[&,e]{
            if(uploaded+1!=e||!epoch(e-1).dma_ready)return false;
            if(e>=3&&epoch(e-3).finished!=T)return false;
            if(e>=2&&(current!=e-2||epoch(e-2).scores!=48))return false;
            if(mode=="barrier"&&e%2==0&&(epoch(e-2).finished!=T||epoch(e-1).finished!=T))return false;
            return true;
        },[&,e](const Operation& op){
            if(e>=2)rotate(e-1,&op);
            if(e%2==0&&epoch(e-1).finished<T)++early_window_dma;
            auto t=Clock::now();auto tick=monitor?hpm_clock(CLOCK_THREAD_CPUTIME_ID):0;next_frame(frames[(e+1)%3]);prepare(e);prepare_ns+=ns(t);if(monitor)prepare_cpu_ns+=hpm_clock(CLOCK_THREAD_CPUTIME_ID)-tick;
            epoch(e).prepared=true;uploaded=e;++dma_count;
            return gpu.submit_prefetch(op,version(e+1),version(e),frames[(e+1)%3]);
        },{},[&,e]{need(!epoch(e).dma_ready,"duplicate DMA proof");epoch(e).dma_ready=true;}});
    }
    for(size_t window=first/2;window<last/2;window++)for(size_t i=0;i<T;i++)for(size_t side=0;side<2;side++){
        if(members[i].empty())continue;
        size_t e=2*window+side,x=e*T+i;
        bool isgpu=is_gpu(i);
        auto available=[&,e,i,isgpu]{
            auto& q=epoch(e);if(!q.prepared)return false;
            if(!independent)for(auto j:members[i])if(j>=8&&!q.done[j-8])return false;
            if(!isgpu)return cpu.available();
            return q.dma_ready&&e>=current&&e<=current+1;
        };
        auto launch_count=[&,e]{
            if(e>=2&&e%2==0&&epoch(e-1).finished<T)++early_window_compute;
        };
        if(!isgpu){
            tasks.push_back({task_id(e,i),c,{},{},{},available,[&,x,launch_count](const Operation& op){launch_count();++cpu_count;return cpu.submit({1,op,{},std::as_bytes(std::span(&x,1))});},{},[&,e,i]{if(flexible(i))++epoch(e).scores;finish(e,i);}});
        }
        if(isgpu||flexible(i)){
            DataVersion v{2,task_id(e,i),1};
            auto gpu_available=[&,e,i]{
                auto& q=epoch(e);if(!q.prepared||!q.dma_ready||e<current||e>current+1)return false;
                if(!independent)for(auto j:members[i])if(j>=8&&!q.done[j-8])return false;
                return true;
            };
            auto& target=isgpu?tasks:fragment.alternatives;
            if(!isgpu&&(fixed_primary||(mode!="reroute"&&!compiled)))continue;
            // A device chain is one ordinary operation, not a synthetic
            // producer proof. Keep the same slot envelope and conservative
            // frame lifetime until the real terminal completion.
            target.push_back({task_id(e,i),g,kept,release,v,gpu_available,[&,e,i,v,launch_count,isgpu](const Operation& op){
                launch_count();++gpu_count;auto& p=pair[e%3];need(p.epoch==e,"GPU epoch route");if(!isgpu){need(flexible(i)&&p.route[i]==1,"alternative route identity");p.route[i]=2;++switched;}
                std::vector<ResidentGroup> packed;
                for(auto j:members[i]){
                    need(p.route[j]==2,"merged route");
                    auto part=std::span(p.ordered).subspan((j*B)%N,B);
                    packed.insert(packed.end(),part.begin(),part.end());
                }
                need(packed.size()<=batch_limit,"batch capacity");gpu_groups+=packed.size();
                if(chain)p.gathers[i]=gpu.stage_best_pair(op,v,version(e+1),version(e),packed);
                else p.scores[i]=gpu.stage_score_pair(op,v,version(e+1),version(e),packed);
                auto event=gpu.submit({chain?ResidentProvider::best_id:ResidentProvider::score_id,op,gpu.staged_accesses(),{}});
                if(!reader_denials&&e==current&&e+1<pairs&&epoch(e+1).dma_ready){
                    bool denied=false;try{gpu.rotate_after_readers(version(e+2),version(e+1),frames[(e+2)%3]);}catch(const std::logic_error&){denied=true;}
                    need(denied,"live reader rotation accepted");++reader_denials;
                }
                return event;
            },[&,e,i,v,x](const Operation& op){
                auto& p=pair[e%3];auto a=p.scores[i]->summaries();size_t n=members[i].size()*B;need(a.size()==2*n,"summary");
                epoch(e).scores+=members[i].size();std::vector<uint32_t> choices(n);
                for(size_t k=0;k<n;k++){need(!a[2*k].error&&!a[2*k+1].error,"GPU arithmetic");choices[k]=a[2*k+1].sse<a[2*k].sse?1:0;}
                p.gathers[i]=gpu.stage_gather(op,v,{4,x+1,1},choices);return gpu.submit({ResidentProvider::gather_id,op,gpu.staged_accesses(),{}});
            },[&,e,i]{
                auto& p=pair[e%3];auto a=p.gathers[i]->results();need(a.size()==members[i].size()*B,"gather");
                size_t offset=0;
                for(auto j:members[i])for(size_t k=0;k<B;k++){
                    auto& r=a[offset++];p.output[j].insert(p.output[j].end(),r.recon,r.recon+r.pixels);
                }
                if(chain)epoch(e).scores+=members[i].size();
                p.gathers[i].reset();p.scores[i].reset();for(auto j:members[i])finish(e,j);
            }});
            if(chain){
                auto& w=target.back();w.retained.reset();w.kept={};w.release={};w.consume={};
            }
        }
    }
        // All compute routes use the common semantic capability contract.
        // DMA remains an explicit provider-bound task. The route union
        // remains the lifetime compiler's responsibility.
        for(auto& w:tasks){
            auto e=(w.id-1)/(T+1),i=(w.id-1)%(T+1);
            if(!i)continue;
            --i;
            auto alt=std::find_if(fragment.alternatives.begin(),fragment.alternatives.end(),[&](const MixedWork& x){return x.id==w.id;});
            if(flexible(i)){observe(w,false);if(alt!=fragment.alternatives.end())observe(*alt,true);}
            if(!bound)continue;
            bool device=is_gpu(i);
            std::array<DataAccess,2> inputs{{{version(e),0,F,false},{version(e+1),0,F,false}}};
            auto count=members[i].size()*B;
            Id op=100+std::array<unsigned,8>{16,32,64,32,16,32,64,32}[i%8];
            SemanticTask semantic{w.id,op,0,0,{},inputs,count};
            std::vector<Variant> variants{{{op,device?2u:1u,op,device?2u:1u,device?DeviceKind::cuda:DeviceKind::cpu,count,count,false,true,false,prepared_charge(w)}, {}}};
            if(alt!=fragment.alternatives.end())variants.push_back({{op,2,op,2,DeviceKind::cuda,count,count,false,true,false,prepared_charge(*alt)}, {}});
            PlanTask task{semantic,op,variants,{}};
            auto binding=bind_prepared_compute(task,device?2:1,caps,[&](const PlanStep& step){
                if(step.device==(device?2u:1u))return std::move(w);
                need(alt!=fragment.alternatives.end()&&step.device==2,"prepared alternative resolver");return std::move(*alt);
            },[&](const PlanStep& step,const SemanticTask& sem){
                // Prepared allocation and provider support certificate;
                // actual frame readiness is checked at physical admission.
                return sem.accesses.size()==2&&sem.accesses[0].data==version(e)&&sem.accesses[1].data==version(e+1)&&
                    (step.device==1?count==B:count<=initial.admitted_groups)&&
                    step.implementation==step.device&&initial.admitted_slots==slots;
            },chain);
            w=std::move(binding.primary);++bound_tasks;
            if(binding.alternative){need(alt!=fragment.alternatives.end(),"missing alternative");*alt=std::move(*binding.alternative);++bound_alternatives;}
        }
        if(compiled){
            // Enumerate potential readers in semantic order, not dispatch
            // order. Both CPU and GPU variants share the conservative union.
            for(size_t e=first;e<last;e++){
                if(e){
                    if(e>=2)lifetime.dependency(dma_id(e-1),dma_id(e),MixedPhase::finished);
                    lifetime.publish(host_binding(e),dma_id(e),MixedPhase::submitted);
                    lifetime.publish(device_binding(e+1),dma_id(e),MixedPhase::finished);
                }
                for(size_t i=0;i<T;i++)if(!members[i].empty()){
                    Id id=task_id(e,i);
                    lifetime.read(host_key(e),id,MixedPhase::finished);
                    if(is_gpu(i)||flexible(i)){
                        lifetime.read(device_key(e),id,MixedPhase::produced);
                        lifetime.read(device_key(e+1),id,MixedPhase::produced);
                    }
                    if(!independent&&i>=8){
                        std::set<size_t> prior;for(auto j:members[i])prior.insert(leader[j-8]);
                        for(auto j:prior)lifetime.dependency(task_id(e,j),id,MixedPhase::finished);
                    }
                }
            }
            edges=lifetime.take_edges();
        }else{
        for(size_t e=std::max<size_t>(1,first);e<last;e++){
            if(e>=2)edges.push_back({dma_id(e-1),dma_id(e),MixedPhase::finished});
            if(e>=2)for(size_t i=0;i<T;i++)if((is_gpu(i)||flexible(i))&&!members[i].empty())
                edges.push_back({task_id(e-2,i),dma_id(e),MixedPhase::produced});
            if(e>=3)for(size_t i=0;i<T;i++)if(!members[i].empty())edges.push_back({task_id(e-3,i),dma_id(e),MixedPhase::finished});
        }
        for(size_t e=first;e<last;e++)for(size_t i=0;i<T;i++){
            if(members[i].empty())continue;
            if(e)edges.push_back({dma_id(e),task_id(e,i),(is_gpu(i)||flexible(i))?MixedPhase::finished:MixedPhase::submitted});
            if(!independent&&i>=8){
                std::set<size_t> prior;for(auto j:members[i])prior.insert(leader[j-8]);
                for(auto j:prior)edges.push_back({task_id(e,j),task_id(e,i),MixedPhase::finished});
            }
        }
        }
    return fragment;};
    auto thread_ns=[](){timespec t{};need(!clock_gettime(CLOCK_THREAD_CPUTIME_ID,&t),"thread clock");return uint64_t(t.tv_sec)*1000000000+t.tv_nsec;};
    MixedQueueOptions opt{true,{},true,25000,signal,10000};
    // Controlled logical pressure: preserve physical pool and tickets.
    // Change only future CPU admissions during the middle half.
    opt.monitor=monitor.get();
    opt.bounded_wake=std::getenv("HPM_BOUNDED_WAKE")!=nullptr;
    need(!opt.bounded_wake||fixed,"bounded wake fixed route");
    if(true){
        opt.park_resources=mode!="fixed";opt.prepared_cpu_to_device=!fixed_primary&&(mode=="reroute"||compiled);
        auto total=pairs*(cpu_tasks+gpu_tasks)+pairs-1;
        opt.future_caps=[caps,total,phase=0](uint64_t completed,const Credits& used)mutable->std::optional<Credits>{
            auto cap=caps;
            if(phase==0&&completed>=total/4&&completed<total/2&&used[Resource::cpu_lanes]>1)phase=1;
            if(phase==1&&completed>=3*total/4)phase=2;
            if(phase==1)cap[Resource::cpu_lanes]=1;
            return cap;
        };
    }
    if(fixed)opt.future_caps={};
    if(mode=="cost")opt.prefer_alternative=[&](Id,const Credits& a,const Credits& u){return cost_book.prefer(a,u);};
    size_t next=0;MixedGeneration static_graph;
    if(!streaming)static_graph=make_generation(0,pairs);
    auto service_begin=hpm_clock();auto owner_start=thread_ns();auto start=Clock::now();
    auto stats=streaming?execute_streaming_frontier(caps,[&]()->std::optional<MixedGeneration>{
        if(next==pairs)return {};
        auto first=next;next+=2;return make_generation(first,next);
    },serial,opt,2,256):([&]{opt.edges=static_graph.edges;return execute_mixed_frontier(caps,static_graph.work,serial,opt);}());
    auto service=ns(start);auto service_end=hpm_clock();auto owner_ns=thread_ns()-owner_start;auto& s=stats;
    need(input.peek()==EOF&&uploaded==pairs-1,"stream consumption");
    need(s.completed==pairs*(cpu_tasks+gpu_tasks)+pairs-1&&s.proofs==pairs*(cpu_tasks+gpu_tasks)+(chain?0:gpu_count)+dma_count&&s.terminal==Credits{},"neutral proofs");
    need(validated==pairs,"epoch coverage");
    if(streaming)need(s.injected_generations==pairs/2&&s.retired_generations==pairs/2&&s.descriptor_peak<=256&&s.history_peak<=256,"streaming bounds");
    need(current==pairs-2&&stale_denials==pairs-2&&((serial||independent)?reader_denials<=1:reader_denials==1)&&(!serial||s.peak_active==1),"rotation regression coverage");
    rotate(pairs-1,nullptr);gpu.close();auto final=gpu.stats();
    need(final.context_destroyed&&!final.cleanup_errors&&final.batches==gpu_count&&gpu_count==pairs*gpu_tasks+switched&&cpu_count+switched==pairs*cpu_tasks&&gpu_groups==pairs*40*B+switched*B&&switched==s.route_changes&&final.candidates==2*gpu_groups&&final.selected_candidates==gpu_groups&&final.device_chains==(chain?gpu_count:0)&&final.frame_h2d==(pairs+1)*F,"GPU accounting");
    if(signal){
        auto deadline=Clock::now()+std::chrono::milliseconds(10);
        while(signal->count(CompletionKind::cpu)<cpu_count&&Clock::now()<deadline)signal->wait(100000);
        need(!signal->errors()&&signal->count(CompletionKind::cpu)==cpu_count&&signal->count(CompletionKind::score)==(device_notifying?gpu_count:0)&&signal->count(CompletionKind::gather)==(device_notifying?gpu_count:0)&&signal->count(CompletionKind::dma)==(device_notifying?dma_count:0),"completion signal accounting");
    }
    need(cpu.stats().completed==cpu_count&&!cpu.stats().failed,"CPU accounting");need(swap_quiet(before,discover_host(2)),"swap");
    struct rusage u{};need(!getrusage(RUSAGE_SELF,&u)&&uint64_t(u.ru_maxrss)*1024<=profile.admitted[Resource::host_bytes],"host RSS");
    if(monitor){std::ofstream trace(std::string(argv[7])+".hpm.csv");monitor->csv(trace);}
    const auto& device_trace=gpu.timeline();
    if(engine_trace){std::ofstream out(std::string(argv[7])+".device.csv");out<<"task,stream,kind,begin_ns,end_ns,bytes\n";
        for(auto a:device_trace.intervals)out<<a.task<<','<<a.stream<<','<<unsigned(a.kind)<<','<<a.begin_ns<<','<<a.end_ns<<','<<a.bytes<<'\n';
        need(bool(out),"device export");}
    std::cout<<"{\"device_chain\":"<<(chain?"true":"false")<<",\"device_chains\":"<<final.device_chains<<",\"summary_d2h\":"<<final.summary_d2h<<",\"selected_d2h\":"<<final.selected_d2h<<",\"workers\":"<<workers<<",\"schedule\":\""<<schedule<<"\",\"device_events\":"<<device_trace.intervals.size()<<",\"device_dropped\":"<<device_trace.dropped<<",\"device_origin_lower_ns\":"<<device_trace.origin_lower_ns<<",\"device_origin_upper_ns\":"<<device_trace.origin_upper_ns<<",\"poll_cpu_ns\":"<<s.poll_cpu_ns<<",\"launch_cpu_ns\":"<<s.launch_cpu_ns<<",\"consume_cpu_ns\":"<<s.consume_cpu_ns<<",\"finalize_cpu_ns\":"<<s.finalize_cpu_ns<<",\"source_cpu_ns\":"<<s.source_cpu_ns<<",\"prepare_cpu_ns\":"<<prepare_cpu_ns<<",\"validation_cpu_ns\":"<<validation_cpu_ns<<",\"hpm_events\":"<<(monitor?monitor->size():0)<<",\"hpm_dropped\":"<<(monitor?monitor->dropped():0)<<",\"hpm_capacity_bytes\":"<<(monitor?monitor->capacity_bytes():0)<<",\"hpm_service_begin_ns\":"<<service_begin<<",\"hpm_service_end_ns\":"<<service_end<<",\"prefetch_ns\":"<<final.prefetch_ns<<",\"prefetch_score_overlap_ns\":"<<final.prefetch_score_overlap_ns<<",\"mode\":\""<<mode<<"\",\"pairs\":"<<pairs<<",\"bound_tasks\":"<<bound_tasks<<",\"bound_alternatives\":"<<bound_alternatives<<",\"cost_vetoes\":"<<s.cost_vetoes<<",\"cpu_cost_samples\":"<<cost_book.samples(false)<<",\"gpu_cost_samples\":"<<cost_book.samples(true)<<",\"cpu_cost_ns\":"<<cost_book.cost(false)<<",\"gpu_cost_ns\":"<<cost_book.cost(true)<<",\"lifetime_slots\":"<<lifetime.slots()<<",\"lifetime_reader_peak\":"<<lifetime.reader_peak()<<",\"switched\":"<<switched<<",\"resource_parks\":"<<s.resource_parks<<",\"resource_wakes\":"<<s.resource_wakes<<",\"blocked_peak\":"<<s.blocked_peak<<",\"alternative_peak\":"<<s.alternative_peak<<",\"policy_updates\":"<<s.policy_updates<<",\"policy_denials\":"<<s.policy_denials<<",\"updates_with_live\":"<<s.updates_with_live<<",\"policy_overcommitted\":"<<s.policy_overcommitted<<",\"injected_generations\":"<<s.injected_generations<<",\"retired_generations\":"<<s.retired_generations<<",\"live_injections\":"<<s.live_injections<<",\"descriptor_peak\":"<<s.descriptor_peak<<",\"history_peak\":"<<s.history_peak<<",\"policy_ns\":"<<policy_ns<<",\"service_ns\":"<<service<<",\"validation_ns\":"<<validation_ns<<",\"prepare_ns\":"<<prepare_ns<<",\"early_rotations\":"<<early_rotations<<",\"early_window_dma\":"<<early_window_dma<<",\"early_window_compute\":"<<early_window_compute<<",\"stale_denials\":"<<stale_denials<<",\"reader_denials\":"<<reader_denials<<",\"cpu_batches\":"<<cpu_count<<",\"gpu_groups\":"<<gpu_groups<<",\"gpu_candidates\":"<<final.candidates<<",\"slots\":"<<slots<<",\"batch_limit\":"<<batch_limit<<",\"gpu_batches\":"<<gpu_count<<",\"dma_count\":"<<dma_count<<",\"proofs\":"<<s.proofs<<",\"peak\":"<<s.peak_active<<",\"notified_waits\":"<<s.notified_waits<<",\"timeout_waits\":"<<s.timeout_waits<<",\"cpu_signals\":"<<(signal?signal->count(CompletionKind::cpu):0)<<",\"score_signals\":"<<(signal?signal->count(CompletionKind::score):0)<<",\"gather_signals\":"<<(signal?signal->count(CompletionKind::gather):0)<<",\"dma_signals\":"<<(signal?signal->count(CompletionKind::dma):0)<<",\"spin_budget_denials\":"<<s.spin_budget_denials<<",\"idle_samples\":"<<s.idle_samples<<",\"idle_ema_ns\":"<<s.idle_ema_ns<<",\"adaptive_window_ns\":"<<s.adaptive_window_ns<<",\"owner_cpu_ns\":"<<owner_ns<<",\"sleep_calls\":"<<s.sleep_calls<<",\"spin_ns\":"<<s.spin_ns<<",\"parked_rounds\":"<<s.parked_rounds<<",\"checks\":"<<s.checks<<",\"dependency_edges\":"<<s.dependency_edges<<",\"ready_peak\":"<<s.ready_peak<<",\"credit_denials\":"<<s.credit_denials<<",\"availability_denials\":"<<s.availability_denials<<",\"polls\":"<<s.polls<<",\"denials\":"<<s.denials<<",\"wait_ns\":"<<s.wait_ns<<",\"frame_h2d\":"<<final.frame_h2d<<",\"h2d\":"<<final.h2d<<",\"d2h\":"<<final.d2h<<",\"device_bytes\":"<<final.device_bytes<<",\"pinned_bytes\":"<<final.pinned_bytes<<",\"rss_bytes\":"<<uint64_t(u.ru_maxrss)*1024<<",\"exact\":true,\"terminal_zero\":true,\"context_destroyed\":true}\n";
    return 0;
}catch(const std::exception& e){std::cerr<<e.what()<<'\n';return 1;}}
