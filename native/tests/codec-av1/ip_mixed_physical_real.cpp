#include "gav1/mixed_raster.hpp"
#include "gav1/inverse_physical.hpp"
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
        if(argc!=7&&argc!=8)throw std::runtime_error("usage: ip_mixed_physical_real algorithm.so source.yuv width height output_prefix inverse.cubin [fault|paired-experiment|cpu-first|compact|compact-cpu-first|compact-fault|persistent|persistent-cpu-first|persistent-fault|persistent-late-fault]");
        unsigned w=std::stoul(argv[3]),h=std::stoul(argv[4]);if(!((w==640&&h==384)||(w==1920&&h==1080)))throw std::runtime_error("geometry");
        std::ifstream in(argv[2],std::ios::binary);Bytes a(w*h*3/2),b(a.size());in.read(reinterpret_cast<char*>(a.data()),a.size());if(size_t(in.gcount())!=a.size())throw std::runtime_error("key input");in.read(reinterpret_cast<char*>(b.data()),b.size());if(size_t(in.gcount())!=b.size())throw std::runtime_error("inter input");
        const std::string mode=argc==8?argv[7]:"";
        const bool projected=mode=="resident-projection"||mode=="projection-fault";
        const bool coordinates=mode=="sm70-coordinate4"||mode=="sm70-coordinate-fault";
        const bool resident=coordinates||mode=="sm70-reference"||mode=="sm70-reference4"||mode=="sm70-reference-fault";
        const bool packed=resident||mode=="sm70-packed"||mode=="sm70-packed4"||mode=="sm70-packed-fault";
        const bool shared=packed||mode=="sm70-shared"||mode=="sm70-shared2"||mode=="sm70-shared4"||mode=="sm70-shared-fault";
        const unsigned numeric_window=mode=="sm70-window2"||mode=="sm70-shared2"?2:mode=="sm70-window4"||mode=="sm70-window4-fault"||mode=="sm70-shared4"||mode=="sm70-shared-fault"||mode=="sm70-packed4"||mode=="sm70-packed-fault"||mode=="sm70-reference4"||mode=="sm70-reference-fault"||coordinates?4:0;
        const bool fused=shared||numeric_window||mode=="sm70-fused"||mode=="sm70-fused-fault";
        const bool narrow=projected||fused;
        const bool persistent=narrow||mode=="persistent"||mode=="persistent-cpu-first"||mode=="persistent-fault"||mode=="persistent-late-fault";
        const bool late=mode=="persistent-late-fault";
        const bool fault=mode=="sm70-coordinate-fault"||mode=="sm70-reference-fault"||mode=="sm70-packed-fault"||mode=="sm70-shared-fault"||mode=="sm70-window4-fault"||mode=="sm70-fused-fault"||mode=="projection-fault"||mode=="fault"||mode=="compact-fault"||mode=="persistent-fault"||late;
        const bool compact=persistent||mode=="compact"||mode=="compact-cpu-first"||mode=="compact-fault";
        const bool experiment=argc==8&&std::string(argv[7])=="paired-experiment";
        const bool cpu_first=mode=="cpu-first"||mode=="compact-cpu-first"||mode=="persistent-cpu-first";
        if(argc==8&&!fault&&!experiment&&!cpu_first&&!compact)throw std::runtime_error("mode");
        auto host=hetero::discover_host(1);hetero::HostPolicy policy{};
        policy.reserve_bytes=8ULL*1024*1024*1024;
        policy.ceilings[hetero::Resource::host_bytes]=256ULL*1024*1024;
        policy.ceilings[hetero::Resource::cpu_lanes]=1;
        policy.ceilings[hetero::Resource::task_slots]=policy.ceilings[hetero::Resource::event_slots]=8;
        auto profile=hetero::admit_host(host,policy);
        size_t physical_windows=0,host_windows=0,physical_tasks=0,commits=0,proofs=0,retired=0,peak_resident=0,certificates=0,normative=0,identities=0;
        gav1::InversePhysicalSession gpu(argv[6],argv[1],host,profile,experiment?gav1::InverseAudit::paired_experiment:gav1::InverseAudit::full,cpu_first?gav1::InversePlacement::cpu_first:gav1::InversePlacement::gpu_first,coordinates?gav1::InverseWire::sm70_coordinate_projection:resident?gav1::InverseWire::sm70_reference_projection:shared?gav1::InverseWire::sm70_shared_projection:fused?gav1::InverseWire::sm70_fused_projection:projected?gav1::InverseWire::resident_projection:compact?gav1::InverseWire::compact:gav1::InverseWire::legacy,persistent?gav1::InverseBacking::persistent:gav1::InverseBacking::per_batch,numeric_window?numeric_window*gav1::inverse_batch_limit:gav1::inverse_batch_limit);
        size_t numeric_bodies=0,batch_attempts=0;bool bound=false;
        bool fault_started=false;
        gav1::InverseBatchExecutor inverse=[&](std::span<const int> a,std::span<int> b,unsigned n,std::span<const gav1::InverseRegion> regions){
            ++batch_attempts;fault_started=fault&&(!late||batch_attempts==2);if(coordinates)gpu.execute_regions(a,b,n,regions,fault_started);else if(packed)gpu.execute_packed(a,b,n,fault_started);else gpu.execute(a,b,n,fault_started);
        };
        auto start=std::chrono::steady_clock::now();
        size_t windows=0,tasks=0,edges=0,mandatory=0,finals=0,bindings=0;
        gav1::DeclaredGopOutput result;
        try{result=gav1::encode_ip_declared(1,w,h,a,b,argv[1],[&](const hetero::SemanticWindow& window,const gav1::InterFrontier& f,std::span<const hetero::Id> ids){
            auto& graph=window.graph;
            if(window.required_predecessor!=windows||graph.nodes.size()!=f.tasks.size()||ids.size()!=f.tasks.size())throw std::runtime_error("window closure");
            const auto stage=f.tasks.front().stage;
            const bool raster=stage==gav1::InterStage::numeric||stage==gav1::InterStage::intra_rd;
            if(raster){
                gav1::CpuWindowReceipt receipt;
                if(f.split_rd){
                    if(resident&&!bound){gpu.bind_reference(w,h,f.bindings);bound=true;}
                    auto mixed=gav1::execute_mixed_raster(window,f,ids,host,profile);
                    receipt=mixed.rd;numeric_bodies+=mixed.numeric_bodies;
                }else receipt=gav1::execute_cpu_raster(window,f,ids,host,profile);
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
        },true,inverse,packed?gav1::InverseResultMode::packed_reconstruction:narrow?gav1::InverseResultMode::reconstruction_only:gav1::InverseResultMode::full,numeric_window);}catch(const std::logic_error& e){
            if(!fault||!fault_started||std::string(e.what())!="provider failed"||!gpu.failed()||!gpu.close()||
                gpu.stats().batches!=uint64_t(late)||!result.key.packet.empty()||!result.inter.packet.empty())throw;
            std::vector<int> retry_in(gav1::inverse_input_ints),retry_out(gav1::inverse_output_ints,12345);
            retry_in[0]=16;retry_in[1]=208;
            bool retry_rejected=false;
            try{gpu.execute(retry_in,retry_out,1);}catch(const std::runtime_error& failure){retry_rejected=std::string(failure.what())=="actual inverse batch scope";}
            if(!retry_rejected||!std::all_of(retry_out.begin(),retry_out.end(),[](int x){return x==12345;})||gpu.stats().batches!=uint64_t(late)||!gpu.close()||
                (persistent&&(gpu.stats().backing_allocations!=(resident?6u:projected?5u:4u)||gpu.stats().backing_frees!=(resident?6u:projected?5u:4u)||gpu.stats().backing_live_device||gpu.stats().backing_live_pinned||gpu.stats().backing_quarantined||gpu.stats().backing_reuses!=uint64_t(late)*4)))throw std::runtime_error("poisoned inverse retry");
            std::cout<<"{\"actual_gpu_fault\":true,\"no_partial_gop\":true,\"quiescent\":true,\"retry_rejected\":true,\"committed_inverse_batches\":"<<gpu.stats().batches<<",\"backing_allocations\":"<<gpu.stats().backing_allocations<<",\"backing_frees\":"<<gpu.stats().backing_frees<<",\"backing_reuses\":"<<gpu.stats().backing_reuses<<"}\n";return 0;
        }
        if(fault)throw std::runtime_error("fault not injected");
        if(!gpu.close()||gpu.failed())throw std::runtime_error("GPU close");
        auto& gs=gpu.stats();
        if(!hetero::swap_quiet(host,hetero::discover_host(2)))throw std::runtime_error("swap changed");
        if(host_windows!=6||physical_windows+host_windows!=windows||proofs!=physical_tasks+commits||certificates||identities!=physical_windows)
            throw std::runtime_error("physical scope counts");
        auto& key=result.key;auto& p=result.inter;
        if(finals!=2||result.published_frames!=2||result.reference_imports!=1||
            result.generations!=windows||tasks!=key.sb+2*p.sb+10||mandatory!=p.prepared||
            p.declared_created!=p.sb||p.declared_retired!=p.sb||p.declared_peak_live!=(numeric_window?numeric_window:2)||p.declared_peak_payload>(numeric_window?numeric_window:2)*512*1024||
            normative!=p.sb||numeric_bodies!=p.sb||physical_tasks!=2*p.sb||!gs.batches||gs.batches!=batch_attempts||
            gs.batches>p.sb||gs.structurally_checked!=gs.blocks||gs.compared!=(experiment?0:gs.blocks)||gs.gpu_launches!=(cpu_first?0:(projected?2:1)*gs.batches)||gs.proofs!=(projected?5:4)*gs.batches*(cpu_first?0:1)+unsigned(resident)||
            gs.cpu_batches!=(cpu_first?gs.batches:0)||gs.cpu_proofs!=2*gs.cpu_batches||
            gs.cpu_commits!=gs.cpu_batches||gs.cpu_retired!=2*gs.cpu_batches||gs.transfers!=2*gs.batches*(cpu_first?0:1)+unsigned(resident))
            throw std::runtime_error("semantic actual counts");
        const uint64_t slots=resident?6:cpu_first?2:projected?5:4;
        const uint64_t leases=resident?5*gs.batches+1:slots*gs.batches;
        if(resident&&(gs.reference_uploads!=1||gs.reference_reads!=gs.blocks||!gs.reference_bytes))throw std::runtime_error("reference residency counts");
        if(narrow&&(gs.resident_projections!=gs.batches||gs.host_publications!=gs.batches||gs.commits||gs.retired!=(resident?5*gs.batches+1:(projected?5u:4u)*gs.batches)||gs.fused_projections!=(fused?gs.batches:0)))throw std::runtime_error("resident projection proof counts");
        if(gs.backing_allocations!=(persistent?slots:slots*gs.batches)||gs.backing_frees!=gs.backing_allocations||
            (persistent&&(gs.backing_leases!=leases||gs.backing_retirements!=gs.backing_leases||
            gs.backing_reuses!=gs.backing_leases-slots||gs.backing_live_device||gs.backing_live_pinned||gs.backing_quarantined||
            gs.backing_peak_pinned!=gs.backing_reserved_pinned||gs.backing_peak_device!=(cpu_first?0:gs.backing_reserved_device))))
            throw std::runtime_error("actual backing accounting");
        std::cout<<"{\"windows\":"<<windows<<",\"semantic_tasks\":"<<tasks<<",\"semantic_edges\":"<<edges
                 <<",\"mandatory_items\":"<<mandatory<<",\"finalizations\":"<<finals
                 <<",\"payload_created\":"<<p.declared_created<<",\"payload_retired\":"<<p.declared_retired
                 <<",\"payload_peak_live\":"<<p.declared_peak_live<<",\"payload_peak_bytes\":"<<p.declared_peak_payload
                 <<",\"binding_records\":"<<bindings<<",\"tracked_objects\":"<<result.tracked_objects
                 <<",\"published_frames\":"<<result.published_frames<<",\"reference_imports\":"<<result.reference_imports
                 <<",\"physical_windows\":"<<physical_windows<<",\"host_windows\":"<<host_windows
                 <<",\"physical_tasks\":"<<physical_tasks<<",\"ordered_receipts\":"<<commits<<",\"physical_proofs\":"<<proofs
                 <<",\"normative_rd_commits\":"<<normative<<",\"split_rd\":true"
                 <<",\"numeric_bodies\":"<<numeric_bodies<<",\"inverse_batches\":"<<gs.batches<<",\"inverse_blocks\":"<<gs.blocks
                 <<",\"shared_input\":"<<(shared?"true":"false")<<",\"shared_prediction_hits\":"<<gs.shared_prediction_hits<<",\"shared_prediction_bytes_saved\":"<<gs.shared_prediction_bytes_saved<<",\"packed_input_bytes\":"<<gs.packed_input_bytes<<",\"pack_ns\":"<<gs.pack_ns<<",\"planning_ns\":"<<gs.planning_ns<<",\"host_expand_ns\":"<<gs.host_expand_ns
                 <<",\"coordinate_reference\":"<<(coordinates?"true":"false")
                 <<",\"reference_resident\":"<<(resident?"true":"false")<<",\"reference_uploads\":"<<gs.reference_uploads<<",\"reference_bytes\":"<<gs.reference_bytes<<",\"reference_reads\":"<<gs.reference_reads<<",\"reference_bind_ns\":"<<gs.reference_bind_ns
                 <<",\"packed_result\":"<<(packed?"true":"false")<<",\"host_result_bytes\":"<<gs.host_result_bytes<<",\"host_result_peak_bytes\":"<<gs.host_result_peak_bytes
                 <<",\"numeric_window\":"<<numeric_window<<",\"max_batch_blocks\":"<<gs.max_batch_blocks
                 <<",\"inverse_structurally_checked\":"<<gs.structurally_checked<<",\"oracle_ns\":"<<gs.oracle_ns<<",\"paired_experiment\":"<<(experiment?"true":"false")
                 <<",\"inverse_compared\":"<<gs.compared<<",\"inverse_failed_wire\":"<<gs.failed_wire
                 <<",\"placement\":\""<<(cpu_first?"cpu_first":"gpu_first")<<"\""
                 <<",\"compact_wire\":"<<(compact?"true":"false")
                 <<",\"fused_projections\":"<<gs.fused_projections<<",\"resident_projections\":"<<gs.resident_projections<<",\"host_publications\":"<<gs.host_publications
                 <<",\"persistent_backing\":"<<(persistent?"true":"false")
                 <<",\"backing_allocations\":"<<gs.backing_allocations
                 <<",\"backing_frees\":"<<gs.backing_frees
                 <<",\"backing_reuses\":"<<gs.backing_reuses
                 <<",\"backing_leases\":"<<gs.backing_leases
                 <<",\"backing_retirements\":"<<gs.backing_retirements
                 <<",\"backing_reserved_device\":"<<gs.backing_reserved_device
                 <<",\"backing_reserved_pinned\":"<<gs.backing_reserved_pinned
                 <<",\"backing_peak_device\":"<<gs.backing_peak_device
                 <<",\"backing_peak_pinned\":"<<gs.backing_peak_pinned
                 <<",\"backing_live_device\":"<<gs.backing_live_device
                 <<",\"backing_live_pinned\":"<<gs.backing_live_pinned
                 <<",\"cpu_inverse_batches\":"<<gs.cpu_batches<<",\"cpu_inverse_proofs\":"<<gs.cpu_proofs
                 <<",\"gpu_launches\":"<<gs.gpu_launches<<",\"gpu_proofs\":"<<gs.proofs<<",\"gpu_transfers\":"<<gs.transfers
                 <<",\"h2d\":"<<gs.h2d<<",\"d2h\":"<<gs.d2h<<",\"gpu_commits\":"<<gs.commits<<",\"gpu_retired\":"<<gs.retired
                 <<",\"peak_device_bytes\":"<<gs.peak_device_bytes<<",\"peak_pinned_bytes\":"<<gs.peak_pinned_bytes
                 <<",\"scratch_per_block\":"<<gs.scratch_per_block<<",\"gpu_wall_ns\":"<<gs.wall_ns
                 <<",\"retired_leases\":"<<retired<<",\"peak_resident_bytes\":"<<peak_resident<<",\"certificates\":"<<certificates<<",\"verified_no_change_windows\":"<<identities
                 <<",\"actual_mixed\":true}\n";
        write(std::string(argv[5])+"-key.ledger",key.canonical);write(std::string(argv[5])+"-key.proposals",key.proposals);write(std::string(argv[5])+"-key.tile",key.tile);
        auto ns=std::chrono::duration_cast<std::chrono::nanoseconds>(std::chrono::steady_clock::now()-start).count();
        Bytes ivf{'D','K','I','F'};put(ivf,0,2);put(ivf,32,2);ivf.insert(ivf.end(),{'A','V','0','1'});put(ivf,w,2);put(ivf,h,2);put(ivf,30,4);put(ivf,1,4);put(ivf,2,4);put(ivf,0,4);
        for(auto* z:{&key,&p}){put(ivf,z->packet.size(),4);put(ivf,z==&key?0:1,8);ivf.insert(ivf.end(),z->packet.begin(),z->packet.end());}
        Bytes recon=key.visible_recon;recon.insert(recon.end(),p.visible_recon.begin(),p.visible_recon.end());std::string prefix=argv[5];
        write(prefix+".ivf",ivf);write(prefix+".yuv",recon);write(prefix+".tile",p.tile);write(prefix+".ledger",p.canonical);write(prefix+".proposals",p.proposals);
        std::cout<<"{\"sb\":"<<p.sb<<",\"candidates\":"<<p.candidates<<",\"ac\":"<<p.ac<<",\"wall_ns\":"<<ns<<",\"prepared\":"<<p.prepared<<",\"conditional\":"<<p.conditional<<",\"reused\":"<<p.reused<<",\"runtime_jobs\":"<<p.runtime_jobs<<",\"runtime_peak\":"<<p.runtime_peak<<",\"runtime_bytes\":"<<p.runtime_bytes<<",\"registered_bytes\":"<<p.registered_bytes<<",\"peak_payload\":"<<p.peak_payload<<"}\n";
    }catch(const std::exception& e){std::cerr<<e.what()<<"\n";return 1;}
}
