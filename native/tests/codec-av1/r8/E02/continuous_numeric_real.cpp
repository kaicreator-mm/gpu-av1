#include "continuous_numeric.hpp"
#include <fstream>
#include <iostream>
#include <chrono>
#include <dlfcn.h>
using namespace gav1;
using namespace gav1::cli;
int main(int argc,char** argv){
    try{
        require(argc==3,"algorithm input");
        constexpr unsigned w=1920,h=1080,count=6;
        constexpr size_t n=size_t(w)*h*3/2;
        std::ifstream f(argv[2],std::ios::binary);
        std::vector<std::vector<uint8_t>> frames(count,std::vector<uint8_t>(n));
        for(auto& a:frames){f.read(reinterpret_cast<char*>(a.data()),n);require(size_t(f.gcount())==n,"source");}
        std::vector<KeyOutput> expected;expected.reserve(count);
        for(unsigned i=0;i<count;++i)expected.push_back(i?encode_global_p(w,h,frames[i],expected.back().visible_recon,argv[1],true,false):encode_key(w,h,frames[i],argv[1],true,true));
        auto close=[](void* p){if(p)dlclose(p);};
        std::unique_ptr<void,decltype(close)> lib(dlopen(argv[1],RTLD_NOW|RTLD_LOCAL),close);
        require(bool(lib),"native inverse library");
        using Inverse=int(*)(const int*,int*,unsigned,int);
        auto inverse=reinterpret_cast<Inverse>(dlsym(lib.get(),"inverse_native_on_cpu"));
        require(inverse!=nullptr,"native inverse symbol");
        uint64_t batches=0,blocks=0;
        InverseBatchExecutor batch=[&](std::span<const int> in,std::span<int> out,unsigned nr,std::span<const InverseRegion> regions){
            require(nr&&nr<=inverse_group_limit&&regions.size()==nr&&in.size()==nr*inverse_input_ints&&out.size()==nr*inverse_output_ints,"group extent");
            for(unsigned i=0;i<nr;++i)require(inverse(in.data()+i*inverse_input_ints,out.data()+i*inverse_output_ints,1,sched_getcpu())==0,"native inverse");
            ++batches;blocks+=nr;
        };
        auto read=[&](unsigned i){return frames.at(i);};
        auto sink=[&](unsigned i,const KeyOutput& x){
            auto& e=expected.at(i);require(x.packet==e.packet&&x.visible_recon==e.visible_recon&&x.proposals==e.proposals&&x.canonical==e.canonical&&x.tile==e.tile,"continuous exact output");
        };
        auto r=continuous_reference_gop(w,h,count,argv[1],read,sink,batch,4);
        std::cout<<"observed frames="<<r.frames<<" references="<<r.references<<" commits="<<r.commits<<" numeric_groups="<<r.numeric_groups<<" batches="<<batches<<" blocks="<<blocks<<std::endl;
        require(r.frames==count&&r.references==count-1&&r.commits==510*(count-1)&&r.numeric_groups==128*(count-1)&&batches>0&&batches<=r.numeric_groups&&blocks>0,"continuous grouped retirement");
        // Fail-closed on absent context, before source or provider creation.
        auto host=hetero::discover_host(1);auto profile=resident_host_profile(host,1);
        bool refused=false;
        try{continuous_numeric_gop(w,h,count,argv[1],"unused",host,profile,{},read,sink);}
        catch(const std::runtime_error&){refused=true;}
        require(refused,"unadmitted physical refusal");
        unsigned reads=0,outputs=0;bool failed=false;
        try{continuous_reference_gop(w,h,count,argv[1],[&](unsigned i){++reads;return read(i);},
            [&](unsigned i,const KeyOutput&){++outputs;if(i==1)throw std::runtime_error("sink fault");});}
        catch(const std::runtime_error&){failed=true;}
        require(failed&&reads==2&&outputs==2,"no subsequent reference after failed output");
        using Clock=std::chrono::steady_clock;
        struct Sample {uint64_t ns{},trace{},calls{},blocks{};};
        auto measure=[&](bool detail){
            Sample x;auto before_calls=batches,before_blocks=blocks;auto start=Clock::now();
            auto receipt=continuous_reference_gop(w,h,count,argv[1],read,[&](unsigned i,const KeyOutput& out){
                const auto& e=expected.at(i);
                require(out.packet==e.packet&&out.visible_recon==e.visible_recon&&out.tile==e.tile,"lean exact normative output");
                require(out.candidates==e.candidates&&out.ac==e.ac&&out.sb==e.sb,"lean actual work");
                x.trace+=out.canonical.size()+out.proposals.size();
                if(detail)require(out.canonical==e.canonical&&out.proposals==e.proposals,"detailed trace exact");
                else require(out.canonical.empty()&&out.proposals.empty(),"lean trace absent");
            },batch,4,{},{},{},detail);
            x.ns=std::chrono::duration_cast<std::chrono::nanoseconds>(Clock::now()-start).count();
            x.calls=batches-before_calls;x.blocks=blocks-before_blocks;
            require(receipt.frames==r.frames&&receipt.references==r.references&&receipt.commits==r.commits&&receipt.windows==r.windows&&receipt.numeric_groups==r.numeric_groups,"lean same retirement");
            return x;
        };
        std::array<uint64_t,3> full{},lean{};
        for(unsigned i=0;i<3;++i){
            auto a=measure(i%2==0),b=measure(i%2!=0);
            auto f=i%2?b:a,l=i%2?a:b;
            require(f.trace>0&&!l.trace&&f.calls==l.calls&&f.blocks==l.blocks&&f.calls==635&&f.blocks==58149,"same actual grouped work");
            full[i]=f.ns;lean[i]=l.ns;
            std::cout<<"round="<<i<<" full_ns="<<f.ns<<" lean_ns="<<l.ns<<" trace_bytes="<<f.trace<<" calls="<<l.calls<<" blocks="<<l.blocks<<std::endl;
        }
        std::sort(full.begin(),full.end());std::sort(lean.begin(),lean.end());
        std::cout<<"median_full_ns="<<full[1]<<" median_lean_ns="<<lean[1]<<std::endl;
        std::cout<<"PASS actual grouped continuous reference frames="<<r.frames<<" references="<<r.references<<" commits="<<r.commits<<" batches="<<635<<" blocks="<<58149<<" windows="<<r.windows<<"\n";
    }catch(const std::exception& e){std::cerr<<e.what()<<'\n';return 1;}
}
