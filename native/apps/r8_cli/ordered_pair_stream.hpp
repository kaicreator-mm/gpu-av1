#pragma once
#include "declared_pair.hpp"
#include "hetero/bounded_group.hpp"
#include <condition_variable>
#include <mutex>
#include <functional>
#include <utility>

namespace gav1::cli {
// Measured 3-lane candidate retained; one additional shared-context lane
// is an explicit research capacity, not a selected default.
inline constexpr unsigned resident_research_lane_cap=4;
// Codec-specific ordered retirement on the existing bounded group runner.
// Every worker owns at most one pair until retirement; no second dispatch
// queue, unbounded spool, or cross-thread device ownership.
template<class Result,class Enter,class Encode,class Commit,class Leave>
hetero::GroupRunReceipt ordered_pairs(size_t pairs,size_t lanes,Enter enter,
                                    Encode encode,Commit commit,Leave leave) {
    std::mutex mutex;
    std::condition_variable ready;
    size_t next=0;
    bool cancelled=false;
    auto cancel=[&]{
        {std::lock_guard lock(mutex);cancelled=true;}
        ready.notify_all();
    };
    auto report=hetero::run_bounded_group(pairs,lanes,
        [&](size_t lane){try{enter(lane);}catch(...){cancel();throw;}},
        [&](size_t lane,size_t item){
            try {
                Result result=encode(lane,item);
                std::unique_lock lock(mutex);
                ready.wait(lock,[&]{return cancelled||next==item;});
                require(!cancelled,"ordered pair cancelled");
                // Private output only. Final publication is caller-owned
                // and permitted only after all lane teardown succeeds.
                commit(item,std::move(result));
                ++next;
                lock.unlock();ready.notify_all();
            }catch(...){cancel();throw;}
        },
        [&](size_t lane){try{leave(lane);}catch(...){cancel();throw;}});
    if(report.error)std::rethrow_exception(report.error);
    require(!report.failed&&!cancelled&&report.completed==pairs&&next==pairs&&
            report.peak_active<=lanes&&!report.cleanup_failures,"ordered pair terminal");
    return report;
}

// Physical entry seam. A separately admitted owner supplies the existing
// shared context and lane factory/affinity. No CUDA context is opened by
// this stream helper, and no physical dispatch is authorized by it.
struct ResidentLane {
    hetero::HostSnapshot host;
    hetero::ResourceProfile profile;
    std::unique_ptr<ResidentNumericSession> session;
};
using LaneAdmission=std::function<std::pair<hetero::HostSnapshot,hetero::ResourceProfile>(size_t)>;
using PairInput=std::pair<std::vector<uint8_t>,std::vector<uint8_t>>;
using PairReader=std::function<PairInput(size_t)>;
using PairSink=std::function<void(size_t,PersistentPair&&)>;
inline hetero::GroupRunReceipt resident_pairs(
        size_t pairs,size_t lanes,unsigned w,unsigned h,const char* algorithm,
        const std::shared_ptr<ResidentNumericContext>& context,
        const char* cubin,LaneAdmission admission,PairReader read,PairSink sink,bool lightweight_raster=false) {
    require(context&&!context->failed()&&cubin&&*cubin&&bool(admission)&&bool(read)&&bool(sink),
            "resident stream admitted context");
    require(pairs>=lanes&&lanes>=1&&lanes<=resident_research_lane_cap&&pairs<=360&&
            ((w==1920&&h==1080)||(w==640&&h==384)),"resident stream extent");
    std::vector<ResidentLane> owners(lanes);
    auto report=ordered_pairs<PersistentPair>(pairs,lanes,
        [&](size_t lane){
            auto& o=owners[lane];
            auto [host,profile]=admission(lane);
            require(profile.cpu_ids.size()==1,"resident stream lane owner");
            o.host=std::move(host);o.profile=std::move(profile);
            o.session=std::make_unique<ResidentNumericSession>(cubin,o.host,o.profile,
                ResidentNumericStrategy::intra_anchor_analysis,context);
        },
        [&](size_t lane,size_t item){
            auto& o=owners[lane];
            require(!context->failed()&&o.session&&!o.session->failed(),"resident stream poison");
            const auto start=std::chrono::steady_clock::now();
            auto [a,b]=read(item);
            const auto read_ns=std::chrono::duration_cast<std::chrono::nanoseconds>(std::chrono::steady_clock::now()-start).count();
            const size_t bytes=size_t(w)*h*3/2;
            require(a.size()==bytes&&b.size()==bytes,"resident stream input");
            auto result=encode_resident_pair(item+1,w,h,a,b,algorithm,*o.session,
                o.host,o.profile,context->resident_input(),lightweight_raster);
            result.read_ns=read_ns;return result;
        },std::move(sink),
        [&](size_t lane){
            auto& p=owners[lane].session;
            if(p){const bool ok=p->close();p.reset();require(ok,"resident stream lane close");}
        });
    require(!context->failed()&&context->peak_lanes()<=lanes,"resident stream context retirement");
    // Context is shared with the admission owner; that owner must close it
    // successfully before publishing the private stream.
    return report;
}
}
