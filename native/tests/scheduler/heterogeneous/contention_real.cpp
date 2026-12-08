#include "resident_provider.hpp"
#include "gav1/cpu_score_adapter.hpp"
#include "hetero/mixed_frontier.hpp"
#include "hetero/host_profile.hpp"
#include "hetero/cuda_driver.hpp"
#include <algorithm>
#include <array>
#include <chrono>
#include <cstring>
#include <fstream>
#include <iostream>
#include <map>
#include <numeric>
#include <stdexcept>
using namespace gav1;
using namespace hetero;
using Bytes=std::vector<uint8_t>;
using Clock=std::chrono::steady_clock;
uint64_t ns(Clock::time_point t){return std::chrono::duration_cast<std::chrono::nanoseconds>(Clock::now()-t).count();}
void need(bool v,const char* m){if(!v)throw std::logic_error(m);}
constexpr unsigned W=608,H=1080,F=W*H*3/2,N=64;
struct Group{Bytes src,ref;ResidentGroup rd{};size_t offset{};};
Bytes read(const std::string& p){std::ifstream f(p,std::ios::binary|std::ios::ate);need(bool(f),"file");auto n=f.tellg();need(n>0,"size");Bytes b(static_cast<size_t>(n));f.seekg(0);f.read(reinterpret_cast<char*>(b.data()),n);need(bool(f),"read");return b;}
struct Batch{bool device{};uint64_t begin{},end{};std::vector<size_t> groups;Bytes output;std::vector<ResidentGroup> packed;std::shared_ptr<const ResidentProvider::Score> score;std::shared_ptr<const ResidentProvider::Gather> gather;uint64_t worker_ns{};};
// Independent extra copies use the resident provider's current CUDA context.
// Physical buffers and streams are dedicated, preallocated and charged.
struct CopyLane{
    CudaDriver a;
    CudaDriver::V host{},checkbuf{},stream{},begin{},end{};
    CudaDriver::D device{};
    bool down,submitted{};uint64_t elapsed{};
    static constexpr size_t bytes=8*F;
    static void ck(int rc){if(rc)throw std::runtime_error("copy CUDA "+std::to_string(rc));}
    explicit CopyLane(bool d):down(d){
        try{ck(a.pin(&host,bytes,0));ck(a.pin(&checkbuf,bytes,0));ck(a.alloc(&device,bytes));ck(a.stream_create(&stream,1));ck(a.event_create(&begin,0));ck(a.event_create(&end,0));}
        catch(...){cleanup();throw;}
    }
    void cleanup()noexcept{
        // Normal path quiesced by completion proof; error path synchronizes
        // before freeing these independently owned buffers.
        if(a.ctx_sync()!=0)return;
        if(end)a.event_destroy(end);
        if(begin)a.event_destroy(begin);
        if(stream)a.stream_destroy(stream);
        if(device)a.free(device);
        if(checkbuf)a.unpin(checkbuf);
        if(host)a.unpin(host);
    }
    ~CopyLane(){cleanup();}
    void prepare(std::span<const uint8_t> raw,size_t e){
        need(!submitted,"copy reuse");
        for(size_t i=0;i<8;++i)std::memcpy(static_cast<uint8_t*>(host)+i*F,raw.data()+((e+i)%(raw.size()/F))*F,F);
        std::memset(checkbuf,0,bytes);
        if(down){ck(a.h2d(device,host,bytes,stream));ck(a.ctx_sync());}
    }
    struct Event final:CompletionEvent{
        CopyLane& lane;bool measured{};
        Event(const Operation& op,CopyLane& l):CompletionEvent(op),lane(l){}
        EventStatus poll()override{
            auto rc=lane.a.query(lane.end);
            if(rc==600)return EventStatus::pending;
            if(rc)return EventStatus::failed;
            if(!measured){float ms{};CopyLane::ck(lane.a.elapsed(&ms,lane.begin,lane.end));need(ms>0,"copy elapsed");lane.elapsed+=uint64_t(ms*1000000+0.5);measured=true;}
            return EventStatus::complete;
        }
        bool quiesce()noexcept override{return lane.a.ctx_sync()==0;}
    };
    std::unique_ptr<CompletionEvent> submit(const Operation& op){
        need(!submitted,"copy duplicate");submitted=true;ck(a.record(begin,stream));
        for(size_t i=0;i<8;++i){
            if(down)ck(a.d2h(static_cast<uint8_t*>(checkbuf)+i*F,device+i*F,F,stream));
            else ck(a.h2d(device+i*F,static_cast<uint8_t*>(host)+i*F,F,stream));
        }
        ck(a.record(end,stream));return std::make_unique<Event>(op,*this);
    }
    void verify(){
        need(submitted,"copy missing");
        if(!down){ck(a.d2h(checkbuf,device,bytes,stream));ck(a.ctx_sync());}
        need(!std::memcmp(host,checkbuf,bytes),"copy mismatch");submitted=false;
    }
};
int main(int argc,char**argv){try{
    need(argc==12,"cubin so yuv oracle-prefix pairs arms cpu_lanes batch physical shape order");
    std::string arm=argv[6],order=argv[11];
    need(arm=="C"||arm=="G"||arm=="H"||arm=="D"||arm=="HD"||arm=="CG"||arm=="GHD"||arm=="CHD"||arm=="CGHD","arm");
    bool cpu_on=arm.find('C')!=std::string::npos,device=arm.find('G')!=std::string::npos,up=arm.find('H')!=std::string::npos,down=arm.find('D')!=std::string::npos;
    need(order=="cpu"||order=="device"||order=="interleave","order");
    constexpr unsigned slots=2;
    unsigned lanes=std::stoul(argv[7]),batch=std::stoul(argv[8]),shape=std::stoul(argv[10]);size_t pairs=std::stoul(argv[5]);
    bool smt=std::string(argv[9])=="smt";need(smt||std::string(argv[9])=="physical","topology");
    need(pairs&&pairs<=32&&(shape==16||shape==32||shape==64)&&lanes&&lanes<=8&&batch>=8&&batch<=24&&batch%8==0,"envelope scope");
    auto raw=read(argv[3]);need(raw.size()>=(pairs+1)*F,"input extent");
    auto before=discover_host(1);HostPolicy hp{};hp.reserve_bytes=256*1024*1024;hp.ceilings[Resource::host_bytes]=256*1024*1024;
    hp.allow_smt=smt;hp.ceilings[Resource::cpu_lanes]=lanes;
    hp.ceilings[Resource::task_slots]=lanes+2*slots+2;hp.ceilings[Resource::event_slots]=lanes+slots+2;
    auto p=admit_host(before,hp);if(p.cpu_ids.size()!=lanes){std::cerr<<"CPU admission unavailable\n";return 77;}
    auto caps=p.admitted;caps[Resource::host_bytes]-=192*1024*1024;
    std::unique_ptr<ResidentProvider> gpu;std::unique_ptr<CpuScoreAdapter> adapter;std::unique_ptr<CpuProvider> cpu;
    std::vector<CpuScoreWork> work(lanes);
    std::map<int,size_t> lane;for(size_t i=0;i<p.cpu_ids.size();++i)lane.emplace(p.cpu_ids[i],i);
    auto signal=std::make_shared<CompletionSignal>();
    std::array<Group,N> groups;std::vector<Batch> jobs;
    auto setup=Clock::now();CudaFrontierStats initial{};
    {
        auto physical=p;physical.gpu_admitted=true;physical.admitted[Resource::host_bytes]=5*1024*1024;physical.admitted[Resource::pinned_bytes]=1024*1024;physical.admitted[Resource::device_bytes]=12*1024*1024;physical.admitted[Resource::scratch_bytes]=4*1024*1024;
        gpu=std::make_unique<ResidentProvider>(argv[1],physical,DataVersion{1,2,1},DataVersion{1,1,1},W,H,std::span(raw).subspan(F,F),std::span(raw).first(F),slots,batch,false);
        initial=gpu->stats();need(initial.admitted_slots==slots&&initial.admitted_groups==batch,"actual layout");
        caps[Resource::device_bytes]=initial.device_bytes-initial.frame_storage_bytes+initial.scratch_bound;caps[Resource::pinned_bytes]=initial.pinned_bytes;caps[Resource::scratch_bytes]=initial.scratch_bound;
    }
    {
        adapter=std::make_unique<CpuScoreAdapter>(argv[2],work);auto impl=adapter->implementation(1);
        cpu=std::make_unique<CpuProvider>(p,CpuLimits{lanes,sizeof(size_t),1},std::vector<CpuImplementation>{{1,[&,impl](int id,std::span<const DataAccess>,std::span<const std::byte> payload){
            size_t j;std::memcpy(&j,payload.data(),sizeof j);auto& job=jobs.at(j);auto index=lane.at(id);auto& w=work[index];auto t=hpm_clock(CLOCK_THREAD_CPUTIME_ID);
            for(auto k:job.groups){auto& g=groups[k];w={};w.identity={3,k+1,j+1};w.count=2;w.qindex=208;w.pixels=g.src.size();std::copy(g.src.begin(),g.src.end(),w.source.begin());std::copy(g.ref.begin(),g.ref.end(),w.prediction.begin());for(unsigned z=0;z<2;z++)w.coeff[z]=g.rd.coeff[z];DataAccess a{w.identity,0,sizeof(w),true};impl.execute(id,std::span(&a,1),std::as_bytes(std::span(&index,1)));need(!w.result[0].error&&!w.result[1].error,"CPU arithmetic");auto& r=w.result[w.result[1].sse<w.result[0].sse?1:0];job.output.insert(job.output.end(),r.recon,r.recon+r.pixels);}
            job.worker_ns=hpm_clock(CLOCK_THREAD_CPUTIME_ID)-t;
        }}},signal);
    }
    auto h=std::make_unique<CopyLane>(false),d=std::make_unique<CopyLane>(true);
    auto setup_ns=ns(setup);Credits c{},g{},kept{},release{},copy{};
    c[Resource::cpu_lanes]=c[Resource::task_slots]=c[Resource::event_slots]=1;c[Resource::host_bytes]=256*1024;
    {g[Resource::host_bytes]=2*1024*1024;g[Resource::device_bytes]=caps[Resource::device_bytes]/slots;g[Resource::pinned_bytes]=caps[Resource::pinned_bytes]/slots;g[Resource::scratch_bytes]=caps[Resource::scratch_bytes]/slots;g[Resource::task_slots]=2;g[Resource::event_slots]=1;kept=g;kept[Resource::task_slots]=1;kept[Resource::event_slots]=0;release[Resource::task_slots]=release[Resource::event_slots]=1;}
    copy[Resource::device_bytes]=CopyLane::bytes;copy[Resource::pinned_bytes]=2*CopyLane::bytes;copy[Resource::host_bytes]=copy[Resource::pinned_bytes];copy[Resource::task_slots]=copy[Resource::event_slots]=1;
    caps[Resource::device_bytes]+=2*copy[Resource::device_bytes];caps[Resource::pinned_bytes]+=2*copy[Resource::pinned_bytes];
    uint64_t cpu_groups=0,gpu_groups=0,cpu_batches=0,gpu_batches=0,cpu_span=0,gpu_span=0,up_span=0,down_span=0,overlap=0,checks=0,wakes=0;
    uint64_t service=0,prepare_ns=0,advance_ns=0,validation_ns=0,worker_ns=0,proofs=0,batches=0,selected=0,peak=0;
    for(size_t e=0;e<pairs;++e){
        auto src=std::span(raw).subspan((e+1)*F,F),ref=std::span(raw).subspan(e*F,F);
        if(e){auto t=Clock::now();gpu->advance_pair({1,e+2,1},{1,e+1,1},src);advance_ns+=ns(t);}
        auto prep=Clock::now();size_t offset=0;std::vector<size_t> ids;
        for(size_t i=0;i<N;++i){
            auto& x=groups[i];x=Group{};auto& d=x.rd;unsigned pl=i%3,n=i%4==0?16:i%4==1?64:32;unsigned pw=pl?W/2:W,ph=pl?H/2:H;unsigned bx=(i*3)%(pw/n),by=(i*5)%(ph/n),rx=(bx+1)%(pw/n),ry=(by+2)%(ph/n);
            x.offset=offset;offset+=n*n;d.plane=pl;d.src_x=bx*n;d.src_y=by*n;d.ref_x=rx*n;d.ref_y=ry*n;d.count=2;d.qindex=208;
            size_t off=pl==0?0:pl==1?W*H:W*H+W*H/4;
            for(unsigned row=0;row<n;++row){size_t k=off+(by*n+row)*pw+bx*n,j=off+(ry*n+row)*pw+rx*n;x.src.insert(x.src.end(),src.begin()+k,src.begin()+k+n);x.ref.insert(x.ref.end(),ref.begin()+j,ref.begin()+j+n);}
            for(unsigned z=0;z<2;++z){auto& q=d.coeff[z];q.tx_size=n;q.eob=4;q.scan[0]=int(i%5)-2;q.scan[1]=z?2:-1;q.scan[3]=pl+1;}
            if(n==shape)ids.push_back(i);
        }
        auto oracle=read(std::string(argv[4])+std::to_string(e)+".bin");need(oracle.size()==offset*8,"oracle extent");
        std::vector<size_t> all;for(int r=0;r<8;++r)all.insert(all.end(),ids.begin(),ids.end());jobs.clear();
        auto add=[&](bool dev,size_t j,size_t limit){
            Batch b;b.device=dev;auto end=std::min(all.size(),j+limit);b.groups.assign(all.begin()+j,all.begin()+end);b.output.reserve(b.groups.size()*shape*shape);
            for(auto k:b.groups)b.packed.push_back(groups[k].rd);
            jobs.push_back(std::move(b));
        };
        if(up)h->prepare(raw,e);
        if(down)d->prepare(raw,e);
        if(order=="interleave"){
            size_t c=0,g=0;while((cpu_on&&c<all.size())||(device&&g<all.size())){
                if(cpu_on&&c<all.size()){add(false,c,8);c+=8;}
                if(device&&g<all.size()){add(true,g,batch);g+=batch;}
            }
        }else{
            if(order=="device"&&device)for(size_t j=0;j<all.size();j+=batch)add(true,j,batch);
            if(cpu_on)for(size_t j=0;j<all.size();j+=8)add(false,j,8);
            if(order=="cpu"&&device)for(size_t j=0;j<all.size();j+=batch)add(true,j,batch);
        }
        std::vector<MixedWork> tasks;tasks.reserve(jobs.size()+2);
        uint64_t ub=0,ue=0,db=0,de=0;
        auto addcopy=[&](CopyLane& lane,uint64_t& b,uint64_t& end,Id id){
            tasks.push_back({id,copy,{},{},{},[]{return true;},[&lane,&b](const Operation& op){b=hpm_clock();return lane.submit(op);},{},[&end]{end=hpm_clock();}});
        };
        if(order=="device"){if(up)addcopy(*h,ub,ue,e*256+200);if(down)addcopy(*d,db,de,e*256+201);}
        for(size_t j=0;j<jobs.size();++j){
            Id id=e*256+j+1;auto v=DataVersion{2,id,1};
            if(!jobs[j].device)tasks.push_back({id,c,{},{},{},[&]{return cpu->available();},[&,j](const Operation& op){jobs[j].begin=hpm_clock();return cpu->submit({1,op,{},std::as_bytes(std::span(&j,1))});},{},[&,j]{jobs[j].end=hpm_clock();}});
            else tasks.push_back({id,g,kept,release,v,[]{return true;},[&,j,v](const Operation& op){auto& b=jobs[j];b.begin=hpm_clock();b.score=gpu->stage_score(op,v,b.packed);return gpu->submit({ResidentProvider::score_id,op,gpu->staged_accesses(),{}});},[&,j,v,id](const Operation& op){auto& b=jobs[j];auto a=b.score->summaries();need(a.size()==2*b.groups.size(),"summary");std::vector<uint32_t> choices(b.groups.size());for(size_t k=0;k<choices.size();++k){need(!a[2*k].error&&!a[2*k+1].error,"GPU arithmetic");choices[k]=a[2*k+1].sse<a[2*k].sse?1:0;}b.gather=gpu->stage_gather(op,v,{4,id,1},choices);return gpu->submit({ResidentProvider::gather_id,op,gpu->staged_accesses(),{}});},[&,j]{auto& b=jobs[j];for(auto& r:b.gather->results())b.output.insert(b.output.end(),r.recon,r.recon+r.pixels);b.gather.reset();b.score.reset();b.end=hpm_clock();}});
        }
        if(order!="device"){if(up)addcopy(*h,ub,ue,e*256+200);if(down)addcopy(*d,db,de,e*256+201);}
        prepare_ns+=ns(prep);MixedQueueOptions q{true,{},true,25000,signal,10000};q.park_resources=true;q.bounded_wake=true;
        auto count=tasks.size();auto expected=count+std::count_if(jobs.begin(),jobs.end(),[](const Batch& b){return b.device;});
        auto t=Clock::now();bool injected=false;
        auto stats=execute_streaming_frontier(caps,[&]()->std::optional<MixedGeneration>{
            if(injected)return {};
            injected=true;return MixedGeneration{std::move(tasks),{},{}};
        },false,q,2,128);service+=ns(t);
        need(stats.completed==count&&stats.proofs==expected&&stats.terminal==Credits{}&&stats.resource_parks==stats.resource_wakes,"proof count");proofs+=stats.proofs;batches+=jobs.size();peak=std::max(peak,stats.peak_active);checks+=stats.checks;wakes+=stats.resource_wakes;
        uint64_t cb=UINT64_MAX,ce=0,gb=UINT64_MAX,ge=0;
        for(auto& b:jobs){
            need(b.begin&&b.end>=b.begin,"completion interval");
            if(b.device){gb=std::min(gb,b.begin);ge=std::max(ge,b.end);gpu_groups+=b.groups.size();++gpu_batches;}
            else{cb=std::min(cb,b.begin);ce=std::max(ce,b.end);cpu_groups+=b.groups.size();++cpu_batches;}
        }
        if(cpu_on)cpu_span+=ce-cb;
        if(device)gpu_span+=ge-gb;
        if(cpu_on&&device&&std::min(ce,ge)>std::max(cb,gb))overlap+=std::min(ce,ge)-std::max(cb,gb);
        if(up){need(ub&&ue>=ub,"up proof");up_span+=ue-ub;}
        if(down){need(db&&de>=db,"down proof");down_span+=de-db;}
        auto val=Clock::now();
        for(auto& b:jobs){size_t pos=0;for(auto k:b.groups){auto& x=groups[k];need(pos+x.src.size()<=b.output.size()&&std::equal(b.output.begin()+pos,b.output.begin()+pos+x.src.size(),oracle.begin()+x.offset),"exact oracle");pos+=x.src.size();++selected;}need(pos==b.output.size(),"output extent");worker_ns+=b.worker_ns;}
        if(up)h->verify();
        if(down)d->verify();
        validation_ns+=ns(val);
    }
    auto td=Clock::now();auto up_event=h->elapsed,down_event=d->elapsed;need(up_event<=up_span+20000&&down_event<=down_span+20000,"copy event/host enclosure");h.reset();d.reset();gpu->close();auto final=gpu->stats();
    need(final.context_destroyed&&!final.cleanup_errors&&final.batches==gpu_batches&&final.candidates==2*gpu_groups,"device proof");
    need(cpu->stats().completed==cpu_batches&&!cpu->stats().failed,"CPU proof");cpu.reset();
    auto teardown_ns=ns(td);need(swap_quiet(before,discover_host(2)),"swap quiet");
    std::cout<<"{\"arm\":\""<<arm<<"\",\"order\":\""<<order<<"\",\"cpu_groups\":"<<cpu_groups<<",\"gpu_groups\":"<<gpu_groups<<",\"cpu_batches\":"<<cpu_batches<<",\"gpu_batches\":"<<gpu_batches<<",\"cpu_span_ns\":"<<cpu_span<<",\"gpu_span_ns\":"<<gpu_span<<",\"cpu_gpu_owner_overlap_ns\":"<<overlap<<",\"up_span_ns\":"<<up_span<<",\"down_span_ns\":"<<down_span<<",\"up_event_ns\":"<<up_event<<",\"down_event_ns\":"<<down_event<<",\"up_bytes\":"<<(up?pairs*CopyLane::bytes:0)<<",\"down_bytes\":"<<(down?pairs*CopyLane::bytes:0)<<",\"checks\":"<<checks<<",\"wakes\":"<<wakes<<",\"device\":\""<<(device?"gpu":"cpu")<<"\",\"shape\":"<<shape<<",\"lanes\":"<<lanes<<",\"batch\":"<<batch<<",\"smt\":"<<(smt?"true":"false")<<",\"pairs\":"<<pairs<<",\"groups\":"<<selected<<",\"batches\":"<<batches<<",\"proofs\":"<<proofs<<",\"peak\":"<<peak<<",\"service_ns\":"<<service<<",\"setup_ns\":"<<setup_ns<<",\"teardown_ns\":"<<teardown_ns<<",\"prepare_ns\":"<<prepare_ns<<",\"advance_ns\":"<<advance_ns<<",\"validation_ns\":"<<validation_ns<<",\"worker_ns\":"<<worker_ns<<",\"h2d\":"<<final.h2d<<",\"d2h\":"<<final.d2h<<",\"frame_h2d\":"<<final.frame_h2d<<",\"device_bytes\":"<<final.device_bytes<<",\"pinned_bytes\":"<<final.pinned_bytes<<",\"context_destroyed\":"<<(final.context_destroyed?"true":"false")<<",\"cpu_ids\":[";
    for(size_t i=0;i<p.cpu_ids.size();++i){if(i)std::cout<<',';std::cout<<p.cpu_ids[i];}std::cout<<"],\"exact\":true}\n";return 0;
}catch(const std::exception& e){std::cerr<<e.what()<<'\n';return 1;}}
