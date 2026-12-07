#include "gav1/key_encoder.hpp"
#include <fstream>
#include <iostream>
#include <stdexcept>
#include <string>
using Bytes=std::vector<uint8_t>;
void need(bool x,const char* why){if(!x)throw std::runtime_error(why);}
void put(Bytes& b,uint64_t v,unsigned n){for(unsigned i=0;i<n;i++)b.push_back((v>>(8*i))&255);}
void write(const std::string& p,const Bytes& b){std::ofstream f(p,std::ios::binary);f.write(reinterpret_cast<const char*>(b.data()),b.size());need(bool(f),"write");}
void cat(Bytes& a,const Bytes& b){a.insert(a.end(),b.begin(),b.end());}
int main(int argc,char** argv){try{
    need(argc==7||argc==8,"usage: l2_retained_real alg input width height frames prefix [cubin]");
    unsigned w=std::stoul(argv[3]),h=std::stoul(argv[4]),frames=std::stoul(argv[5]);
    need((w==640&&h==384&&frames==2)||(w==1920&&h==1080&&frames==3),"scope");
    std::ifstream f(argv[2],std::ios::binary);Bytes src(w*h*3/2),ref;
    Bytes ivf{'D','K','I','F'},recon;put(ivf,0,2);put(ivf,32,2);ivf.insert(ivf.end(),{'A','V','0','1'});
    put(ivf,w,2);put(ivf,h,2);put(ivf,30,4);put(ivf,1,4);put(ivf,frames,4);put(ivf,0,4);
    uint64_t total_gathered=0,total_committed=0,total_pressure=0;
    for(unsigned i=0;i<frames;i++){
        f.read(reinterpret_cast<char*>(src.data()),src.size());need(size_t(f.gcount())==src.size(),"source frame");
        gav1::L2RetainReport r{};
        // Explicit reference publication only after previous frame returned
        // successful complete output and any CUDA context retired.
        auto z=i==0?gav1::encode_key(w,h,src,argv[1]):argc==8?
            gav1::encode_global_p_l2_retained(w,h,src,ref,argv[1],argv[7],r):
            gav1::encode_global_p(w,h,src,ref,argv[1],true,false);
        if(i&&argc==8)need(r.context_destroyed,"reference publication before device teardown");
        std::string p=std::string(argv[6])+"-f"+std::to_string(i);
        if(i)write(p+".ref",ref);
        put(ivf,z.packet.size(),4);put(ivf,i,8);cat(ivf,z.packet);
        write(p+".tile",z.tile);write(p+".ledger",z.canonical);write(p+".proposals",z.proposals);
        write(p+".yuv",z.visible_recon);cat(recon,z.visible_recon);ref=std::move(z.visible_recon);
        total_gathered+=r.gathered;total_committed+=r.committed;total_pressure+=r.pressure;
        std::cout<<"{\"frame\":"<<i<<",\"reference_version\":"<<(i?i:0)<<",\"published_version\":"<<i+1
            <<",\"candidates\":"<<z.candidates<<",\"ac\":"<<z.ac<<",\"groups\":"<<r.groups<<",\"gpu_candidates\":"<<r.candidates
            <<",\"gathered\":"<<r.gathered<<",\"committed\":"<<r.committed<<",\"gather_bytes\":"<<r.gather_bytes
            <<",\"pressure\":"<<r.pressure<<",\"bad_select\":"<<r.bad_select<<",\"live_close\":"<<r.live_close
            <<",\"frame_h2d\":"<<r.frame_h2d<<",\"summary_d2h\":"<<r.summary_d2h<<",\"h2d\":"<<r.h2d<<",\"d2h\":"<<r.d2h
            <<",\"device_bytes\":"<<r.device_bytes<<",\"pinned_bytes\":"<<r.pinned_bytes<<",\"scratch\":"<<r.scratch
            <<",\"peak_reserved\":"<<r.peak_reserved<<",\"context_destroyed\":"<<(r.context_destroyed?"true":"false")<<"}\n";
    }
    write(std::string(argv[6])+".ivf",ivf);write(std::string(argv[6])+".yuv",recon);
    std::cout<<"{\"total_gathered\":"<<total_gathered<<",\"total_committed\":"<<total_committed<<",\"total_pressure\":"<<total_pressure<<"}\n";
}catch(const std::exception& e){std::cerr<<e.what()<<"\n";return 1;}}
