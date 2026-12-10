#pragma once
#include <algorithm>
#include <cstddef>
#include <cstdint>
#include <exception>
#include <functional>
#include <mutex>
#include <stdexcept>
#include <thread>
#include <vector>
namespace hetero {
// Capacity is a safety ceiling, not a performance-optimal lane count.
// Budgets are supplied by the admitted hardware/host authority.
struct GroupCapacity {
    std::size_t work{}, requested{}, cpu_lanes{}, provider_lanes{};
    uint64_t host{}, device{}, pinned{}, host_per_lane{}, device_per_lane{}, pinned_per_lane{};
};
inline std::size_t bounded_group_lanes(const GroupCapacity& c) noexcept {
    if (!c.host_per_lane || !c.device_per_lane || !c.pinned_per_lane) return 0;
    auto n=std::min({c.work,c.requested,c.cpu_lanes,c.provider_lanes});
    for(auto b:{c.host/c.host_per_lane,c.device/c.device_per_lane,c.pinned/c.pinned_per_lane})
        if(b<n)n=static_cast<std::size_t>(b);
    return n;
}
struct GroupRunReceipt {
    std::size_t started{},completed{},peak_active{},cleanup_failures{};
    bool failed{};
    std::exception_ptr error;
};
// Independent work items; no semantic publication or implicit retry.
// Failure is latched under the same mutex as dispatch. Already-admitted
// work is joined, and caller may publish only a successful full receipt.
inline GroupRunReceipt run_bounded_group(std::size_t work,std::size_t lanes,
    const std::function<void(std::size_t)>& enter,
    const std::function<void(std::size_t,std::size_t)>& execute,
    const std::function<void(std::size_t)>& leave={}) {
    if(!work||!lanes||lanes>work||!enter||!execute)throw std::invalid_argument("group scope");
    GroupRunReceipt r;
    std::mutex mutex;
    std::size_t next=0,active=0;
    auto fail=[&](std::exception_ptr e){
        std::lock_guard lock(mutex);
        if(!r.failed){r.failed=true;r.error=e;}
    };
    auto loop=[&](std::size_t lane){
        try{enter(lane);}catch(...){fail(std::current_exception());return;}
        for(;;){
            std::size_t item;
            {
                std::lock_guard lock(mutex);
                if(r.failed||next==work)return;
                item=next++;++r.started;++active;
                r.peak_active=std::max(r.peak_active,active);
            }
            try{
                execute(lane,item);
                std::lock_guard lock(mutex);
                --active;++r.completed;
            }catch(...){
                std::lock_guard lock(mutex);
                --active;
                if(!r.failed){r.failed=true;r.error=std::current_exception();}
                return;
            }
        }
    };
    auto worker=[&](std::size_t lane){
        loop(lane);
        // Resource teardown runs on the owning worker even after failure.
        if(leave)try{leave(lane);}catch(...){
            std::lock_guard lock(mutex);++r.cleanup_failures;
            if(!r.failed){r.failed=true;r.error=std::current_exception();}
        }
    };
    std::vector<std::jthread> workers;
    try{
        workers.reserve(lanes);
        for(std::size_t i=0;i<lanes;++i)workers.emplace_back(worker,i);
    }catch(...){fail(std::current_exception());}
    workers.clear(); // all work/cleanup joined before the receipt is read
    if(active||(!r.failed&&(r.started!=work||r.completed!=work)))
        throw std::logic_error("group terminal invariant");
    return r;
}
}
