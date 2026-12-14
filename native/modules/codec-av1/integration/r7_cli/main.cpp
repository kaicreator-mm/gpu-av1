#include "gav1/native_quantizer.hpp"
#include "gav1/encoder.h"
#include "gav1/executor.hpp"
#include "gav1/key_encoder.hpp"
#include "resident_cli.hpp"
#include "continuous_numeric.hpp"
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

void encode_declared_pair(Pair& work,const gav1_encoder_config& cfg,const fs::path& algorithm,unsigned first){
    auto r=gav1::cli::encode_pair(uint64_t(first)+1,cfg.width,cfg.height,work.raw[0],work.raw[1],algorithm.c_str());
    std::array<gav1::KeyOutput*,2> frames{&r.output.key,&r.output.inter};
    for(unsigned i=0;i<2;++i){
        auto& z=*frames[i];
        need(z.visible_recon.size()==work.raw[i].size()&&!z.packet.empty()&&z.packet.size()<=50000,"declared frame extent");
        work.result[i].packet=std::move(z.packet);
        work.result[i].recon=std::move(z.visible_recon);
    }
}

void append_file(std::ostream& out,const fs::path& path){
    std::ifstream in(path,std::ios::binary);need(bool(in),"open GOP spool");
    std::array<char,65536> buf{};
    while(in){in.read(buf.data(),buf.size());out.write(buf.data(),in.gcount());need(bool(out),"GOP spool write");}
    need(in.eof()&&!in.bad(),"GOP spool read");
}
void encode_gop(const fs::path& input,const fs::path& algorithm,const fs::path& spool,
                unsigned w,unsigned h,unsigned first,unsigned count,bool continuous_declared=false,
                const std::shared_ptr<gav1::ResidentNumericContext>& context={},const char* cubin=nullptr,
                gav1::cli::ContinuousNumericReceipt* physical_receipt=nullptr,bool persistent=false,unsigned group=4){
    const size_t n=size_t(w)*h*3/2;
    std::ifstream source(input,std::ios::binary);
    source.seekg(static_cast<std::streamoff>(uint64_t(first)*n));
    std::ofstream packets(spool.string()+".ivfpart",std::ios::binary),recon(spool.string()+".yuv",std::ios::binary);
    need(bool(source)&&bool(packets)&&bool(recon),"open GOP streams");
    std::vector<uint8_t> raw(n),reference;
    if(continuous_declared){
        auto read=[&](unsigned){std::vector<uint8_t> frame(n);source.read(reinterpret_cast<char*>(frame.data()),n);need(source.gcount()==static_cast<std::streamsize>(n),"declared GOP input");return frame;};
        auto sink=[&](unsigned local,const gav1::KeyOutput& encoded){put(packets,encoded.packet.size(),4);put(packets,first+local,8);bytes(packets,encoded.packet.data(),encoded.packet.size());bytes(recon,encoded.visible_recon.data(),n);};
        gav1::cli::ContinuousReferenceReceipt receipt;
        if(context){
            need(physical_receipt&&cubin,"continuous numeric receipt");
            auto host=hetero::discover_host(1);auto profile=gav1::cli::resident_host_profile(host,1);
            *physical_receipt=gav1::cli::continuous_numeric_gop(w,h,count,algorithm.c_str(),cubin,host,profile,context,read,sink,false,persistent,group);
            receipt=physical_receipt->codec;
        }else receipt=gav1::cli::continuous_reference_gop(w,h,count,algorithm.c_str(),read,sink,{},0,{},{},{},false);
        need(receipt.frames==count&&receipt.references==count-1,"declared GOP reference retirement");
    }else for(unsigned local=0;local<count;++local){
        source.read(reinterpret_cast<char*>(raw.data()),raw.size());
        need(source.gcount()==static_cast<std::streamsize>(n),"GOP input extent");
        auto encoded=local==0?gav1::encode_key(w,h,raw,algorithm.c_str(),false,true):
            gav1::encode_global_p(w,h,raw,reference,algorithm.c_str(),false,false);
        need(encoded.visible_recon.size()==n&&!encoded.packet.empty()&&encoded.packet.size()<=50000,"GOP frame result");
        put(packets,encoded.packet.size(),4);put(packets,first+local,8);
        bytes(packets,encoded.packet.data(),encoded.packet.size());
        bytes(recon,encoded.visible_recon.data(),n);
        reference=std::move(encoded.visible_recon);
    }
    packets.close();recon.close();need(bool(packets)&&bool(recon),"GOP spool close");
}

}
int main(int argc,char** argv){
    try {
        if(argc==2&&std::string_view(argv[1])=="--help"){
            std::cout<<"gpu-av1-native encode-ip2 ALGORITHM INPUT.yuv OUTPUT_DIR FRAMES\n"
                     <<"gpu-av1-native encode-ip2-stream ALGORITHM INPUT.yuv OUTPUT_DIR FRAMES WIDTH HEIGHT LANES\n"
                     <<"gpu-av1-native encode-gop-stream ALGORITHM INPUT.yuv OUTPUT_DIR FRAMES WIDTH HEIGHT LANES GOP\n"
                     <<"gpu-av1-native encode-numeric-gop-depth-stream ALGORITHM INPUT.yuv OUTPUT_DIR FRAMES WIDTH HEIGHT LANES GOP CUBIN (explicit deeper event queue)\n"
                     <<"gpu-av1-native encode-numeric-gop-refill-stream ALGORITHM INPUT.yuv OUTPUT_DIR FRAMES WIDTH HEIGHT LANES GOP CUBIN (qualification build only)\n"
                     <<"gpu-av1-native encode-declared-gop-refill-stream ALGORITHM INPUT.yuv OUTPUT_DIR FRAMES WIDTH HEIGHT LANES GOP\n"
                     <<"gpu-av1-native encode-gop-refill-stream ALGORITHM INPUT.yuv OUTPUT_DIR FRAMES WIDTH HEIGHT LANES GOP\n"
                     <<"gpu-av1-native resident-preflight ALGORITHM INPUT.yuv OUTPUT_DIR FRAMES WIDTH HEIGHT LANES CUBIN\n"
                     <<"gpu-av1-native encode-resident-ip-stream ALGORITHM INPUT.yuv OUTPUT_DIR FRAMES WIDTH HEIGHT LANES CUBIN (qualification build only)\n"
                     <<"gpu-av1-native encode-declared-refill-stream ALGORITHM INPUT.yuv OUTPUT_DIR FRAMES WIDTH HEIGHT LANES\n"
                     <<"gpu-av1-native encode-declared-ip-stream ALGORITHM INPUT.yuv OUTPUT_DIR FRAMES WIDTH HEIGHT LANES\n"
                     <<"gpu-av1-native encode-declared-gop-q-stream ALGORITHM INPUT.yuv OUTPUT_DIR FRAMES WIDTH HEIGHT LANES GOP QINDEX\n"
                     <<"gpu-av1-native encode-numeric-gop-wide-q-stream ALGORITHM INPUT.yuv OUTPUT_DIR FRAMES WIDTH HEIGHT LANES GOP CUBIN QINDEX (SM70 diagnostic)\n"
                     <<"Explicit Q: 8,32,56,80,104,128,152,176,192,208,232,252. Q128..208 selected GPU I/P; other listed Q use CPU I and GPU P. Fixed GLOBALMV, bounded packet refusal; engineering only.\n"
                     <<"Declared native CPU fixed GLOBALMV, GOP2, same ordered stream sink; resident GPU provider compiled but not admitted.\n"
                     <<"Native fixed GLOBALMV diagnostic: GOP 2..120, frames 2..720, bounded spool, 1..3 CPU lanes.\n"
                     <<"Explicit stream diagnostic: even 2..720 frames, 640x384 or 1920x1080, Q208/GOP2, 1..3 admitted CPU lanes; explicit resident/declared-refill research up to 4.\n"
                     <<"Explicit CPU diagnostic only: 640x384 YUV420p 30fps Q208, GOP2, 2 or 4 frames. Requires one admitted CPU affinity. No fallback.\n";
            return 0;
        }
        const bool explicit_q=argc==11&&std::string_view(argv[1])=="encode-declared-gop-q-stream";
        const bool gpu_q=argc==12&&std::string_view(argv[1])=="encode-numeric-gop-wide-q-stream";
        if(explicit_q||gpu_q)gav1::set_native_qindex(number(argv[gpu_q?11:10]));
        const bool host_key=gpu_q&&!gav1::native_gpu_intra();
        const bool deep_physical=argc==11&&std::string_view(argv[1])=="encode-numeric-gop-depth-stream";
        const bool wide_physical=gpu_q||(argc==11&&std::string_view(argv[1])=="encode-numeric-gop-wide-stream");
        const bool persistent_physical=wide_physical||(argc==11&&std::string_view(argv[1])=="encode-numeric-gop-persistent-stream");
        const bool compact_physical=persistent_physical||(argc==11&&std::string_view(argv[1])=="encode-numeric-gop-compact-stream");
        const bool long_physical=compact_physical||deep_physical||(argc==11&&std::string_view(argv[1])=="encode-numeric-gop-refill-stream");
        const bool physical=argc==10&&std::string_view(argv[1])=="encode-resident-ip-stream";
        const bool preflight=argc==10&&std::string_view(argv[1])=="resident-preflight";
#ifndef GAV1_R8_RESIDENT_DIAGNOSTIC
        need(!physical&&!long_physical,"resident dispatch disabled: separate prospective qualification required");
#endif
        const bool long_declared=explicit_q||long_physical||(argc==10&&std::string_view(argv[1])=="encode-declared-gop-refill-stream");
        const bool refill=long_declared||(argc==10&&std::string_view(argv[1])=="encode-gop-refill-stream");
        const bool rolling=refill||(argc==10&&std::string_view(argv[1])=="encode-gop-stream");
        const bool pair_refill=argc==9&&std::string_view(argv[1])=="encode-declared-refill-stream";
        const bool declared=pair_refill||(argc==9&&std::string_view(argv[1])=="encode-declared-ip-stream");
        const bool stream=physical||preflight||rolling||declared||(argc==9&&std::string_view(argv[1])=="encode-ip2-stream");
        need(stream||(argc==6&&std::string_view(argv[1])=="encode-ip2"),"unsupported command (use --help)");
        const unsigned w=stream?number(argv[6]):640,h=stream?number(argv[7]):384;
        const unsigned lanes=stream?number(argv[8]):1;
        need((w==640&&h==384)||(w==1920&&h==1080),"unsupported geometry");
        const size_t frame_bytes=size_t(w)*h*3/2;
        const unsigned frames=number(argv[5]);need(rolling?(frames>=2&&frames<=720):stream?(frames>=2&&frames<=720&&frames%2==0):(frames==2||frames==4),"unsupported frame count");
        const unsigned gop=rolling?number(argv[9]):2;need(gop>=2&&gop<=120,"GOP extent");
        const unsigned lane_limit=(physical||preflight||pair_refill)?gav1::cli::resident_research_lane_cap:3u;
        need(lanes>=1&&lanes<=lane_limit&&lanes<=(frames+gop-1)/gop,"unsupported lane count");
        const fs::path algorithm=fs::canonical(argv[2]),input=fs::canonical(argv[3]),out=fs::absolute(argv[4]);
        need(fs::is_regular_file(algorithm)&&fs::is_regular_file(input),"input/algorithm file");
        need(fs::file_size(input)==frames*frame_bytes,"raw input extent");
        cpu_set_t affinity;CPU_ZERO(&affinity);
        need(sched_getaffinity(0,sizeof(affinity),&affinity)==0&&CPU_COUNT(&affinity)>=static_cast<int>(lanes),"requires admitted CPU affinity");
        need(stream||CPU_COUNT(&affinity)==1,"requires single admitted CPU affinity (taskset or service CPUAffinity)");
        std::vector<int> cpus;
        for(int i=0;i<CPU_SETSIZE&&cpus.size()<lanes;++i)if(CPU_ISSET(i,&affinity))cpus.push_back(i);
        fs::path cubin;
        if(physical||preflight||long_physical){
            cubin=fs::canonical(argv[long_physical?10:9]);
            need(fs::is_regular_file(cubin)&&fs::file_size(cubin)>0,"resident cubin file");
            need(!fs::exists(out)&&!fs::is_symlink(out),"output exists");
            const auto parent=out.parent_path();
            need(fs::space(parent).available>=uint64_t(frames)*(frame_bytes+50012)+(1ULL<<30),"resident disk reserve");
            auto admitted=gav1::cli::resident_host_profile(hetero::discover_host(1),lanes);
            if(preflight){
                std::cout<<"RESIDENT_HOST_PREFLIGHT_ONLY frames="<<frames<<" lanes="<<admitted.cpu_ids.size()
                         <<" no_cuda_context=1 dispatch_authority=0\n";
                return 0;
            }
        }
        Stage stage(out);
        std::ifstream source(input,std::ios::binary);std::ofstream ivf(stage.dir/"encoded.ivf",std::ios::binary);
        std::ofstream recon(stage.dir/"recon.yuv",std::ios::binary);
        need(bool(source)&&bool(ivf)&&bool(recon),"open source/output");
        ivf.write("DKIF",4);put(ivf,0,2);put(ivf,32,2);ivf.write("AV01",4);
        put(ivf,w,2);put(ivf,h,2);put(ivf,30,4);put(ivf,1,4);put(ivf,frames,4);put(ivf,0,4);
        gav1_encoder_config cfg{sizeof(cfg),w,h,30,1,2,208,1};
        // Existing neutral CPU executor owns ready execution and ordered
        // commit. Bounded fixed windows; no new scheduler or GPU ownership.
        const unsigned gops=(frames+gop-1)/gop;
        // The persistent worker route owns its own inherited bounded group;
        // do not create an unused second worker pool.
        std::unique_ptr<gav1::Executor> executor;
        if(!pair_refill&&!physical)executor=std::make_unique<gav1::Executor>(lanes,refill?gops:lanes);
        unsigned committed=0;size_t peak=0;
        if(rolling){
            // Only one raw frame + previous recon per lane. Disk holds at
            // most one window of GOPs plus the private output.
            const unsigned spool_credits=lanes+unsigned(refill);
            const uint64_t reserve=(uint64_t(frames)+uint64_t(spool_credits)*gop)*(frame_bytes+50012)+(1ULL<<30);
            need(fs::space(stage.dir).available>=reserve,"GOP disk reserve");
            std::shared_ptr<gav1::ResidentNumericContext> common;
            std::vector<gav1::cli::ContinuousNumericReceipt> receipts(long_physical?gops:0);
            if(long_physical)common=std::make_shared<gav1::ResidentNumericContext>(lanes,lanes*256*gav1::cli::mib,lanes*64*gav1::cli::mib,lanes*16*gav1::cli::mib,true,cubin.c_str(),true,true,true,false,deep_physical?gav1::FusionTuning{100,lanes,lanes}:gav1::FusionTuning{},compact_physical);
            for(unsigned first=0;first<frames;first+=gop*(refill?gops:lanes)){
                const unsigned count=std::min(refill?gops:lanes,(frames-first+gop-1)/gop);
                std::vector<gav1::ExecutionTask> graph;graph.reserve(count);
                for(unsigned slot=0;slot<count;++slot){
                    const unsigned begin=first+slot*gop,n=std::min(gop,frames-begin);
                    const auto spool=stage.dir/("gop-"+std::to_string(begin));
                    // Existing neutral executor: same-lane compute predecessor
                    // prevents oversubscription; ordered commit credit bounds
                    // active + completed uncommitted spools to lanes+1.
                    std::vector<uint32_t> compute_deps,commit_deps;
                    if(refill&&slot>=lanes)compute_deps.push_back(slot-lanes);
                    if(refill&&slot>=spool_credits)commit_deps.push_back(slot-spool_credits);
                    graph.push_back({{std::move(compute_deps),[&,slot,begin,n,spool]{
                        Affinity bind(cpus[slot%lanes]);encode_gop(input,algorithm,spool,w,h,begin,n,long_declared,common,long_physical?cubin.c_str():nullptr,long_physical?&receipts.at(begin/gop):nullptr,persistent_physical,wide_physical?8u:4u);
                    },[&,begin,n,spool]{
                        need(committed==begin,"ordered GOP commit");
                        const fs::path rp=spool.string()+".yuv",ip=spool.string()+".ivfpart";
                        need(fs::file_size(rp)==uint64_t(n)*frame_bytes&&fs::file_size(ip)<=uint64_t(n)*50012,"GOP spool extent");
                        append_file(ivf,ip);append_file(recon,rp);
                        need(fs::remove(ip)&&fs::remove(rp),"GOP spool release");committed+=n;
                    }},std::move(commit_deps)});
                }
                const auto report=executor->run(graph);
                need(report.tasks==count&&report.commit_order.size()==count,"GOP executor accounting");
                for(unsigned i=0;i<count;++i)need(report.commit_order[i]==i,"GOP commit order");
                peak=std::max(peak,report.peak_in_flight);
            }
            if(common){
                need(!common->failed()&&common->close(),"continuous shared context close");
                auto pool=common->pool_stats();auto assets=common->asset_stats();auto events=common->event_fused_stats();
                need(pool.closed&&!pool.live&&!pool.quarantined&&pool.allocations==pool.frees&&pool.borrows==pool.returns&&!pool.device_bytes&&!pool.pinned_bytes,"continuous pool retirement");
                need(assets.module_loads==1&&assets.module_unloads==1&&assets.table_uploads==1&&assets.table_frees==1,"continuous assets retirement");
                uint64_t requests=0,regions=0,commits=0,closed=0,uploads=0,transfers=0,h2d=0,d2h=0;
                gav1::cli::PhaseMetrics key_phase{},inter_phase{};uint64_t sessions=0,physical_closes=0,advances=0;
                for(auto& r:receipts){requests+=r.key.batches+r.inter.batches;regions+=r.key.regions+r.inter.regions;commits+=r.codec.commits;closed+=r.closed;sessions+=r.sessions;physical_closes+=r.physical_closes;advances+=r.advances;uploads+=r.key.pool_uploads+r.inter.pool_uploads;transfers+=r.key.transfers+r.inter.transfers;h2d+=r.key.h2d+r.inter.h2d;d2h+=r.key.d2h+r.inter.d2h;key_phase.add(r.key);inter_phase.add(r.inter);}
                const unsigned gpu_frames=frames-(host_key?gops:0);
                const unsigned gpu_gops=gops-unsigned(host_key&&frames%gop==1);
                need(closed==frames&&uploads==gpu_frames&&sessions==(persistent_physical?gpu_gops:gpu_frames)&&physical_closes==sessions&&advances==gpu_frames-sessions&&events.requests==events.completed&&events.requests==requests&&events.groups==events.proved_groups&&!events.failed&&!events.unsafe,"continuous event retirement");
                std::ofstream summary(stage.dir/"continuous-numeric-metrics.json");
                summary<<"{\"direct_pinned_publication\":true,\"numeric_group_sb\":"<<(wide_physical?8:4)<<",\"sessions\":"<<sessions<<",\"frames_retired\":"<<closed<<",\"physical_closes\":"<<physical_closes<<",\"frame_advances\":"<<advances<<",\"persistent_frame_session\":"<<(persistent_physical?"true":"false")<<",\"pool_uploads\":"<<uploads<<",\"requests\":"<<requests<<",\"groups\":"<<events.groups<<",\"launches\":"<<events.launches<<",\"regions\":"<<regions<<",\"commits\":"<<commits<<",\"transfers\":"<<transfers<<",\"h2d_bytes\":"<<h2d<<",\"d2h_bytes\":"<<d2h<<",\"cross_frame_pixel_residency\":false,\"diagnostics\":false,\"key\":";
                key_phase.write(summary);summary<<",\"cpu_key_frames\":"<<(host_key?gops:0)<<",\"gpu_frames\":"<<gpu_frames<<",\"inter\":";inter_phase.write(summary);summary<<",\"compact_return\":"<<(compact_physical?"true":"false")<<",\"event_depth\":"<<(deep_physical?lanes:std::min(lanes,2u))<<",\"event_peak_inflight\":"<<events.peak_inflight<<",\"event_merged\":"<<events.merged<<",\"event_slot_wait_ns\":"<<events.slot_wait_ns<<",\"event_proof_wait_ns\":"<<events.proof_wait_ns<<"}\n";
                summary.close();need(bool(summary),"continuous metrics close");
            }
            need(fs::file_size(input)==uint64_t(frames)*frame_bytes,"GOP final source extent");
            source.seekg(0,std::ios::end);
        }else if(physical){
#ifdef GAV1_R8_RESIDENT_DIAGNOSTIC
            // Build-time opt-in; launch only within the existing admitted
            // physical supervisor. Preflight never grants authority.
            gav1::cli::ResidentStreamMetrics metrics;
            const auto report=gav1::cli::resident_stream(frames/2,lanes,w,h,
                algorithm.c_str(),cubin.c_str(),
                [&](size_t item){
                    gav1::cli::PairInput raw;
                    std::ifstream in(input,std::ios::binary);
                    in.seekg(static_cast<std::streamoff>(2*item*frame_bytes));
                    need(bool(in),"resident source offset");
                    for(auto* plane:{&raw.first,&raw.second}){
                        plane->resize(frame_bytes);
                        in.read(reinterpret_cast<char*>(plane->data()),plane->size());
                        need(in.gcount()==static_cast<std::streamsize>(plane->size()),"resident source extent");
                    }
                    return raw;
                },
                [&](size_t item,gav1::cli::PersistentPair&& result){
                    need(committed==2*item,"resident ordered output");
                    for(auto* frame:{&result.output.key,&result.output.inter}){
                        need(frame->visible_recon.size()==frame_bytes&&!frame->packet.empty()&&frame->packet.size()<=50000,"resident frame extent");
                        bytes(recon,frame->visible_recon.data(),frame_bytes);
                        put(ivf,frame->packet.size(),4);put(ivf,committed,8);
                        bytes(ivf,frame->packet.data(),frame->packet.size());
                        ++committed;
                    }
                },
#ifdef GAV1_R8_OWNER_RASTER
                true
#else
                false
#endif
                ,&metrics);
            {std::ofstream summary(stage.dir/"resident-metrics.json");metrics.write(summary);summary<<'\n';summary.close();need(bool(summary),"resident metrics close");}
            peak=report.peak_active;
            need(fs::file_size(input)==uint64_t(frames)*frame_bytes,"resident final source extent");
            source.seekg(0,std::ios::end);
#else
            throw std::runtime_error("resident dispatch disabled");
#endif
        }else if(pair_refill){
            // Persistent worker ownership and a single pair credit per lane.
            // Only private output is written until all workers retire.
            auto report=gav1::cli::ordered_pairs<Pair>(frames/2,lanes,
                [&](size_t lane){
                    cpu_set_t only;CPU_ZERO(&only);CPU_SET(cpus[lane],&only);
                    need(sched_setaffinity(0,sizeof(only),&only)==0,"persistent worker affinity");
                },
                [&](size_t,size_t item){
                    Pair work;
                    std::ifstream in(input,std::ios::binary);
                    in.seekg(static_cast<std::streamoff>(2*item*frame_bytes));
                    need(bool(in),"pair source offset");
                    for(auto& raw:work.raw){
                        raw.resize(frame_bytes);
                        in.read(reinterpret_cast<char*>(raw.data()),raw.size());
                        need(in.gcount()==static_cast<std::streamsize>(raw.size()),"pair input extent");
                    }
                    encode_declared_pair(work,cfg,algorithm,unsigned(2*item));
                    return work;
                },
                [&](size_t item,Pair&& work){
                    need(committed==2*item,"persistent pair order");
                    for(auto& result:work.result){
                        bytes(recon,result.recon.data(),result.recon.size());
                        put(ivf,result.packet.size(),4);put(ivf,committed,8);
                        bytes(ivf,result.packet.data(),result.packet.size());
                        ++committed;
                    }
                },[](size_t){});
            peak=report.peak_active;
            need(fs::file_size(input)==uint64_t(frames)*frame_bytes,"pair final source extent");
            source.seekg(0,std::ios::end);
        }else for(unsigned first=0;first<frames;first+=2*lanes){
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
                    Affinity bind(cpus[slot]);
                    if(declared)encode_declared_pair(work[slot],cfg,algorithm,first+2*slot);
                    else encode_pair(work[slot],cfg,algorithm,first+2*slot);
                },[&,slot]{
                    need(committed==first+2*slot,"ordered pair commit");
                    for(auto& result:work[slot].result){
                        bytes(recon,result.recon.data(),result.recon.size());
                        put(ivf,result.packet.size(),4);put(ivf,committed,8);bytes(ivf,result.packet.data(),result.packet.size());
                        ++committed;
                    }
                }},{}});
            }
            const auto report=executor->run(graph);
            need(report.tasks==count&&report.commit_order.size()==count,"executor accounting");
            for(unsigned i=0;i<count;++i)need(report.commit_order[i]==i,"executor commit order");
            peak=std::max(peak,report.peak_in_flight);
        }
        need(committed==frames&&(!executor||!executor->poisoned()),"stream retirement");
        need(source.peek()==std::char_traits<char>::eof()&&!source.bad(),"source trailing data");
        ivf.flush();need(bool(ivf),"flush output");ivf.close();need(bool(ivf),"close output");
        recon.flush();need(bool(recon),"flush reconstruction");recon.close();need(bool(recon),"close reconstruction");
        stage.publish();
        std::cout<<(physical?"NATIVE_RESIDENT_DIAGNOSTIC frames=":pair_refill?"NATIVE_DECLARED_REFILL_DIAGNOSTIC frames=":long_physical?"NATIVE_NUMERIC_GOP_REFILL_DIAGNOSTIC frames=":long_declared?"NATIVE_DECLARED_GOP_REFILL_DIAGNOSTIC frames=":refill?"NATIVE_GOP_REFILL_DIAGNOSTIC frames=":rolling?"NATIVE_GOP_DIAGNOSTIC frames=":declared?"NATIVE_DECLARED_IP2_DIAGNOSTIC frames=":"NATIVE_IP2_DIAGNOSTIC frames=")<<frames<<" gop="<<gop<<" qindex="<<gav1::native_qindex()<<" lanes="<<lanes<<" peak_in_flight="<<peak<<"\n";
        return 0;
    }catch(const std::exception& e){std::cerr<<"gpu-av1-native: "<<e.what()<<"\n";return 1;}
}
