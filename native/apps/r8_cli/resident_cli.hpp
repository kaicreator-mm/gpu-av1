#pragma once
#include "ordered_pair_stream.hpp"
#include "resident_metrics.hpp"
#include <sched.h>

namespace gav1::cli {
// Reuse host admission and the provider's existing bounded capacities.
// This is a read-only preflight, not a lease or physical qualification.
constexpr uint64_t mib=1024ULL*1024;
inline hetero::ResourceProfile resident_host_profile(
        const hetero::HostSnapshot& host,unsigned lanes){
    require(lanes>=1&&lanes<=resident_research_lane_cap,"resident lane count");
    hetero::HostPolicy policy{};
    policy.reserve_bytes=8*1024*mib;
    policy.ceilings[hetero::Resource::host_bytes]=lanes*256*mib;
    policy.ceilings[hetero::Resource::cpu_lanes]=lanes;
    policy.ceilings[hetero::Resource::task_slots]=policy.ceilings[hetero::Resource::event_slots]=8;
    auto profile=hetero::admit_host(host,policy);
    require(profile.cpu_ids.size()==lanes&&
            profile.admitted[hetero::Resource::host_bytes]>=lanes*256*mib&&
            profile.admitted[hetero::Resource::cpu_lanes]>=lanes,"resident host credits");
    return profile;
}
// The caller is the already admitted physical diagnostic owner. Existing
// PanelHost/exclusive lease remains outside this native codec hot path.
// Never call this from the ordinary CPU CLI or use preflight as authority.
inline hetero::GroupRunReceipt resident_stream(
        size_t pairs,unsigned lanes,unsigned w,unsigned h,const char* algorithm,
        const char* cubin,PairReader read,PairSink sink,bool lightweight_raster=false,ResidentStreamMetrics* metrics=nullptr){
    require(pairs>=lanes&&lanes>=1&&lanes<=resident_research_lane_cap&&pairs<=360&&
            ((w==1920&&h==1080)||(w==640&&h==384))&&algorithm&&*algorithm&&
            cubin&&*cubin&&bool(read)&&bool(sink),"resident stream inputs");
    const auto started=MetricClock::now();
    auto host=hetero::discover_host(1);
    auto profile=resident_host_profile(host,lanes);
    const auto cpus=profile.cpu_ids;
    // Existing shared-assets, asynchronous event fusion and resident
    // ingress path; no new resource capacities or scheduling mechanism.
    auto context=std::make_shared<ResidentNumericContext>(
        lanes,lanes*256*mib,lanes*64*mib,lanes*16*mib,true,cubin,true,true,true,true);
    try {
        auto receipt=resident_pairs(pairs,lanes,w,h,algorithm,context,cubin,
            [&](size_t lane){
                cpu_set_t only;CPU_ZERO(&only);CPU_SET(cpus.at(lane),&only);
                require(sched_setaffinity(0,sizeof(only),&only)==0,"resident lane affinity");
                auto snapshot=hetero::discover_host(1);
                auto admitted=resident_host_profile(snapshot,1);
                require(admitted.cpu_ids.front()==cpus.at(lane),"resident lane identity");
                return std::make_pair(std::move(snapshot),std::move(admitted));
            },std::move(read),[&](size_t item,PersistentPair&& r){
                if(metrics)metrics->add(r);
                const auto t=MetricClock::now();sink(item,std::move(r));
                if(metrics)metrics->sink_ns+=metric_ns(t);
            },lightweight_raster);
        require(!context->failed()&&context->close(),"resident context close");
        const auto pool=context->pool_stats();
        const auto assets=context->asset_stats();
        const auto events=context->event_fused_stats();
        require(pool.closed&&!pool.live&&!pool.quarantined&&
                pool.allocations==pool.frees&&pool.borrows==pool.returns&&
                !pool.device_bytes&&!pool.pinned_bytes,"resident pool retirement");
        require(assets.module_loads==1&&assets.module_unloads==1&&
                assets.table_uploads==1&&assets.table_frees==1,"resident asset retirement");
        require(events.groups&&events.requests==events.completed&&
                !events.failed&&!events.unsafe&&events.proved_groups==events.groups,
                "resident event retirement");
        if(metrics)metrics->finish(pairs,events,metric_ns(started));
        return receipt;
    }catch(...){context->close();throw;}
}
}
