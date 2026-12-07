#include "gav1/key_encoder.hpp"
#include <fstream>
#include <iostream>
#include <iterator>
#include <stdexcept>
#include <string>
#include <chrono>
using Bytes=std::vector<uint8_t>;
void put(Bytes& b,uint64_t v,unsigned n){for(unsigned i=0;i<n;i++)b.push_back((v>>(8*i))&255);}
void write(const std::string& p,const Bytes& b){std::ofstream f(p,std::ios::binary);f.write(reinterpret_cast<const char*>(b.data()),b.size());if(!f)throw std::runtime_error("write");}
int main(int argc,char** argv){
    try{
        if(argc!=6)throw std::runtime_error("usage: key_real algorithm.so source.yuv width height output_prefix");
        unsigned w=std::stoul(argv[3]),h=std::stoul(argv[4]);std::ifstream in(argv[2],std::ios::binary);
        if(!in)throw std::runtime_error("source");Bytes raw(w*h*3/2);in.read(reinterpret_cast<char*>(raw.data()),raw.size());if(size_t(in.gcount())!=raw.size())throw std::runtime_error("input frame");
        auto start=std::chrono::steady_clock::now();auto r=gav1::encode_key(w,h,raw,argv[1]);auto ns=std::chrono::duration_cast<std::chrono::nanoseconds>(std::chrono::steady_clock::now()-start).count();
        Bytes ivf{'D','K','I','F'};put(ivf,0,2);put(ivf,32,2);ivf.insert(ivf.end(),{'A','V','0','1'});put(ivf,w,2);put(ivf,h,2);put(ivf,30,4);put(ivf,1,4);put(ivf,1,4);put(ivf,0,4);put(ivf,r.packet.size(),4);put(ivf,0,8);ivf.insert(ivf.end(),r.packet.begin(),r.packet.end());
        std::string p=argv[5];write(p+".ivf",ivf);write(p+".yuv",r.visible_recon);write(p+".tile",r.tile);write(p+".ledger",r.canonical);write(p+".proposals",r.proposals);
        std::cout<<"{\"sb\":"<<r.sb<<",\"candidates\":"<<r.candidates<<",\"ac\":"<<r.ac<<",\"wall_ns\":"<<ns<<",\"packet_bytes\":"<<r.packet.size()<<"}\n";
    }catch(const std::exception& e){std::cerr<<e.what()<<"\n";return 1;}
}
