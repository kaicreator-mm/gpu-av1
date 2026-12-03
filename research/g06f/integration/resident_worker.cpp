// One bounded session serving 36 selected inter transforms per actual frame.
// Reuse the accepted F03 implementation, no new CUDA context/stream scheduler.
#define main f03_benchmark_main
#include "../f03/session.cpp"
#undef main
#include <array>

namespace {
constexpr unsigned kBlocks=36;
constexpr std::uint32_t kClose=0xffffffffu;
void read_exact(void* p, std::size_t n) {
    std::cin.read(reinterpret_cast<char*>(p),static_cast<std::streamsize>(n));
    if(!std::cin) throw std::runtime_error("truncated command or descriptor");
}
void write_exact(const void* p,std::size_t n) {
    std::cout.write(reinterpret_cast<const char*>(p),static_cast<std::streamsize>(n));
    std::cout.flush();
    if(!std::cout) throw std::runtime_error("short result write");
}
void validate(const std::vector<std::int32_t>& in,unsigned frame) {
    for(unsigned i=0;i<kBlocks;++i) {
        const auto* a=in.data()+i*kInputInts;
        const int n=i%3==0?64:32;
        if(a[0]!=n||a[1]!=128||a[2]!=static_cast<int>(frame*kBlocks+i)
           ||a[3]<-1023||a[3]>1023)
            throw std::runtime_error("invalid inter descriptor identity or DC");
        for(unsigned j=1;j<1024;++j)
            if(a[3+j]!=0) throw std::runtime_error("AC inter outside profile");
        for(int j=0;j<4096;++j)
            if(a[1027+j]<0||a[1027+j]>255||(j>=n*n&&a[1027+j]!=0))
                throw std::runtime_error("invalid prediction or padding");
    }
}
}
int main(int argc,char** argv) {
    try {
        if(argc!=2) throw std::runtime_error("usage: resident_worker inverse.cubin");
        std::ios::sync_with_stdio(false);
        const auto cubin=read_bytes(argv[1]);
        CodecSession session(cubin,kBlocks,0,1);
        const auto opened=session.stats();
        std::cerr<<"{\"kind\":\"open\",\"ms\":"<<opened.open_ms
                 <<",\"device_bytes\":"<<opened.device_bytes
                 <<",\"pinned_bytes\":"<<opened.pinned_bytes
                 <<",\"scratch_bound_bytes\":"<<opened.scratch_bound_bytes<<"}\n";
        std::vector<std::int32_t> in(kBlocks*kInputInts),out(kBlocks*kOutputInts);
        unsigned batch=0,last_frame=0;
        try {
            for(;;) {
                std::uint32_t frame=0;read_exact(&frame,sizeof(frame));
                if(frame==kClose) break;
                if(frame<1||frame>3||frame<=last_frame||batch>=3)
                    throw std::runtime_error("frame order or batch count outside profile");
                read_exact(in.data(),in.size()*sizeof(std::int32_t));
                validate(in,frame);
                FrameMetrics m{};
                auto ticket=session.submit(batch,1,in.data(),in.size(),m);
                session.wait(ticket,1,out.data(),out.size(),m);
                for(unsigned i=0;i<kBlocks;++i) {
                    const auto* o=out.data()+i*kOutputInts;
                    if(o[0]!=static_cast<int>(frame*kBlocks+i)||o[1]!=0)
                        throw std::runtime_error("inverse status or identity failure");
                }
                write_exact(out.data(),out.size()*sizeof(std::int32_t));
                std::cerr<<"{\"kind\":\"batch\",\"frame\":"<<frame
                         <<",\"h2d_ms\":"<<m.h2d_ms<<",\"zero_ms\":"<<m.zero_ms
                         <<",\"kernel_ms\":"<<m.kernel_ms<<",\"d2h_ms\":"<<m.d2h_ms
                         <<",\"submit_ms\":"<<m.submit_ms<<",\"wait_ms\":"<<m.wait_ms<<"}\n";
                ++batch;last_frame=frame;
            }
        } catch(...) {
            const auto failed=session.close();
            std::cerr<<"cleanup_errors="<<failed.cleanup_errors<<" quarantined="<<failed.quarantined
                     <<" first_cleanup_error="<<failed.first_cleanup_error<<"\n";
            throw;
        }
        const auto closed=session.close();
        if(closed.cleanup_errors||closed.quarantined)
            throw std::runtime_error("cleanup failure: "+closed.first_cleanup_error);
        std::cerr<<"{\"kind\":\"close\",\"ms\":"<<closed.close_ms
                 <<",\"batches\":"<<batch<<",\"cleanup_errors\":0,\"quarantined\":false}\n";
        return 0;
    } catch(const std::exception& e) {
        std::cerr<<"resident worker failure: "<<e.what()<<"\n";
        return 1;
    }
}
