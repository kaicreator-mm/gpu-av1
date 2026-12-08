#include "resident_provider.hpp"
#include "gav1/cpu_score_adapter.hpp"
#include "hetero/mixed_frontier.hpp"
#include "hetero/host_profile.hpp"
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
struct Batch{std::vector<size_t> groups;Bytes output;std::vector<ResidentGroup> packed;std::shared_ptr<const ResidentProvider::Score> score;std::shared_ptr<const ResidentProvider::Gather> gather;uint64_t worker_ns{};};
int main(int argc,char**argv){try{
    need(argc==11,"cubin so yuv oracle-prefix pairs cpu|gpu lanes batch physical|smt shape");
    bool device=std::string(argv[6])=="gpu";need(device||std::string(argv[6])=="cpu","device");
    unsigned lanes=std::stoul(argv[7]),batch=std::stoul(argv[8]),shape=std::stoul(argv[10]);size_t pairs=std::stoul(argv[5]);
    bool smt=std::string(argv[9])=="smt";need(smt||std::string(argv[9])=="physical","topology");
    need(pairs&&pairs<=32&&(shape==16||shape==32||shape==64)&&lanes&&lanes<=(device?2:16)&&batch>=8&&batch<=24&&batch%8==0&&(!device?batch==8:true),"envelope scope");
    auto raw=read(argv[3]);need(raw.size()>=(pairs+1)*F,"input extent");
    auto before=discover_host(1);HostPolicy hp{};hp.reserve_bytes=256*1024*1024;hp.ceilings[Resource::host_bytes]=256*1024*1024;
    hp.allow_smt=smt;hp.ceilings[Resource::cpu_lanes]=device?1:lanes;
    hp.ceilings[Resource::task_slots]=device?2*lanes:lanes;hp.ceilings[Resource::event_slots]=lanes;
    auto p=admit_host(before,hp);if(p.cpu_ids.size()!=(device?1:lanes)){std::cerr<<"CPU admission unavailable\n";return 77;}
    auto caps=p.admitted;caps[Resource::host_bytes]-=192*1024*1024;
    std::unique_ptr<ResidentProvider> gpu;std::unique_ptr<CpuScoreAdapter> adapter;std::unique_ptr<CpuProvider> cpu;
    std::vector<CpuScoreWork> work(device?0:lanes);
    std::map<int,size_t> lane;for(size_t i=0;i<p.cpu_ids.size();++i)lane.emplace(p.cpu_ids[i],i);
    auto signal=std::make_shared<CompletionSignal>();
    std::array<Group,N> groups;std::vector<Batch> jobs;
    auto setup=Clock::now();CudaFrontierStats initial{};
    if(device){
        auto physical=p;physical.gpu_admitted=true;physical.admitted[Resource::host_bytes]=5*1024*1024;physical.admitted[Resource::pinned_bytes]=1024*1024;physical.admitted[Resource::device_bytes]=12*1024*1024;physical.admitted[Resource::scratch_bytes]=4*1024*1024;
        gpu=std::make_unique<ResidentProvider>(argv[1],physical,DataVersion{1,2,1},DataVersion{1,1,1},W,H,std::span(raw).subspan(F,F),std::span(raw).first(F),lanes,batch,false);
        initial=gpu->stats();need(initial.admitted_slots==lanes&&initial.admitted_groups==batch,"actual layout");
        caps[Resource::device_bytes]=initial.device_bytes-initial.frame_storage_bytes+initial.scratch_bound;caps[Resource::pinned_bytes]=initial.pinned_bytes;caps[Resource::scratch_bytes]=initial.scratch_bound;
    }else{
        adapter=std::make_unique<CpuScoreAdapter>(argv[2],work);auto impl=adapter->implementation(1);
        cpu=std::make_unique<CpuProvider>(p,CpuLimits{lanes,sizeof(size_t),1},std::vector<CpuImplementation>{{1,[&,impl](int id,std::span<const DataAccess>,std::span<const std::byte> payload){
            size_t j;std::memcpy(&j,payload.data(),sizeof j);auto& job=jobs.at(j);auto index=lane.at(id);auto& w=work[index];auto t=hpm_clock(CLOCK_THREAD_CPUTIME_ID);
            for(auto k:job.groups){auto& g=groups[k];w={};w.identity={3,k+1,j+1};w.count=2;w.qindex=208;w.pixels=g.src.size();std::copy(g.src.begin(),g.src.end(),w.source.begin());std::copy(g.ref.begin(),g.ref.end(),w.prediction.begin());for(unsigned z=0;z<2;z++)w.coeff[z]=g.rd.coeff[z];DataAccess a{w.identity,0,sizeof(w),true};impl.execute(id,std::span(&a,1),std::as_bytes(std::span(&index,1)));need(!w.result[0].error&&!w.result[1].error,"CPU arithmetic");auto& r=w.result[w.result[1].sse<w.result[0].sse?1:0];job.output.insert(job.output.end(),r.recon,r.recon+r.pixels);}
            job.worker_ns=hpm_clock(CLOCK_THREAD_CPUTIME_ID)-t;
        }}},signal);
    }
    auto setup_ns=ns(setup);Credits c{},g{},kept{},release{};
    c[Resource::cpu_lanes]=c[Resource::task_slots]=c[Resource::event_slots]=1;c[Resource::host_bytes]=256*1024;
    if(device){g[Resource::host_bytes]=2*1024*1024;g[Resource::device_bytes]=caps[Resource::device_bytes]/lanes;g[Resource::pinned_bytes]=caps[Resource::pinned_bytes]/lanes;g[Resource::scratch_bytes]=caps[Resource::scratch_bytes]/lanes;g[Resource::task_slots]=2;g[Resource::event_slots]=1;kept=g;kept[Resource::task_slots]=1;kept[Resource::event_slots]=0;release[Resource::task_slots]=release[Resource::event_slots]=1;}
    uint64_t service=0,prepare_ns=0,advance_ns=0,validation_ns=0,worker_ns=0,proofs=0,batches=0,selected=0,peak=0;
    for(size_t e=0;e<pairs;++e){
        auto src=std::span(raw).subspan((e+1)*F,F),ref=std::span(raw).subspan(e*F,F);
        if(device&&e){auto t=Clock::now();gpu->advance_pair({1,e+2,1},{1,e+1,1},src);advance_ns+=ns(t);}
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
        for(size_t j=0;j<all.size();j+=batch){Batch b;auto end=std::min(all.size(),j+batch);b.groups.assign(all.begin()+j,all.begin()+end);b.output.reserve(b.groups.size()*shape*shape);for(auto k:b.groups)b.packed.push_back(groups[k].rd);jobs.push_back(std::move(b));}
        std::vector<MixedWork> tasks;tasks.reserve(jobs.size());
        for(size_t j=0;j<jobs.size();++j){
            Id id=e*256+j+1;auto v=DataVersion{2,id,1};
            if(!device)tasks.push_back({id,c,{},{},{},[&]{return cpu->available();},[&,j](const Operation& op){return cpu->submit({1,op,{},std::as_bytes(std::span(&j,1))});},{},{}});
            else tasks.push_back({id,g,kept,release,v,[]{return true;},[&,j,v](const Operation& op){auto& b=jobs[j];b.score=gpu->stage_score(op,v,b.packed);return gpu->submit({ResidentProvider::score_id,op,gpu->staged_accesses(),{}});},[&,j,v,id](const Operation& op){auto& b=jobs[j];auto a=b.score->summaries();need(a.size()==2*b.groups.size(),"summary");std::vector<uint32_t> choices(b.groups.size());for(size_t k=0;k<choices.size();++k){need(!a[2*k].error&&!a[2*k+1].error,"GPU arithmetic");choices[k]=a[2*k+1].sse<a[2*k].sse?1:0;}b.gather=gpu->stage_gather(op,v,{4,id,1},choices);return gpu->submit({ResidentProvider::gather_id,op,gpu->staged_accesses(),{}});},[&,j]{auto& b=jobs[j];for(auto& r:b.gather->results())b.output.insert(b.output.end(),r.recon,r.recon+r.pixels);b.gather.reset();b.score.reset();}});
        }
        prepare_ns+=ns(prep);MixedQueueOptions q{true,{},true,25000,device?nullptr:signal,10000};
        auto t=Clock::now();auto stats=execute_mixed_frontier(caps,tasks,false,q);service+=ns(t);
        need(stats.completed==jobs.size()&&stats.proofs==jobs.size()*(device?2:1)&&stats.terminal==Credits{},"proof count");proofs+=stats.proofs;batches+=jobs.size();peak=std::max(peak,stats.peak_active);
        auto val=Clock::now();
        for(auto& b:jobs){size_t pos=0;for(auto k:b.groups){auto& x=groups[k];need(pos+x.src.size()<=b.output.size()&&std::equal(b.output.begin()+pos,b.output.begin()+pos+x.src.size(),oracle.begin()+x.offset),"exact oracle");pos+=x.src.size();++selected;}need(pos==b.output.size(),"output extent");worker_ns+=b.worker_ns;}
        validation_ns+=ns(val);
    }
    auto td=Clock::now();CudaFrontierStats final{};if(device){gpu->close();final=gpu->stats();need(final.context_destroyed&&!final.cleanup_errors&&final.batches==batches&&final.candidates==2*selected,"device proof");}else{need(cpu->stats().completed==batches&&!cpu->stats().failed,"CPU proof");cpu.reset();}
    auto teardown_ns=ns(td);need(swap_quiet(before,discover_host(2)),"swap quiet");
    std::cout<<"{\"device\":\""<<(device?"gpu":"cpu")<<"\",\"shape\":"<<shape<<",\"lanes\":"<<lanes<<",\"batch\":"<<batch<<",\"smt\":"<<(smt?"true":"false")<<",\"pairs\":"<<pairs<<",\"groups\":"<<selected<<",\"batches\":"<<batches<<",\"proofs\":"<<proofs<<",\"peak\":"<<peak<<",\"service_ns\":"<<service<<",\"setup_ns\":"<<setup_ns<<",\"teardown_ns\":"<<teardown_ns<<",\"prepare_ns\":"<<prepare_ns<<",\"advance_ns\":"<<advance_ns<<",\"validation_ns\":"<<validation_ns<<",\"worker_ns\":"<<worker_ns<<",\"h2d\":"<<final.h2d<<",\"d2h\":"<<final.d2h<<",\"frame_h2d\":"<<final.frame_h2d<<",\"device_bytes\":"<<final.device_bytes<<",\"pinned_bytes\":"<<final.pinned_bytes<<",\"context_destroyed\":"<<(device&&final.context_destroyed?"true":"false")<<",\"cpu_ids\":[";
    for(size_t i=0;i<p.cpu_ids.size();++i){if(i)std::cout<<',';std::cout<<p.cpu_ids[i];}std::cout<<"],\"exact\":true}\n";return 0;
}catch(const std::exception& e){std::cerr<<e.what()<<'\n';return 1;}}
