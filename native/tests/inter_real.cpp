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
        if(argc==9&&(std::string(argv[6])=="chain"||std::string(argv[6])=="motionchain")){
            bool motion=std::string(argv[6])=="motionchain";
            unsigned w=std::stoul(argv[3]),h=std::stoul(argv[4]),count=std::stoul(argv[7]),gop=std::stoul(argv[8]);
            if(!((w==640&&h==384)||(w==1920&&h==1080))||count<2||count>8||gop<2||gop>6)throw std::runtime_error("chain shape");
            std::ifstream in(argv[2],std::ios::binary);Bytes input(w*h*3/2),reference,records,ivf{'D','K','I','F'},recon;
            put(ivf,0,2);put(ivf,32,2);ivf.insert(ivf.end(),{'A','V','0','1'});put(ivf,w,2);put(ivf,h,2);put(ivf,30,4);put(ivf,1,4);put(ivf,count,4);put(ivf,0,4);
            for(unsigned i=0;i<count;i++){
                in.read(reinterpret_cast<char*>(input.data()),input.size());if(size_t(in.gcount())!=input.size())throw std::runtime_error("chain input");
                auto z=i%gop==0?gav1::encode_key(w,h,input,argv[1],false,true):
                    motion?gav1::encode_motion_p(w,h,input,reference,argv[1],true):
                    gav1::encode_global_p(w,h,input,reference,argv[1],false,false);
                if(motion&&i%gop!=0){
                    records.insert(records.end(),z.motion.begin(),z.motion.end());
                    std::cout<<"frame="<<i<<" motion_selected="<<z.motion_selected<<" search_candidates="<<z.motion_tested<<" sb="<<z.sb<<"\n";
                }
                put(ivf,z.packet.size(),4);put(ivf,i,8);ivf.insert(ivf.end(),z.packet.begin(),z.packet.end());
                reference=std::move(z.visible_recon);recon.insert(recon.end(),reference.begin(),reference.end());
            }
            write(std::string(argv[5])+".ivf",ivf);write(std::string(argv[5])+".yuv",recon);
            if(motion)write(std::string(argv[5])+".motion",records);
            std::cout<<"serial chain "<<count<<" frames gop "<<gop<<" PASS\n";return 0;
        }
        if(argc!=6&&argc!=7)throw std::runtime_error("usage: inter_real algorithm.so source.yuv width height output_prefix [serial]");
        unsigned w=std::stoul(argv[3]),h=std::stoul(argv[4]);if(!((w==640&&h==384)||(w==1920&&h==1080)))throw std::runtime_error("geometry");
        std::ifstream in(argv[2],std::ios::binary);Bytes a(w*h*3/2),b(a.size());in.read(reinterpret_cast<char*>(a.data()),a.size());if(size_t(in.gcount())!=a.size())throw std::runtime_error("key input");in.read(reinterpret_cast<char*>(b.data()),b.size());if(size_t(in.gcount())!=b.size())throw std::runtime_error("inter input");
        auto start=std::chrono::steady_clock::now();auto key=gav1::encode_key(w,h,a,argv[1]);auto p=gav1::encode_global_p(w,h,b,key.visible_recon,argv[1],true,argc==6);
        auto ns=std::chrono::duration_cast<std::chrono::nanoseconds>(std::chrono::steady_clock::now()-start).count();
        Bytes ivf{'D','K','I','F'};put(ivf,0,2);put(ivf,32,2);ivf.insert(ivf.end(),{'A','V','0','1'});put(ivf,w,2);put(ivf,h,2);put(ivf,30,4);put(ivf,1,4);put(ivf,2,4);put(ivf,0,4);
        for(auto* z:{&key,&p}){put(ivf,z->packet.size(),4);put(ivf,z==&key?0:1,8);ivf.insert(ivf.end(),z->packet.begin(),z->packet.end());}
        Bytes recon=key.visible_recon;recon.insert(recon.end(),p.visible_recon.begin(),p.visible_recon.end());std::string prefix=argv[5];
        write(prefix+".ivf",ivf);write(prefix+".yuv",recon);write(prefix+".tile",p.tile);write(prefix+".ledger",p.canonical);write(prefix+".proposals",p.proposals);
        std::cout<<"{\"sb\":"<<p.sb<<",\"candidates\":"<<p.candidates<<",\"ac\":"<<p.ac<<",\"wall_ns\":"<<ns<<",\"prepared\":"<<p.prepared<<",\"conditional\":"<<p.conditional<<",\"reused\":"<<p.reused<<",\"runtime_jobs\":"<<p.runtime_jobs<<",\"runtime_peak\":"<<p.runtime_peak<<",\"runtime_bytes\":"<<p.runtime_bytes<<",\"registered_bytes\":"<<p.registered_bytes<<",\"peak_payload\":"<<p.peak_payload<<"}\n";
    }catch(const std::exception& e){std::cerr<<e.what()<<"\n";return 1;}
}
