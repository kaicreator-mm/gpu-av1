#include "gav1/cpu_raster.hpp"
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
        const std::string mode=argc==7?argv[6]:"split";
        const bool fault=mode=="fault",rd_fault=mode=="fault-rd",split=mode!="combined"&&!fault;
        if(mode!="split"&&mode!="combined"&&!fault&&!rd_fault)throw std::runtime_error("mode");
        auto host=hetero::discover_host(1);hetero::HostPolicy policy{};
        policy.reserve_bytes=8ULL*1024*1024*1024;
        policy.ceilings[hetero::Resource::host_bytes]=256ULL*1024*1024;
        policy.ceilings[hetero::Resource::cpu_lanes]=1;
        policy.ceilings[hetero::Resource::task_slots]=policy.ceilings[hetero::Resource::event_slots]=8;
        auto profile=hetero::admit_host(host,policy);
        size_t physical_windows=0,host_windows=0,physical_tasks=0,commits=0,proofs=0,retired=0,peak_resident=0,certificates=0,normative=0,identities=0;
        bool fault_started=false;
        auto start=std::chrono::steady_clock::now();
        size_t windows=0,tasks=0,edges=0,mandatory=0,finals=0,bindings=0;
        gav1::DeclaredGopOutput result;
        try{result=gav1::encode_ip_declared(1,w,h,a,b,argv[1],[&](const hetero::SemanticWindow& window,const gav1::InterFrontier& f,std::span<const hetero::Id> ids){
            auto& graph=window.graph;
            if(window.required_predecessor!=windows||graph.nodes.size()!=f.tasks.size()||ids.size()!=f.tasks.size())throw std::runtime_error("window closure");
            const auto stage=f.tasks.front().stage;
            const bool raster=stage==gav1::InterStage::numeric||stage==gav1::InterStage::intra_rd;
            if(raster){
                const bool inject=fault||(rd_fault&&f.split_rd);
                fault_started=inject;
                auto receipt=gav1::execute_cpu_raster(window,f,ids,host,profile,inject);
                normative+=receipt.normative_commits;
                ++physical_windows;physical_tasks+=receipt.computes;commits+=receipt.ordered_receipts;
                proofs+=receipt.proofs;retired+=receipt.retired_leases;peak_resident=std::max<uint64_t>(peak_resident,receipt.resident_bytes);certificates+=receipt.certificates;identities+=receipt.identity_verified;
                for(auto& t:f.tasks)if(t.stage==gav1::InterStage::numeric)mandatory+=t.items;
            }else{
            ++host_windows;
            std::set<hetero::Id> done;
            while(done.size()<f.tasks.size()){
                size_t chosen=f.tasks.size();
                for(size_t i=0;i<f.tasks.size();++i){
                    auto id=ids[i];if(done.contains(id))continue;
                    bool ready=true;for(auto& e:graph.edges)if(e.to==id&&!done.contains(e.from))ready=false;
                    if(ready&&(chosen==f.tasks.size()||id>ids[chosen]))chosen=i;
                }
                if(chosen==f.tasks.size())throw std::runtime_error("precedence");
                f.tasks[chosen].run();done.insert(ids[chosen]);
                if(f.tasks[chosen].stage==gav1::InterStage::numeric)mandatory+=f.tasks[chosen].items;
            }
            }
            if(f.finalization)++finals;
            ++windows;tasks+=f.tasks.size();edges+=graph.edges.size();bindings+=graph.versions.size();
        },split);}catch(const std::runtime_error& e){
            if((!fault&&!rd_fault)||!fault_started||std::string(e.what())!=(rd_fault?"actual selected RD pre-commit fault":"actual owner post-compute fault")||
                (rd_fault?physical_windows==0:physical_windows!=0)||normative||!result.key.packet.empty()||!result.inter.packet.empty())throw;
            std::cout<<"{\"post_compute_fault\":true,\"rd_precommit\":"<<(rd_fault?"true":"false")<<",\"no_partial_gop\":true,\"quiescent\":true}\n";return 0;
        }
        if(fault||rd_fault)throw std::runtime_error("fault not injected");
        if(!hetero::swap_quiet(host,hetero::discover_host(2)))throw std::runtime_error("swap changed");
        if(host_windows!=6||physical_windows+host_windows!=windows||proofs!=physical_tasks+commits||certificates||identities!=physical_windows)
            throw std::runtime_error("physical scope counts");
        auto& key=result.key;auto& p=result.inter;
        if(finals!=2||result.published_frames!=2||result.reference_imports!=1||
            result.generations!=windows||tasks!=key.sb+2*p.sb+10||mandatory!=p.prepared||
            p.declared_created!=p.sb||p.declared_retired!=p.sb||!p.declared_peak_live||p.declared_peak_live>(split?2u:4u)||p.declared_peak_payload>(split?2u:4u)*512*1024||
            normative!=(split?p.sb:0))
            throw std::runtime_error("semantic actual counts");
        std::cout<<"{\"windows\":"<<windows<<",\"semantic_tasks\":"<<tasks<<",\"semantic_edges\":"<<edges
                 <<",\"mandatory_items\":"<<mandatory<<",\"finalizations\":"<<finals
                 <<",\"payload_created\":"<<p.declared_created<<",\"payload_retired\":"<<p.declared_retired
                 <<",\"payload_peak_live\":"<<p.declared_peak_live<<",\"payload_peak_bytes\":"<<p.declared_peak_payload
                 <<",\"binding_records\":"<<bindings<<",\"tracked_objects\":"<<result.tracked_objects
                 <<",\"published_frames\":"<<result.published_frames<<",\"reference_imports\":"<<result.reference_imports
                 <<",\"physical_windows\":"<<physical_windows<<",\"host_windows\":"<<host_windows
                 <<",\"physical_tasks\":"<<physical_tasks<<",\"ordered_receipts\":"<<commits<<",\"physical_proofs\":"<<proofs
                 <<",\"normative_rd_commits\":"<<normative<<",\"split_rd\":"<<(split?"true":"false")
                 <<",\"retired_leases\":"<<retired<<",\"peak_resident_bytes\":"<<peak_resident<<",\"certificates\":"<<certificates<<",\"verified_no_change_windows\":"<<identities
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
