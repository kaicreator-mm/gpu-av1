#include "hetero/cuda_driver.hpp"
#include <algorithm>
#include <chrono>
#include <cstring>
#include <fstream>
#include <iostream>
#include <stdexcept>
#include <string>
#include <vector>
using namespace hetero;
using V=CudaDriver::V;using D=CudaDriver::D;using Clock=std::chrono::steady_clock;
void ck(int r){if(r)throw std::runtime_error("CUDA error "+std::to_string(r));}
void need(bool b,const char*m){if(!b)throw std::runtime_error(m);}
uint64_t ns(Clock::time_point t){return std::chrono::duration_cast<std::chrono::nanoseconds>(Clock::now()-t).count();}
int main(int argc,char**argv){try{
    need(argc==4,"dma_envelope input bytes h2d|d2h");
    constexpr size_t F=608*1080*3/2,CHUNKS=8,REPEATS=8;
    size_t size=std::stoul(argv[2]);need(size==65536||size==F||size==4*F,"copy size");
    std::string direction=argv[3];need(direction=="h2d"||direction=="d2h","direction");
    std::ifstream f(argv[1],std::ios::binary|std::ios::ate);need(bool(f),"input");auto n=f.tellg();need(n>=std::streamoff(size),"input extent");
    std::vector<unsigned char> raw(static_cast<size_t>(n));f.seekg(0);f.read(reinterpret_cast<char*>(raw.data()),n);need(bool(f),"read");
    auto total=size*CHUNKS;CudaDriver a;ck(a.init(0));int dev;ck(a.dev(&dev,0));V ctx{};ck(a.ctx_create(&ctx,0,dev));
    V in{},out{},stream{},start{},end{};D device{};
    try{
        ck(a.pin(&in,total,0));ck(a.pin(&out,total,0));ck(a.alloc(&device,total));
        ck(a.stream_create(&stream,1));ck(a.event_create(&start,0));ck(a.event_create(&end,0));
        int(*sync)(V){};a.bind(sync,"cuEventSynchronize");
        std::vector<uint64_t> elapsed,wall;
        for(size_t r=0;r<=REPEATS;++r){
            // Different real byte ranges per repetition; validate the entire
            // transferred extent, not just a sentinel. CPU prep/readback
            // verification are outside the measured stream interval.
            for(size_t i=0;i<CHUNKS;++i){
                auto off=((r+i)*F)%(raw.size()-size+1);
                std::memcpy(static_cast<char*>(in)+i*size,raw.data()+off,size);
            }
            std::memset(out,0,total);
            if(direction=="d2h"){ck(a.h2d(device,in,total,stream));ck(a.ctx_sync());}
            auto t=Clock::now();ck(a.record(start,stream));
            for(size_t i=0;i<CHUNKS;++i){
                if(direction=="h2d")ck(a.h2d(device+i*size,static_cast<char*>(in)+i*size,size,stream));
                else ck(a.d2h(static_cast<char*>(out)+i*size,device+i*size,size,stream));
            }
            ck(a.record(end,stream));ck(sync(end));auto w=ns(t);
            float ms{};ck(a.elapsed(&ms,start,end));need(ms>0,"elapsed");
            if(direction=="h2d"){ck(a.d2h(out,device,total,stream));ck(a.ctx_sync());}
            need(!std::memcmp(in,out,total),"exact transfer mismatch");
            if(r){elapsed.push_back(uint64_t(ms*1000000.0+0.5));wall.push_back(w);}
        }
        ck(a.event_destroy(start));ck(a.event_destroy(end));ck(a.stream_destroy(stream));ck(a.free(device));ck(a.unpin(in));ck(a.unpin(out));ck(a.ctx_destroy(ctx));ctx=nullptr;
        std::cout<<"{\"direction\":\""<<direction<<"\",\"copy_bytes\":"<<size<<",\"copies_per_block\":"<<CHUNKS<<",\"blocks\":"<<REPEATS<<",\"measured_bytes\":"<<total*REPEATS<<",\"device_bytes\":"<<total<<",\"pinned_bytes\":"<<2*total<<",\"exact\":true,\"context_destroyed\":true,\"event_ns\":[";
        for(size_t i=0;i<elapsed.size();++i){if(i)std::cout<<',';std::cout<<elapsed[i];}std::cout<<"],\"wall_ns\":[";
        for(size_t i=0;i<wall.size();++i){if(i)std::cout<<',';std::cout<<wall[i];}std::cout<<"]}\n";
    }catch(...){if(ctx){a.ctx_sync();a.ctx_destroy(ctx);}throw;}
    return 0;
}catch(const std::exception&e){std::cerr<<e.what()<<'\n';return 1;}}
