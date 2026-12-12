#include "gav1/encoder.h"
#include "gav1/executor.hpp"
#include <algorithm>
#include <array>
#include <charconv>
#include <cstdint>
#include <filesystem>
#include <fstream>
#include <iostream>
#include <memory>
#include <stdexcept>
#include <string>
#include <string_view>
#include <vector>
#include <system_error>
#include <unistd.h>
#include <fcntl.h>
#include <sys/syscall.h>
#include <linux/fs.h>
#include <cerrno>
#include <cstdlib>
#include <sched.h>

namespace fs=std::filesystem;
namespace {
void need(bool ok,const char* message){if(!ok)throw std::runtime_error(message);}
void check(gav1_status s,const char* stage){if(s!=GAV1_OK)throw std::runtime_error(std::string(stage)+" status="+std::to_string(s));}
unsigned number(std::string_view s){unsigned x{};auto [p,e]=std::from_chars(s.data(),s.data()+s.size(),x);need(e==std::errc{}&&p==s.data()+s.size(),"integer argument");return x;}
void put(std::ostream& out,uint64_t value,unsigned n){for(unsigned i=0;i<n;++i)out.put(static_cast<char>((value>>(8*i))&255));need(bool(out),"write failed");}
void bytes(std::ostream& out,const uint8_t* p,size_t n){out.write(reinterpret_cast<const char*>(p),static_cast<std::streamsize>(n));need(bool(out),"write failed");}
struct Stage {
    fs::path dir,target;
    explicit Stage(fs::path dest):target(std::move(dest)){
        need(!fs::exists(target)&&!fs::is_symlink(target),"output exists");
        // Private, exclusively created sibling directory, no overwrite.
        auto pattern=(target.parent_path()/".gav1-r7-XXXXXX").string();
        std::vector<char> tmp(pattern.begin(),pattern.end());tmp.push_back(0);
        char* p=mkdtemp(tmp.data());need(p!=nullptr,"staging create failed");dir=p;
    }
    ~Stage(){std::error_code ec;if(!dir.empty())fs::remove_all(dir,ec);}
    void publish(){
        // Atomically publish both IVF and reconstruction witness, no replace.
        if(syscall(SYS_renameat2,AT_FDCWD,dir.c_str(),AT_FDCWD,target.c_str(),RENAME_NOREPLACE)!=0)
            throw std::system_error(errno,std::generic_category(),"publish directory");
        dir.clear();
    }
};
using Session=std::unique_ptr<gav1_ip_session,decltype(&gav1_ip_session_destroy)>;
using Packet=std::unique_ptr<gav1_packet,decltype(&gav1_packet_destroy)>;
struct Affinity {
    cpu_set_t original{};
    explicit Affinity(int cpu){
        need(sched_getaffinity(0,sizeof(original),&original)==0&&CPU_ISSET(cpu,&original),"worker CPU admission");
        cpu_set_t only;CPU_ZERO(&only);CPU_SET(cpu,&only);
        need(sched_setaffinity(0,sizeof(only),&only)==0,"worker CPU affinity");
    }
    ~Affinity(){if(sched_setaffinity(0,sizeof(original),&original)!=0)std::terminate();}
};
struct Encoded {std::vector<uint8_t> packet,recon;};
struct Pair {std::array<std::vector<uint8_t>,2> raw;std::array<Encoded,2> result;};
void encode_pair(Pair& work,const gav1_encoder_config& cfg,const fs::path& algorithm,unsigned first){
    const size_t frame_bytes=size_t(cfg.width)*cfg.height*3/2;
    gav1_ip_session* ptr=nullptr;
    check(gav1_ip_session_create(&cfg,algorithm.c_str(),&ptr),"session create");
    Session session(ptr,&gav1_ip_session_destroy);need(bool(session),"session identity");
    for(unsigned local=0;local<2;++local){
        unsigned i=first+local;
        auto& raw=work.raw[local];auto& out=work.result[local];
        check(gav1_ip_session_submit(session.get(),raw.data(),raw.size(),i),"submit");
        gav1_packet* packet=nullptr;check(gav1_ip_session_receive(session.get(),&packet),"receive");
        Packet owner(packet,&gav1_packet_destroy);gav1_packet_view view{};
        check(gav1_packet_get_view(owner.get(),&view),"packet view");
        need(view.data&&view.size>0&&view.size<=16*1024*1024&&view.pts==i&&view.dts==i&&view.duration==1&&view.key==(local==0),"packet identity");
        gav1_ip_diagnostics diag{};diag.struct_size=sizeof(diag);
        check(gav1_ip_session_get_diagnostics(session.get(),&diag),"diagnostics");
        need(diag.frame_index==local&&diag.key==(local==0)&&diag.recon&&diag.recon_size==frame_bytes,"reconstruction identity");
        out.packet.assign(view.data,view.data+view.size);
        out.recon.assign(diag.recon,diag.recon+diag.recon_size);
    }
    check(gav1_ip_session_flush(session.get()),"flush");
    gav1_packet* extra=nullptr;need(gav1_ip_session_receive(session.get(),&extra)==GAV1_EOF&&!extra,"flush drain");
}

}
int main(int argc,char** argv){
    try {
        if(argc==2&&std::string_view(argv[1])=="--help"){
            std::cout<<"gpu-av1-native encode-ip2 ALGORITHM INPUT.yuv OUTPUT_DIR FRAMES\n"
                     <<"gpu-av1-native encode-ip2-stream ALGORITHM INPUT.yuv OUTPUT_DIR FRAMES WIDTH HEIGHT LANES\u005cn"
                     <<"Explicit stream diagnostic: even 2..720 frames, 640x384 or 1920x1080, Q208/GOP2, 1..3 admitted CPU lanes.\u005cn"
                     <<"Explicit CPU diagnostic only: 640x384 YUV420p 30fps Q208, GOP2, 2 or 4 frames. Requires one admitted CPU affinity. No fallback.\n";
            return 0;
        }
        const bool stream=argc==9&&std::string_view(argv[1])=="encode-ip2-stream";
        need(stream||(argc==6&&std::string_view(argv[1])=="encode-ip2"),"unsupported command (use --help)");
        const unsigned w=stream?number(argv[6]):640,h=stream?number(argv[7]):384;
        const unsigned lanes=stream?number(argv[8]):1;
        need((w==640&&h==384)||(w==1920&&h==1080),"unsupported geometry");
        const size_t frame_bytes=size_t(w)*h*3/2;
        const unsigned frames=number(argv[5]);need(stream?(frames>=2&&frames<=720&&frames%2==0):(frames==2||frames==4),"unsupported frame count");
        need(lanes>=1&&lanes<=3&&lanes<=frames/2,"unsupported lane count");
        const fs::path algorithm=fs::canonical(argv[2]),input=fs::canonical(argv[3]),out=fs::absolute(argv[4]);
        need(fs::is_regular_file(algorithm)&&fs::is_regular_file(input),"input/algorithm file");
        need(fs::file_size(input)==frames*frame_bytes,"raw input extent");
        cpu_set_t affinity;CPU_ZERO(&affinity);
        need(sched_getaffinity(0,sizeof(affinity),&affinity)==0&&CPU_COUNT(&affinity)>=static_cast<int>(lanes),"requires admitted CPU affinity");
        need(stream||CPU_COUNT(&affinity)==1,"requires single admitted CPU affinity (taskset or service CPUAffinity)");
        std::vector<int> cpus;
        for(int i=0;i<CPU_SETSIZE&&cpus.size()<lanes;++i)if(CPU_ISSET(i,&affinity))cpus.push_back(i);
        Stage stage(out);
        std::ifstream source(input,std::ios::binary);std::ofstream ivf(stage.dir/"encoded.ivf",std::ios::binary);
        std::ofstream recon(stage.dir/"recon.yuv",std::ios::binary);
        need(bool(source)&&bool(ivf)&&bool(recon),"open source/output");
        ivf.write("DKIF",4);put(ivf,0,2);put(ivf,32,2);ivf.write("AV01",4);
        put(ivf,w,2);put(ivf,h,2);put(ivf,30,4);put(ivf,1,4);put(ivf,frames,4);put(ivf,0,4);
        gav1_encoder_config cfg{sizeof(cfg),w,h,30,1,2,208,1};
        // Existing neutral CPU executor owns ready execution and ordered
        // commit. Bounded fixed windows; no new scheduler or GPU ownership.
        gav1::Executor executor(lanes,lanes);
        unsigned committed=0;size_t peak=0;
        for(unsigned first=0;first<frames;first+=2*lanes){
            const unsigned count=std::min(lanes,(frames-first)/2);
            std::vector<Pair> work(count);
            std::vector<gav1::ExecutionTask> graph;
            graph.reserve(count);
            for(unsigned slot=0;slot<count;++slot){
                for(auto& raw:work[slot].raw){
                    raw.resize(frame_bytes);
                    source.read(reinterpret_cast<char*>(raw.data()),raw.size());
                    need(source.gcount()==static_cast<std::streamsize>(raw.size()),"short frame");
                }
                graph.push_back({{{},[&,slot]{
                    Affinity bind(cpus[slot]);encode_pair(work[slot],cfg,algorithm,first+2*slot);
                },[&,slot]{
                    need(committed==first+2*slot,"ordered pair commit");
                    for(auto& result:work[slot].result){
                        bytes(recon,result.recon.data(),result.recon.size());
                        put(ivf,result.packet.size(),4);put(ivf,committed,8);bytes(ivf,result.packet.data(),result.packet.size());
                        ++committed;
                    }
                }},{}});
            }
            const auto report=executor.run(graph);
            need(report.tasks==count&&report.commit_order.size()==count,"executor accounting");
            for(unsigned i=0;i<count;++i)need(report.commit_order[i]==i,"executor commit order");
            peak=std::max(peak,report.peak_in_flight);
        }
        need(committed==frames&&!executor.poisoned(),"stream retirement");
        need(source.peek()==std::char_traits<char>::eof()&&!source.bad(),"source trailing data");
        ivf.flush();need(bool(ivf),"flush output");ivf.close();need(bool(ivf),"close output");
        recon.flush();need(bool(recon),"flush reconstruction");recon.close();need(bool(recon),"close reconstruction");
        stage.publish();
        std::cout<<"NATIVE_IP2_DIAGNOSTIC frames="<<frames<<" gop=2 qindex=208 lanes="<<lanes<<" peak_in_flight="<<peak<<"\n";
        return 0;
    }catch(const std::exception& e){std::cerr<<"gpu-av1-native: "<<e.what()<<"\n";return 1;}
}
