#include "gav1/key_encoder.hpp"
#include <fstream>
#include <iostream>
#include <stdexcept>
#include <chrono>
using Bytes=std::vector<uint8_t>;
void put(Bytes& b,uint64_t v,unsigned n){for(unsigned i=0;i<n;i++)b.push_back((v>>(8*i))&255);}
void write(const std::string& p,const Bytes& b){std::ofstream f(p,std::ios::binary);f.write(reinterpret_cast<const char*>(b.data()),b.size());if(!f)throw std::runtime_error("write");}
int main(int argc,char** argv){
    try{
        if(argc!=6&&argc!=7&&argc!=8)throw std::runtime_error("usage: inter_real algorithm.so source.yuv width height output_prefix [serial [cubin]]");
        unsigned w=std::stoul(argv[3]),h=std::stoul(argv[4]);if(!((w==640&&h==384)||(w==1920&&h==1080)))throw std::runtime_error("geometry");
        std::ifstream in(argv[2],std::ios::binary);Bytes a(w*h*3/2),b(a.size());in.read(reinterpret_cast<char*>(a.data()),a.size());if(size_t(in.gcount())!=a.size())throw std::runtime_error("key input");in.read(reinterpret_cast<char*>(b.data()),b.size());if(size_t(in.gcount())!=b.size())throw std::runtime_error("inter input");
        auto start=std::chrono::steady_clock::now();auto key=gav1::encode_key(w,h,a,argv[1]);gav1::L2ProbeReport probe{};if(argc>=7&&std::string(argv[6])!="serial")throw std::runtime_error("explicit serial mode required");auto p=argc==8?gav1::encode_global_p_l2_probe(w,h,b,key.visible_recon,argv[1],argv[7],probe):gav1::encode_global_p(w,h,b,key.visible_recon,argv[1],true,argc==6);
        auto ns=std::chrono::duration_cast<std::chrono::nanoseconds>(std::chrono::steady_clock::now()-start).count();
        Bytes ivf{'D','K','I','F'};put(ivf,0,2);put(ivf,32,2);ivf.insert(ivf.end(),{'A','V','0','1'});put(ivf,w,2);put(ivf,h,2);put(ivf,30,4);put(ivf,1,4);put(ivf,2,4);put(ivf,0,4);
        for(auto* z:{&key,&p}){put(ivf,z->packet.size(),4);put(ivf,z==&key?0:1,8);ivf.insert(ivf.end(),z->packet.begin(),z->packet.end());}
        Bytes recon=key.visible_recon;recon.insert(recon.end(),p.visible_recon.begin(),p.visible_recon.end());std::string prefix=argv[5];
        write(prefix+".ivf",ivf);write(prefix+".yuv",recon);write(prefix+".tile",p.tile);write(prefix+".ledger",p.canonical);write(prefix+".proposals",p.proposals);
        std::cout<<"{\"sb\":"<<p.sb<<",\"candidates\":"<<p.candidates<<",\"ac\":"<<p.ac<<",\"wall_ns\":"<<ns<<",\"prepared\":"<<p.prepared<<",\"conditional\":"<<p.conditional<<",\"reused\":"<<p.reused<<",\"runtime_jobs\":"<<p.runtime_jobs<<",\"runtime_peak\":"<<p.runtime_peak<<",\"runtime_bytes\":"<<p.runtime_bytes<<",\"registered_bytes\":"<<p.registered_bytes<<",\"peak_payload\":"<<p.peak_payload<<",\"gpu_groups\":"<<probe.groups<<",\"gpu_candidates\":"<<probe.candidates<<",\"h2d\":"<<probe.h2d<<",\"d2h\":"<<probe.d2h<<",\"device_bytes\":"<<probe.device_bytes<<",\"pinned_bytes\":"<<probe.pinned_bytes<<",\"scratch\":"<<probe.scratch<<",\"context_destroyed\":"<<(probe.context_destroyed?"true":"false")<<"}\n";
    }catch(const std::exception& e){std::cerr<<e.what()<<"\n";return 1;}
}
