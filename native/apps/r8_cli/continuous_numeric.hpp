#pragma once
#include "continuous_reference.hpp"
#include "resident_cli.hpp"
namespace gav1::cli {
// Reuse existing per-frame physical sessions under one shared context.
// Frames are never treated as independent GOPs. Each new P session binds
// the actual previous reconstruction. Static tables and pool allocations
// persist across frames; source/reference residency does NOT.
struct ContinuousNumericReceipt {
    ContinuousReferenceReceipt codec{};
    PhaseMetrics key{},inter{};
    unsigned sessions{},closed{};
};
inline ContinuousNumericReceipt continuous_numeric_gop(unsigned w,unsigned h,unsigned count,
        const char* algorithm,const char* cubin,const hetero::HostSnapshot& host,
        const hetero::ResourceProfile& profile,const std::shared_ptr<ResidentNumericContext>& context,
        FrameReader read,FrameSink sink,bool diagnostics=true){
    require(context&&!context->failed()&&!context->resident_input()&&context->pooled()&&
        context->shared_assets()&&context->event_fused()&&profile.cpu_ids.size()==1&&
        sched_getcpu()==profile.cpu_ids.front()&&cubin&&*cubin,"continuous numeric admitted context");
    require(bool(read)&&bool(sink),"continuous numeric callbacks");
    ContinuousNumericReceipt r;
    std::unique_ptr<ResidentNumericSession> session;
    bool bound=false,intra_frame=false;
    NumericBatchExecutor numeric=[&](auto regions){
        require(session&&bound&&!intra_frame,"continuous P numeric scope");return session->execute(regions);
    };
    IntraAnalysisExecutor intra=[&](auto regions){
        require(session&&bound&&intra_frame,"continuous I numeric scope");return session->execute_intra(regions);
    };
    try{
        r.codec=continuous_reference_gop(w,h,count,algorithm,
            [&](unsigned i){
                require(!session&&r.closed==i&&!context->failed(),"continuous session predecessor");
                auto raw=read(i);
                intra_frame=i==0;bound=false;
                session=std::make_unique<ResidentNumericSession>(cubin,host,profile,
                    intra_frame?ResidentNumericStrategy::intra_anchor_analysis:ResidentNumericStrategy::reference,context);
                ++r.sessions;return raw;
            },
            [&](unsigned i,const KeyOutput& out){
                require(session&&bound&&!session->failed()&&session->close(),"continuous session retirement");
                auto s=session->stats();
                require(s.batches&&s.regions==out.native_unique&&s.pool_uploads==1&&
                    !s.early_uploads&&!s.early_h2d,"continuous frame work");
                (intra_frame?r.key:r.inter).add(s);session.reset();++r.closed;
                sink(i,out);
            },{},4,numeric,intra,
            [&](const InterFrontier& f){
                require(session&&!session->failed()&&!context->failed(),"continuous provider");
                const auto stage=f.tasks.front().stage;
                if(stage==InterStage::numeric||stage==InterStage::intra_rd){
                    require(intra_frame?bool(f.intra_prepare)&&!f.numeric_group:
                        bool(f.numeric_group)&&f.split_rd&&!f.intra_prepare,"continuous raster kind");
                    if(!bound){session->bind(w,h,f.bindings);bound=true;}
                    if(f.intra_prepare)f.intra_prepare();
                    if(f.numeric_group)f.numeric_group();
                }else require(!f.numeric_group&&!f.intra_prepare,"continuous host frontier");
                for(auto& t:f.tasks){
                    if(!f.numeric_group||t.stage!=InterStage::numeric)t.run();
                    if(t.commit)t.commit();
                }
            },diagnostics);
        require(!session&&r.closed==r.sessions&&r.sessions==count&&r.key.batches&&
            (count==1||r.inter.batches)&&!context->failed(),"continuous numeric GOP retirement");
        return r;
    }catch(...){if(session)session->close();throw;}
}
}
