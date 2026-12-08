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
    need(argc==8,"usage cubin native.so 3frames.yuv oracle0.bin oracle1.bin barrier|joint output-prefix");
    std::string mode=argv[6];need(mode=="barrier"||mode=="joint","mode");
    auto read=[](const char* path){std::ifstream f(path,std::ios::binary|std::ios::ate);need(bool(f),"file");auto n=f.tellg();need(n>0,"size");Bytes b(static_cast<size_t>(n));f.seekg(0);f.read(reinterpret_cast<char*>(b.data()),n);need(bool(f),"read");return b;};
    auto raw=read(argv[3]);need(raw.size()==3*F,"three frames");
    auto a0=read(argv[4]),a1=read(argv[5]);need(a0.size()==819200&&a1.size()==819200,"oracle size");
    std::array<Pair,2> pair;
    for(unsigned e=0;e<2;e++){
        auto& p=pair[e];auto src=std::span(raw).subspan((e+1)*F,F),ref=std::span(raw).subspan(e*F,F);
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
    }
    auto before=discover_host(1);HostPolicy hp{};hp.reserve_bytes=256*1024*1024;hp.ceilings[Resource::host_bytes]=256*1024*1024;hp.ceilings[Resource::cpu_lanes]=4;hp.ceilings[Resource::task_slots]=8;hp.ceilings[Resource::event_slots]=6;auto profile=admit_host(before,hp);need(profile.cpu_ids.size()==4,"four physical workers");
    auto physical=profile;physical.gpu_admitted=true;physical.admitted[Resource::host_bytes]=5*1024*1024;physical.admitted[Resource::pinned_bytes]=512*1024+F;physical.admitted[Resource::device_bytes]=12*1024*1024;physical.admitted[Resource::scratch_bytes]=4*1024*1024;
    physical.admitted[Resource::task_slots]=4;physical.admitted[Resource::event_slots]=2;
    DataVersion f0{1,1,1},f1{1,2,1},f2{1,3,1};
    ResidentProvider gpu(argv[1],physical,f1,f0,W,H,std::span(raw).subspan(F,F),std::span(raw).first(F),2,8,true);
    gpu.prefetch_pair(f2,f1,std::span(raw).subspan(2*F,F));gpu.finish_prefetch();
    auto initial=gpu.stats();need(initial.admitted_slots==2&&initial.admitted_groups==8,"GPU layout");
    std::vector<CpuScoreWork> work(4);CpuScoreAdapter adapter(argv[2],work);auto impl=adapter.implementation(1);
    std::map<int,size_t> lane;for(size_t i=0;i<4;i++)lane.emplace(profile.cpu_ids[i],i);
    CpuProvider cpu(profile,{4,sizeof(size_t),1},{{1,[&](int id,std::span<const DataAccess>,std::span<const std::byte> payload){
        size_t x;std::memcpy(&x,payload.data(),sizeof x);auto e=x/T,i=x%T;auto& p=pair.at(e);auto index=lane.at(id);auto& w=work[index];auto& out=p.output[i];
        for(size_t k=(i*B)%N;k<(i*B)%N+B;k++){auto& g=p.groups[p.order[k]];w={};w.identity={3,x+1,k+1};w.count=2;w.qindex=208;w.pixels=g.src.size();std::copy(g.src.begin(),g.src.end(),w.source.begin());std::copy(g.ref.begin(),g.ref.end(),w.prediction.begin());for(unsigned j=0;j<2;j++)w.coeff[j]=g.rd.coeff[j];DataAccess a{w.identity,0,sizeof(w),true};impl.execute(id,std::span(&a,1),std::as_bytes(std::span(&index,1)));need(!w.result[0].error&&!w.result[1].error,"CPU arithmetic");auto& r=w.result[w.result[1].sse<w.result[0].sse?1:0];out.insert(out.end(),r.recon,r.recon+r.pixels);}
    }}});
    Credits caps=profile.admitted;caps[Resource::host_bytes]-=192*1024*1024;caps[Resource::device_bytes]=initial.device_bytes-initial.frame_storage_bytes+initial.scratch_bound;caps[Resource::pinned_bytes]=initial.pinned_bytes-initial.frame_pinned_bytes;caps[Resource::scratch_bytes]=initial.scratch_bound;
    Credits c{},g{},kept{},release{};c[Resource::cpu_lanes]=c[Resource::task_slots]=c[Resource::event_slots]=1;c[Resource::host_bytes]=256*1024;g[Resource::host_bytes]=2*1024*1024;g[Resource::device_bytes]=caps[Resource::device_bytes]/2;g[Resource::pinned_bytes]=caps[Resource::pinned_bytes]/2;g[Resource::scratch_bytes]=caps[Resource::scratch_bytes]/2;g[Resource::task_slots]=2;g[Resource::event_slots]=1;kept=g;kept[Resource::task_slots]=1;kept[Resource::event_slots]=0;release[Resource::task_slots]=release[Resource::event_slots]=1;
    size_t cross=0,cross_gpu=0,done0=0,done1=0,cpu_count=0,gpu_count=0;
    std::array<size_t,2> done{};
    auto graph=[&](size_t start,size_t count){
        auto pp=profile;pp.gpu_admitted=true;pp.admitted=caps;pp.admitted[Resource::host_bytes]+=3*F;pp.admitted[Resource::device_bytes]+=3*F;
        std::array<Id,2> loc{1,2};std::array<PlanData,3> data{{{f0,F,loc,true},{f1,F,loc,true},{f2,F,loc,true}}};
        std::array<PlanStorage,2> stores{{{1,Location::host,3*F},{2,Location::device,3*F}}};
        std::array<PlanDevice,2> devices{{{1,DeviceKind::cpu,1,4},{2,DeviceKind::cuda,2,2}}};
        std::array<std::array<DataAccess,2>,2> accesses{{std::array<DataAccess,2>{{{f1,0,F,false},{f0,0,F,false}}},std::array<DataAccess,2>{{{f2,0,F,false},{f1,0,F,false}}}}};
        std::vector<PlanTask> tasks;std::vector<Dependency> deps(2*T);std::vector<Variant> vars(2*T);
        for(size_t e=start;e<start+count;e++)for(size_t i=0;i<T;i++){size_t x=e*T+i;auto device=pair[e].route[i];std::span<const Dependency> pred;if(i>=8){deps[x]={x+1-8,DependencyKind::computed};pred=std::span(&deps[x],1);}vars[x]=device==1?Variant{{1,1,1,1,DeviceKind::cpu,8,8,false,false,false,c},{200000,CostKind::conservative}}:Variant{{1,2,1,2,DeviceKind::cuda,8,8,false,false,false,g},{200000,CostKind::conservative}};tasks.push_back({{x+1,1,0,0,pred,accesses[e],B},1,std::span(&vars[x],1),{}});}
        PlanRequest request{pp,1,devices,stores,data,{},tasks,{}};
        auto resolve=[&](const PlanStep& step)->MixedWork{
            size_t x=step.task-1,e=x/T,i=x%T;auto& p=pair.at(e);need(step.device==p.route[i],"route");
            auto launch=[&,e,i](bool isgpu){need(!pair[e].launched[i],"duplicate launch");pair[e].launched[i]=true;if(e==1&&done[0]<T){++cross;if(isgpu)++cross_gpu;}};
            auto finish=[&,e,i]{need(!pair[e].finished[i],"duplicate finish");pair[e].finished[i]=true;++done[e];};
            if(step.device==1)return {x+1,c,{},{},{},[&]{return cpu.available();},[&,x,launch](const Operation& op){launch(false);++cpu_count;return cpu.submit({1,op,{},std::as_bytes(std::span(&x,1))});},{},finish};
            DataVersion v{2,x+1,1};
            return {x+1,g,kept,release,v,[]{return true;},[&,e,i,v,launch](const Operation& op){launch(true);++gpu_count;auto& z=pair[e];z.scores[i]=gpu.stage_score_pair(op,v,e?f2:f1,e?f1:f0,std::span(z.ordered).subspan((i*B)%N,B));return gpu.submit({ResidentProvider::score_id,op,gpu.staged_accesses(),{}});},
            [&,e,i,v,x](const Operation& op){auto& z=pair[e];auto a=z.scores[i]->summaries();need(a.size()==2*B,"summary");std::array<uint32_t,B> choices{};for(size_t k=0;k<B;k++){need(!a[2*k].error&&!a[2*k+1].error,"GPU arithmetic");choices[k]=a[2*k+1].sse<a[2*k].sse?1:0;}z.gathers[i]=gpu.stage_gather(op,v,{4,x+1,1},choices);return gpu.submit({ResidentProvider::gather_id,op,gpu.staged_accesses(),{}});},
            [&,e,i,finish]{auto& z=pair[e];auto a=z.gathers[i]->results();need(a.size()==B,"gather");for(auto& r:a)z.output[i].insert(z.output[i].end(),r.recon,r.recon+r.pixels);z.gathers[i].reset();z.scores[i].reset();finish();}};
        };
        PlannedFrontierOptions opt;opt.trace=true;opt.abort_provider=[&]{return gpu.abort();};opt.cpu_epoch=[&]{return cpu.completion_epoch();};opt.wait_cpu=[&](uint64_t x){cpu.wait_completion(x);};
        auto s=execute_planned_frontier(request,resolve,false,std::move(opt));need(s.execution.terminal==Credits{}&&s.execution.completed==count*T,"terminal");
        return s;
    };
    auto start=Clock::now();uint64_t wall=0,planning=0,proofs=0,peak=0;
    auto take=[&](PlannedFrontierStats s){wall+=s.execution.wall_ns;planning+=s.planning_ns;proofs+=s.execution.proofs;peak=std::max(peak,s.execution.peak_active);};
    if(mode=="joint")take(graph(0,2));else{take(graph(0,1));take(graph(1,1));}
    auto service=ns(start);done0=done[0];done1=done[1];need(done0==T&&done1==T&&cpu_count+gpu_count==2*T&&proofs==2*T+gpu_count,"proof counts");
    for(size_t e=0;e<2;e++){auto& p=pair[e];Bytes result;for(size_t round=0;round<8;round++){std::array<Bytes,N> restored;for(size_t b=0;b<8;b++){auto& bytes=p.output[round*8+b];size_t off=0;for(size_t k=0;k<B;k++){auto at=p.order[b*B+k];auto n=p.groups[at].src.size();need(off+n<=bytes.size(),"extent");restored[at].assign(bytes.begin()+off,bytes.begin()+off+n);off+=n;}need(off==bytes.size(),"batch extent");}for(auto& b:restored)result.insert(result.end(),b.begin(),b.end());}need(result==(e?a1:a0),"frozen oracle mismatch");std::ofstream o(std::string(argv[7])+"-"+std::to_string(e)+".bin",std::ios::binary);o.write(reinterpret_cast<const char*>(result.data()),result.size());need(bool(o),"output");}
    gpu.advance_pair(f2,f1,std::span(raw).subspan(2*F,F));gpu.close();auto final=gpu.stats();need(final.context_destroyed&&!final.cleanup_errors&&final.batches==gpu_count&&final.frame_h2d==3*F,"GPU accounting");need(cpu.stats().completed==cpu_count&&!cpu.stats().failed,"CPU accounting");need(swap_quiet(before,discover_host(2)),"swap");
    std::cout<<"{\"mode\":\""<<mode<<"\",\"service_ns\":"<<service<<",\"graph_ns\":"<<wall<<",\"planning_ns\":"<<planning<<",\"cross_frame_launches\":"<<cross<<",\"cross_frame_gpu_launches\":"<<cross_gpu<<",\"cpu_batches\":"<<cpu_count<<",\"gpu_batches\":"<<gpu_count<<",\"proofs\":"<<proofs<<",\"peak\":"<<peak<<",\"frame_h2d\":"<<final.frame_h2d<<",\"h2d\":"<<final.h2d<<",\"d2h\":"<<final.d2h<<",\"device_bytes\":"<<final.device_bytes<<",\"pinned_bytes\":"<<final.pinned_bytes<<",\"exact\":true,\"terminal_zero\":true,\"context_destroyed\":true}\n";
    return 0;
}catch(const std::exception& e){std::cerr<<e.what()<<'\n';return 1;}}
