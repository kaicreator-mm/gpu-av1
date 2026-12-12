#pragma once
// D01 scoped plan reuse. No runtime ledger, operation, backing or proof is cached.
#include <array>
#include <cstddef>
#include <cstdint>
#include <map>
#include <stdexcept>
#include <thread>
#include <utility>

namespace d01 {
template<class Key, class Plan, std::size_t Capacity=8>
class RegionPlanCache {
    static_assert(Capacity>0 && Capacity<=16);
    std::thread::id owner_=std::this_thread::get_id();
    std::map<Key,Plan> entries_;
    std::uint64_t hits_{}, misses_{};
    bool failed_{},closed_{};
    void check() const {
        if (owner_!=std::this_thread::get_id() || failed_ || closed_)
            throw std::logic_error("region plan session unavailable");
    }
public:
    RegionPlanCache()=default;
    RegionPlanCache(const RegionPlanCache&)=delete;
    RegionPlanCache& operator=(const RegionPlanCache&)=delete;
    template<class Build,class Execute>
    decltype(auto) run(const Key& key, Build&& build, Execute&& execute) {
        check();
        try {
            auto it=entries_.find(key);
            if (it==entries_.end()) {
                ++misses_;
                // No eviction, silent unbounded growth, or unadmitted fallback.
                if(entries_.size()==Capacity) throw std::logic_error("region plan cache capacity");
                it=entries_.emplace(key,std::forward<Build>(build)()).first;
            } else ++hits_;
            return std::forward<Execute>(execute)(std::as_const(it->second));
        } catch (...) {failed_=true;entries_.clear();throw;}
    }
    std::array<std::uint64_t,3> close() {
        check();
        std::array<std::uint64_t,3> out{hits_,misses_,entries_.size()};
        entries_.clear();closed_=true;return out;
    }
    bool failed() const noexcept{return failed_;}
};
}
