#pragma once
#include <cstdint>
#include <ctime>
#include <vector>
#include <ostream>
#include <stdexcept>
namespace hetero {
// Single writer per lane; read/export only after all producers quiesce.
// No allocation, lock, IO or provider synchronization on the record path.
enum class HpmKind:uint8_t{inject,ready,submit,producer_proof,release_submit,final_proof,finished,park,wake,worker_begin,worker_end,policy};
inline uint64_t hpm_clock(clockid_t clock=CLOCK_MONOTONIC) noexcept{
    timespec t{};if(clock_gettime(clock,&t))return 0;
    return uint64_t(t.tv_sec)*1000000000ULL+uint64_t(t.tv_nsec);
}
class PerformanceMonitor{
    struct Event{uint64_t ns,task,value;HpmKind kind;};
    struct Lane{std::vector<Event> events;uint64_t dropped{};};
    std::vector<Lane> lanes_;
public:
    PerformanceMonitor(size_t owner_capacity,size_t workers,size_t worker_capacity){
        if(!owner_capacity||owner_capacity>262144||workers>64||worker_capacity>32768)throw std::logic_error("HPM bounds");
        lanes_.resize(workers+1);lanes_[0].events.reserve(owner_capacity);
        for(size_t i=1;i<lanes_.size();++i)lanes_[i].events.reserve(worker_capacity);
    }
    void record(size_t lane,uint64_t task,HpmKind kind,uint64_t value=0)noexcept{
        // Caller binds one writer to each lane for entire monitor lifetime.
        if(lane>=lanes_.size())return;
        auto& l=lanes_[lane];
        if(l.events.size()==l.events.capacity()){++l.dropped;return;}
        auto t=hpm_clock();if(!t){++l.dropped;return;}
        l.events.push_back({t,task,value,kind});
    }
    uint64_t dropped()const noexcept{uint64_t n=0;for(auto& l:lanes_)n+=l.dropped;return n;}
    uint64_t size()const noexcept{uint64_t n=0;for(auto& l:lanes_)n+=l.events.size();return n;}
    uint64_t capacity_bytes()const noexcept{uint64_t n=0;for(auto& l:lanes_)n+=l.events.capacity()*sizeof(Event);return n;}
    void csv(std::ostream& out)const{
        out<<"lane,ns,task,kind,value\n";
        for(size_t i=0;i<lanes_.size();++i)for(auto e:lanes_[i].events)
            out<<i<<','<<e.ns<<','<<e.task<<','<<unsigned(e.kind)<<','<<e.value<<'\n';
        if(!out)throw std::runtime_error("HPM export");
    }
};
}
