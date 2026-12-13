#pragma once
#include "gav1/key_encoder.hpp"
#include <stdexcept>
#include <functional>
namespace gav1::cli {
// Actual closed GOP reference ownership. Reuse the native codec's
// per-frame frontier and numeric batch callback. No new neutral compiler,
// no physical Session P->P transition or device residency claim.
using FrameReader=std::function<std::vector<uint8_t>(unsigned)>;
using FrameSink=std::function<void(unsigned,const KeyOutput&)>;
struct ContinuousReferenceReceipt {
    unsigned frames{},references{};
    uint64_t reference_bytes{},sb{},numeric_groups{},windows{},commits{};
};
inline ContinuousReferenceReceipt continuous_reference_gop(unsigned w,unsigned h,unsigned count,
        const char* algorithm,FrameReader read,FrameSink sink,
        const InverseBatchExecutor& inverse={},unsigned group=0,
        const NumericBatchExecutor& numeric={},const IntraAnalysisExecutor& intra={},
        const InterFrontierRunner& provider={},bool diagnostics=true){
    auto need=[](bool b,const char* m){if(!b)throw std::runtime_error(m);};
    need(count>=1&&count<=120&&((w==640&&h==384)||(w==1920&&h==1080))&&algorithm&&*algorithm&&bool(read)&&bool(sink),"continuous GOP inputs");
    need((!group&&!inverse&&!numeric)||( (group==2||group==4||(numeric&&group==8))&&bool(inverse)!=bool(numeric)),"continuous numeric group scope");
    const size_t extent=size_t(w)*h*3/2;
    std::vector<uint8_t> reference;
    ContinuousReferenceReceipt r;
    for(unsigned i=0;i<count;++i){
        auto raw=read(i);need(raw.size()==extent,"continuous source extent");
        bool imported=false;
        const auto before=r.commits;
        auto runner=[&](const InterFrontier& f){
            ++r.windows;
            need(!f.tasks.empty(),"continuous actual frontier");
            if(f.tasks.front().stage==InterStage::prepare){
                unsigned refs=0;
                for(const auto& b:f.bindings)if(b.role==CodecBuffer::visible_reference){
                    ++refs;need(i>0&&!b.writer&&!b.output&&b.input.data()==reference.data()&&
                        b.bytes==extent&&b.input.size()==extent,"continuous actual previous backing");
                }
                need(!imported&&refs==unsigned(i>0),"continuous reference import");
                imported=i>0;
            }
            if(f.numeric_group)++r.numeric_groups;
            if(provider)provider(f);
            else{
                need(!numeric&&!intra,"external device provider required");
                if(f.numeric_group)f.numeric_group();
                for(auto& task:f.tasks){
                    if(!f.numeric_group||task.stage!=InterStage::numeric)task.run();
                    if(task.commit)task.commit();
                }
            }
            for(auto& task:f.tasks)if(task.commit)++r.commits;
        };
        KeyOutput out;
        if(i==0)out=encode_key_declared(w,h,raw,algorithm,runner,diagnostics,intra);
        else{
            need(reference.size()==extent,"continuous prior reference");
            out=encode_global_p_declared(w,h,raw,reference,algorithm,runner,diagnostics,true,inverse,InverseResultMode::full,group,numeric);
            need(imported&&r.commits-before==out.sb,"continuous P retirement");
            ++r.references;r.reference_bytes+=extent;
        }
        need(out.visible_recon.size()==extent&&!out.packet.empty()&&out.packet.size()<=50000,"continuous output extent");
        r.sb+=out.sb;
        // Sink receives a borrowed immutable output; the actual published
        // visible reconstruction becomes the sole next-frame reference.
        // Caller writes only private output until whole GOP retirement.
        sink(i,out);
        reference=std::move(out.visible_recon);++r.frames;
    }
    need(r.frames==count&&r.references==count-1,"continuous GOP retirement");
    return r;
}
}
