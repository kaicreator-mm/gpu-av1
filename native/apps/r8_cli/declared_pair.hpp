#pragma once
#include "gav1/inter_semantic.hpp"
#include "owner_raster.hpp"
#include "gav1/mixed_raster.hpp"
#include "gav1/resident_numeric.hpp"
#include <algorithm>
#include <chrono>
#include <memory>
#include <stdexcept>

namespace gav1::cli {
struct DeclaredPair {
    DeclaredGopOutput output;
    uint64_t windows{},numeric{},commits{};
    ResidentNumericStats device{};
};
inline void require(bool ok,const char* m){if(!ok)throw std::runtime_error(m);}

// Reuse the codec-owned VersionedGop and inherited provider. No new
// context creation or physical admission: a future qualified owner supplies
// an already admitted GPU session + host profile. Default CLI uses CPU only.
inline DeclaredPair encode_pair(
        uint64_t session,unsigned w,unsigned h,CodecBytes a,CodecBytes b,
        const char* algorithm,
        std::unique_ptr<ResidentNumericSession> gpu={},
        const hetero::HostSnapshot* host=nullptr,
        const hetero::ResourceProfile* profile=nullptr) {
    require(bool(gpu)==bool(host)&&bool(gpu)==bool(profile),"declared provider scope");
    DeclaredPair r;
    bool bound=false;
    NumericBatchExecutor batch;
    if(gpu)batch=[&](auto regions){return gpu->execute(regions);};
    try {
        r.output=encode_ip_declared(session,w,h,a,b,algorithm,
          [&](const hetero::SemanticWindow& window,const InterFrontier& f,std::span<const hetero::Id> ids){
            require(window.required_predecessor==r.windows&&ids.size()==f.tasks.size(),"declared window order");
            if(f.split_rd){
                require(gpu&&f.numeric_group&&f.tasks.front().stage==InterStage::numeric,"resident raster scope");
                if(!bound){gpu->bind(w,h,f.bindings);bound=true;}
                auto receipt=execute_mixed_raster(window,f,ids,*host,*profile);
                r.numeric+=receipt.numeric_bodies;
                r.commits+=receipt.rd.normative_commits;
            }else{
                require(!f.numeric_group&&!f.intra_prepare,"unexpected provider callback");
                // The existing graph owns dependencies. Its deterministic
                // topological order is used without building another graph.
                require(window.graph.topological_order.size()==ids.size(),"declared task extent");
                for(auto id:window.graph.topological_order){
                    auto it=std::find(ids.begin(),ids.end(),id);
                    require(it!=ids.end(),"declared task identity");
                    const auto& task=f.tasks[size_t(it-ids.begin())];
                    require(!task.commit,"unexpected separate commit");
                    task.run();
                    if(task.stage==InterStage::numeric)++r.numeric;
                    if(task.stage==InterStage::rd_context)++r.commits;
                }
            }
            ++r.windows;
          },bool(gpu),{},InverseResultMode::full,gpu?4u:0u,batch);
        require(r.output.published_frames==2&&r.output.reference_imports==1&&
                r.output.generations==r.windows&&r.numeric==r.output.inter.sb&&
                r.commits==r.output.inter.sb,"declared pair retirement");
        if(gpu){
            require(bound&&!gpu->failed()&&gpu->close(),"resident provider close");
            r.device=gpu->stats();
            require(r.device.regions==r.output.inter.native_unique&&r.device.batches>0,"resident numeric accounting");
        }
        return r;
    }catch(...){
        if(gpu)gpu->close();
        throw;
    }
}
// A lane is supplied by the existing physical admission owner, stays on
// its owning CPU/thread, and retains the same backing across closed GOPs.
// The caller closes the session and shared context at terminal retirement.
// Never construct a device or broaden its credits from a codec callback.
struct PersistentPair {
    DeclaredGopOutput output;
    ResidentNumericStats key{},inter{};
    ResidentNumericLifecycle lifecycle{};
    uint64_t windows{},commits{},numeric{},read_ns{},pair_ns{},preload_ns{};
};
inline PersistentPair encode_resident_pair(
        uint64_t session,unsigned w,unsigned h,CodecBytes a,CodecBytes b,
        const char* algorithm,ResidentNumericSession& lane,
        const hetero::HostSnapshot& host,const hetero::ResourceProfile& profile,
        bool resident_input,bool lightweight_raster=false) {
    require(!lane.failed()&&profile.cpu_ids.size()==1,"persistent lane admission");
    PersistentPair r;
    using Clock=std::chrono::steady_clock;
    const auto started=Clock::now();
    const auto before=lane.lifecycle();
    bool key_bound=false,inter_bound=false;
    NumericBatchExecutor numeric=[&](auto regions){
        require(inter_bound,"inter provider binding");
        return lane.execute(regions);
    };
    IntraAnalysisExecutor intra=[&](auto regions){
        require(key_bound&&!inter_bound,"intra provider binding");
        return lane.execute_intra(regions);
    };
    try {
        if(resident_input){const auto t=Clock::now();lane.preload(w,h,a,b);
            r.preload_ns=std::chrono::duration_cast<std::chrono::nanoseconds>(Clock::now()-t).count();}
        r.output=encode_ip_declared(session,w,h,a,b,algorithm,
          [&](const hetero::SemanticWindow& window,const InterFrontier& f,std::span<const hetero::Id> ids){
            require(!f.tasks.empty()&&window.required_predecessor==r.windows&&ids.size()==f.tasks.size(),"persistent window order");
            const auto stage=f.tasks.front().stage;
            if(stage==InterStage::numeric||stage==InterStage::intra_rd){
                if(f.split_rd){
                    require(key_bound&&f.numeric_group,"persistent inter scope");
                    if(!inter_bound){r.key=lane.begin_inter(w,h,f.bindings);inter_bound=true;}
                    if(lightweight_raster){auto receipt=owner_raster(window,f,ids,host,profile);r.numeric+=receipt.numeric;r.commits+=receipt.commits;}
                    else{auto receipt=execute_mixed_raster(window,f,ids,host,profile);r.numeric+=receipt.numeric_bodies;r.commits+=receipt.rd.normative_commits;}
                }else{
                    require(!inter_bound,"persistent intra phase");
                    if(f.intra_prepare){
                        if(!key_bound){lane.bind(w,h,f.bindings);key_bound=true;}
                        f.intra_prepare();
                    }
                    if(lightweight_raster)owner_raster(window,f,ids,host,profile);
                    else execute_cpu_raster(window,f,ids,host,profile);
                }
            }else{
                require(window.graph.topological_order.size()==ids.size(),"persistent host extent");
                for(auto id:window.graph.topological_order){
                    auto it=std::find(ids.begin(),ids.end(),id);
                    require(it!=ids.end(),"persistent host task");
                    const auto& task=f.tasks[size_t(it-ids.begin())];
                    require(!task.commit,"unexpected host commit");
                    task.run();
                }
            }
            ++r.windows;
          },true,{},InverseResultMode::full,4,numeric,intra);
        require(key_bound&&inter_bound&&!lane.failed()&&r.output.published_frames==2&&
                r.output.reference_imports==1&&r.output.generations==r.windows&&
                r.numeric==r.output.inter.sb&&r.commits==r.output.inter.sb,"persistent pair retirement");
        r.inter=lane.seal_inter_for_next_gop();r.lifecycle=lane.lifecycle();
        require(r.lifecycle.sealed_gops==before.sealed_gops+1&&
                r.key.regions==r.output.key.native_unique&&r.inter.regions==r.output.inter.native_unique&&
                r.key.batches&&r.inter.batches,"persistent numeric accounting");
        if(before.sealed_gops)require(r.lifecycle.reuses>before.reuses,"persistent backing reuse");
        if(resident_input){
            const uint64_t extent=uint64_t(w)*((h+63)/64*64)*3/2;
            require(r.key.early_h2d==2*extent&&r.inter.early_h2d==extent&&
                    r.key.early_uploads==1&&r.inter.early_uploads==1,"persistent ingress accounting");
        }
        r.pair_ns=std::chrono::duration_cast<std::chrono::nanoseconds>(Clock::now()-started).count();
        return r;
    }catch(...){lane.close();throw;}
}
} // namespace gav1::cli
