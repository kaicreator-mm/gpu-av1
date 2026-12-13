#include "owner_raster.hpp"
#include "resident_cli.hpp"
#include <chrono>
#include <fstream>
#include <iostream>
#include <iomanip>
#include <dlfcn.h>
#include <memory>
using namespace gav1;
using namespace gav1::cli;
using Clock=std::chrono::steady_clock;
using Bytes=std::vector<uint8_t>;
struct Run {DeclaredGopOutput output;uint64_t ns{},raster_ns{},windows{},numeric{},commits{},batches{},blocks{};};
Run encode(const char* alg,CodecBytes a,CodecBytes b,bool fast,const hetero::HostSnapshot& host,const hetero::ResourceProfile& profile,unsigned group=0){
    Run r;
    auto close=[](void* p){if(p)dlclose(p);};
    std::unique_ptr<void,decltype(close)> lib(dlopen(alg,RTLD_NOW|RTLD_LOCAL),close);
    require(bool(lib),"native inverse library");
    using Inverse=int(*)(const int*,int*,unsigned,int);
    auto inverse=reinterpret_cast<Inverse>(dlsym(lib.get(),"inverse_native_on_cpu"));
    require(inverse!=nullptr,"native inverse symbol");
    InverseBatchExecutor batch;
    if(group)batch=[&](std::span<const int> in,std::span<int> out,unsigned n,std::span<const InverseRegion> regions){
        require(n>0&&n<=inverse_group_limit&&regions.size()==n&&in.size()==n*inverse_input_ints&&out.size()==n*inverse_output_ints,"actual grouped inverse extent");
        for(unsigned i=0;i<n;++i)require(inverse(in.data()+i*inverse_input_ints,out.data()+i*inverse_output_ints,1,profile.cpu_ids.front())==0,"actual native inverse");
        ++r.batches;r.blocks+=n;
    };
    auto start=Clock::now();
    r.output=encode_ip_declared(1,1920,1080,a,b,alg,
        [&](const hetero::SemanticWindow& w,const InterFrontier& f,std::span<const hetero::Id> ids){
            require(w.required_predecessor==r.windows++,"window order");
            auto t=Clock::now();
            auto stage=f.tasks.front().stage;
            if(stage==InterStage::numeric||stage==InterStage::intra_rd){
                if(fast){auto x=owner_raster(w,f,ids,host,profile);r.numeric+=x.numeric;r.commits+=x.commits;}
                else if(f.split_rd){auto x=execute_mixed_raster(w,f,ids,host,profile);r.numeric+=x.numeric_bodies;r.commits+=x.rd.normative_commits;}
                else execute_cpu_raster(w,f,ids,host,profile);
                r.raster_ns+=std::chrono::duration_cast<std::chrono::nanoseconds>(Clock::now()-t).count();
            }else for(auto id:w.graph.topological_order){
                auto it=std::find(ids.begin(),ids.end(),id);require(it!=ids.end(),"host task");f.tasks[size_t(it-ids.begin())].run();
            }
        },true,batch,InverseResultMode::full,group);
    r.ns=std::chrono::duration_cast<std::chrono::nanoseconds>(Clock::now()-start).count();
    require(r.output.generations==r.windows&&r.output.published_frames==2&&r.output.reference_imports==1&&
        r.numeric==r.output.inter.sb&&r.commits==r.numeric,"GOP retirement");
    if(group)require(r.batches&&r.blocks,"grouped provider actually consumed");
    return r;
}
void same(const KeyOutput& a,const KeyOutput& b){
    require(a.packet==b.packet&&a.visible_recon==b.visible_recon&&a.canonical==b.canonical&&a.proposals==b.proposals&&a.tile==b.tile,"exact output");
}
int main(int argc,char** argv){
    try{
        require(argc==3,"algorithm input");
        constexpr size_t n=1920*1080*3/2;
        Bytes raw(2*n);std::ifstream f(argv[2],std::ios::binary);f.read(reinterpret_cast<char*>(raw.data()),raw.size());require(size_t(f.gcount())==raw.size(),"source");
        auto host=hetero::discover_host(1);auto profile=resident_host_profile(host,1);
        CodecBytes a(raw.data(),n),b(raw.data()+n,n);
        auto base=encode(argv[1],a,b,false,host,profile);
        for(unsigned i=0;i<3;++i){
            auto x=encode(argv[1],a,b,i%2==0,host,profile);
            auto y=encode(argv[1],a,b,i%2!=0,host,profile);
            for(auto* q:{&x,&y}){same(base.output.key,q->output.key);same(base.output.inter,q->output.inter);}
            auto& old=i%2?x:y;auto& fast=i%2?y:x;
            std::cout<<"round="<<i<<" checked_ns="<<old.ns<<" owner_ns="<<fast.ns<<" checked_raster_ns="<<old.raster_ns<<" owner_raster_ns="<<fast.raster_ns<<" windows="<<fast.windows<<" numeric="<<fast.numeric<<" commits="<<fast.commits<<'\n';
        }
        for(unsigned group:{2u,4u}){
            auto old=encode(argv[1],a,b,false,host,profile,group);
            auto fast=encode(argv[1],a,b,true,host,profile,group);
            for(auto* q:{&old,&fast}){same(base.output.key,q->output.key);same(base.output.inter,q->output.inter);}
            require(old.batches==fast.batches&&old.blocks==fast.blocks&&old.windows==fast.windows,"same grouped work");
            std::cout<<"group="<<group<<" checked_ns="<<old.ns<<" owner_ns="<<fast.ns<<" batches="<<fast.batches<<" blocks="<<fast.blocks<<" windows="<<fast.windows<<" numeric="<<fast.numeric<<" commits="<<fast.commits<<'\n';
        }
        std::cout<<"PASS exact actual CPU raster and ordered RD, including grouped native inverse; no CUDA\n";
    }catch(const std::exception& e){std::cerr<<e.what()<<'\n';return 1;}
}
