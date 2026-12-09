#include "gav1/inter_semantic.hpp"
#include <algorithm>
#include <set>
#include <fstream>
#include <iostream>
#include <stdexcept>
#include <chrono>
#include <thread>
using Bytes=std::vector<uint8_t>;
void put(Bytes& b,uint64_t v,unsigned n){for(unsigned i=0;i<n;i++)b.push_back((v>>(8*i))&255);}
void write(const std::string& p,const Bytes& b){std::ofstream f(p,std::ios::binary);f.write(reinterpret_cast<const char*>(b.data()),b.size());if(!f)throw std::runtime_error("write");}
int main(int argc,char** argv){
    try{
        if(argc!=6&&argc!=7)throw std::runtime_error("usage: inter_real algorithm.so source.yuv width height output_prefix");
        unsigned w=std::stoul(argv[3]),h=std::stoul(argv[4]);if(!((w==640&&h==384)||(w==1920&&h==1080)))throw std::runtime_error("geometry");
        std::ifstream in(argv[2],std::ios::binary);Bytes a(w*h*3/2),b(a.size());in.read(reinterpret_cast<char*>(a.data()),a.size());if(size_t(in.gcount())!=a.size())throw std::runtime_error("key input");in.read(reinterpret_cast<char*>(b.data()),b.size());if(size_t(in.gcount())!=b.size())throw std::runtime_error("inter input");
        if(argc==7){
            if(std::string(argv[6])!="misuse")throw std::runtime_error("mode");
            auto key=gav1::encode_key(w,h,a,argv[1]);unsigned rejected=0;
            auto fails=[&](const gav1::InterFrontierRunner& runner){
                try{(void)gav1::encode_global_p_declared(w,h,b,key.visible_recon,argv[1],runner);}
                catch(const std::runtime_error&){++rejected;return;}
                throw std::runtime_error("unsafe runner accepted");
            };
            fails([](const auto&){});
            fails([](const auto& f){f.tasks[1].run();});
            fails([](const auto& f){f.tasks[0].run();try{f.tasks[0].run();}catch(const std::runtime_error&){};for(size_t i=1;i<f.tasks.size();++i){try{f.tasks[i].run();}catch(const std::runtime_error&){}}});
            fails([](const auto& f){bool rejected=false;std::thread other([&]{try{f.tasks[0].run();}catch(const std::runtime_error&){rejected=true;}});other.join();if(!rejected)throw std::logic_error("foreign callback accepted");});
            std::function<void()> escaped;
            fails([&](const auto& f){escaped=f.tasks[0].run;throw std::runtime_error("runner abort");});
            try{escaped();}catch(const std::runtime_error&){++rejected;}
            if(rejected!=6)throw std::runtime_error("misuse witness");
            std::cout<<"{\"misuse_rejected\":"<<rejected<<",\"exact\":true}\n";return 0;
        }
        auto start=std::chrono::steady_clock::now();
        size_t windows=0,tasks=0,edges=0,mandatory=0,next=1,finals=0;hetero::Id frame=1;
        auto runner=[&](const gav1::InterFrontier& f){
            auto g=gav1::declare_inter_frontier(frame,f);
            if(!g.graph||f.tasks.front().ordinal!=next||g.graph->nodes.size()!=f.tasks.size())throw std::runtime_error("declared frontier");
            std::set<hetero::Id> done;
            // Reverse-ready choice proves numerical publication and raster
            // dependency, not dependence on input declaration ordering.
            while(done.size()<f.tasks.size()){
                const gav1::InterStageTask* chosen=nullptr;
                for(auto& t:f.tasks){
                    if(done.contains(t.id))continue;
                    bool ready=true;for(auto& e:g.graph->edges)if(e.to==t.id&&!done.contains(e.from))ready=false;
                    if(ready&&(!chosen||t.id>chosen->id))chosen=&t;
                }
                if(!chosen)throw std::runtime_error("precedence");
                chosen->run();done.insert(chosen->id);
                if(chosen->stage==gav1::InterStage::numeric)mandatory+=chosen->items;
            }
            if(f.finalization)++finals;else next+=done.size()/(frame==1?1:2);
            ++windows;tasks+=done.size();edges+=g.graph->edges.size();
        };
        auto key=gav1::encode_key_declared(w,h,a,argv[1],runner);
        if(next!=key.sb+1||finals!=1)throw std::runtime_error("key closure");
        frame=2;next=1;
        auto p=gav1::encode_global_p_declared(w,h,b,key.visible_recon,argv[1],runner);
        if(next!=p.sb+1||finals!=2||tasks!=key.sb+2*p.sb+8||mandatory!=p.prepared||
            p.declared_created!=p.sb||p.declared_retired!=p.sb||p.declared_peak_live!=4||p.declared_peak_payload>4*512*1024)
            throw std::runtime_error("semantic actual counts");
        std::cout<<"{\"windows\":"<<windows<<",\"semantic_tasks\":"<<tasks<<",\"semantic_edges\":"<<edges
                 <<",\"mandatory_items\":"<<mandatory<<",\"finalizations\":"<<finals
                 <<",\"payload_created\":"<<p.declared_created<<",\"payload_retired\":"<<p.declared_retired
                 <<",\"payload_peak_live\":"<<p.declared_peak_live<<",\"payload_peak_bytes\":"<<p.declared_peak_payload
                 <<",\"actual_cpu\":true}\n";
        write(std::string(argv[5])+"-key.ledger",key.canonical);write(std::string(argv[5])+"-key.proposals",key.proposals);write(std::string(argv[5])+"-key.tile",key.tile);
        auto ns=std::chrono::duration_cast<std::chrono::nanoseconds>(std::chrono::steady_clock::now()-start).count();
        Bytes ivf{'D','K','I','F'};put(ivf,0,2);put(ivf,32,2);ivf.insert(ivf.end(),{'A','V','0','1'});put(ivf,w,2);put(ivf,h,2);put(ivf,30,4);put(ivf,1,4);put(ivf,2,4);put(ivf,0,4);
        for(auto* z:{&key,&p}){put(ivf,z->packet.size(),4);put(ivf,z==&key?0:1,8);ivf.insert(ivf.end(),z->packet.begin(),z->packet.end());}
        Bytes recon=key.visible_recon;recon.insert(recon.end(),p.visible_recon.begin(),p.visible_recon.end());std::string prefix=argv[5];
        write(prefix+".ivf",ivf);write(prefix+".yuv",recon);write(prefix+".tile",p.tile);write(prefix+".ledger",p.canonical);write(prefix+".proposals",p.proposals);
        std::cout<<"{\"sb\":"<<p.sb<<",\"candidates\":"<<p.candidates<<",\"ac\":"<<p.ac<<",\"wall_ns\":"<<ns<<",\"prepared\":"<<p.prepared<<",\"conditional\":"<<p.conditional<<",\"reused\":"<<p.reused<<",\"runtime_jobs\":"<<p.runtime_jobs<<",\"runtime_peak\":"<<p.runtime_peak<<",\"runtime_bytes\":"<<p.runtime_bytes<<",\"registered_bytes\":"<<p.registered_bytes<<",\"peak_payload\":"<<p.peak_payload<<"}\n";
    }catch(const std::exception& e){std::cerr<<e.what()<<"\n";return 1;}
}
