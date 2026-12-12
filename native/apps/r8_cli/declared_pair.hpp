#pragma once
#include "gav1/inter_semantic.hpp"
#include "gav1/mixed_raster.hpp"
#include "gav1/resident_numeric.hpp"
#include <algorithm>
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
} // namespace gav1::cli
