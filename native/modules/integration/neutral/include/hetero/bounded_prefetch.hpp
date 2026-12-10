#pragma once
#include <algorithm>
#include <chrono>
#include <condition_variable>
#include <cstddef>
#include <cstdint>
#include <exception>
#include <functional>
#include <mutex>
#include <span>
#include <stdexcept>
#include <thread>
#include <vector>
namespace hetero {
struct PrefetchStats {
    uint64_t allocated_bytes{},loaded{},consumed{},peak_occupied{},peak_readers{},read_ns{},wait_ns{};
    bool cancelled{},failed{};
};
// Single ordered producer, bounded reusable buffers, indexed consumers.
// A consumer may use its immutable span only within the synchronous callback.
// Cancellation wakes all waiters; a loading or borrowed slot is never reused.
class BoundedPrefetch {
    enum class State {empty,loading,ready,reading};
    struct Slot {std::vector<uint8_t> data;std::size_t index{};State state=State::empty;};
    using Clock=std::chrono::steady_clock;
    std::size_t count_,extent_;
    std::vector<Slot> slots_;
    std::function<void(std::size_t,std::span<uint8_t>)> read_;
    std::function<void()> enter_;
    mutable std::mutex mutex_;
    std::condition_variable cv_;
    PrefetchStats stats_;
    std::exception_ptr error_;
    uint64_t occupied_{},readers_{};
    bool producer_done_{};
    std::vector<bool> claimed_;
    std::jthread producer_;
    static uint64_t ns(Clock::time_point t){return std::chrono::duration_cast<std::chrono::nanoseconds>(Clock::now()-t).count();}
    void fail(std::exception_ptr e){
        std::lock_guard lock(mutex_);if(!error_)error_=e;stats_.failed=true;stats_.cancelled=true;cv_.notify_all();
    }
    void produce() noexcept{
        try{
            if(enter_)enter_();
            for(std::size_t i=0;i<count_;++i){
                auto& s=slots_[i%slots_.size()];
                {
                    std::unique_lock lock(mutex_);cv_.wait(lock,[&]{return stats_.cancelled||s.state==State::empty;});
                    if(stats_.cancelled)break;
                    s.index=i;s.state=State::loading;++occupied_;stats_.peak_occupied=std::max(stats_.peak_occupied,occupied_);
                }
                auto start=Clock::now();read_(i,s.data);
                {
                    std::lock_guard lock(mutex_);stats_.read_ns+=ns(start);++stats_.loaded;
                    s.state=State::ready;cv_.notify_all();if(stats_.cancelled)break;
                }
            }
        }catch(...){fail(std::current_exception());}
        std::lock_guard lock(mutex_);producer_done_=true;cv_.notify_all();
    }
public:
    BoundedPrefetch(std::size_t count,std::size_t extent,std::size_t buffers,uint64_t budget,
        std::function<void(std::size_t,std::span<uint8_t>)> read,std::function<void()> enter={})
        :count_(count),extent_(extent),read_(std::move(read)),enter_(std::move(enter)){
        if(!count||count>65536||!extent||!buffers||buffers>count||buffers>64||buffers>budget/extent||!read_)throw std::invalid_argument("prefetch admission");
        slots_.resize(buffers);for(auto& s:slots_)s.data.resize(extent_);claimed_.resize(count_);
        stats_.allocated_bytes=buffers*uint64_t(extent_);
        producer_=std::jthread([this]{produce();});
    }
    BoundedPrefetch(const BoundedPrefetch&)=delete;
    BoundedPrefetch& operator=(const BoundedPrefetch&)=delete;
    ~BoundedPrefetch(){cancel();if(producer_.joinable())producer_.join();}
    void cancel(){std::lock_guard lock(mutex_);stats_.cancelled=true;cv_.notify_all();}
    void with_item(std::size_t i,const std::function<void(std::span<const uint8_t>)>& use){
        if(i>=count_||!use)throw std::invalid_argument("prefetch consumer scope");
        auto& s=slots_[i%slots_.size()];
        {
            std::unique_lock lock(mutex_);
            if(claimed_[i])throw std::logic_error("prefetch duplicate claim");
            claimed_[i]=true;
            auto start=Clock::now();cv_.wait(lock,[&]{return stats_.cancelled||producer_done_||(s.state==State::ready&&s.index==i);});
            stats_.wait_ns+=ns(start);
            if(error_)std::rethrow_exception(error_);
            if(stats_.cancelled)throw std::runtime_error("prefetch cancelled");
            if(s.state!=State::ready||s.index!=i)throw std::logic_error("prefetch missing item");
            s.state=State::reading;++readers_;stats_.peak_readers=std::max(stats_.peak_readers,readers_);
        }
        try{use(s.data);}catch(...){
            {std::lock_guard lock(mutex_);s.state=State::empty;--occupied_;--readers_;
             if(!error_)error_=std::current_exception();
             stats_.failed=true;stats_.cancelled=true;cv_.notify_all();}
            throw;
        }
        {
            std::lock_guard lock(mutex_);s.state=State::empty;--occupied_;--readers_;++stats_.consumed;cv_.notify_all();
        }
    }
    // Called after consumers join. Never join a producer blocked on a full ring.
    PrefetchStats finish(bool successful){
        {
            std::lock_guard lock(mutex_);
            if(!successful||stats_.consumed!=count_){stats_.cancelled=true;cv_.notify_all();}
        }
        if(producer_.joinable())producer_.join();
        std::lock_guard lock(mutex_);
        if(readers_)throw std::logic_error("prefetch consumers still active");
        if(successful&&(stats_.failed||stats_.cancelled||occupied_||stats_.loaded!=count_||stats_.consumed!=count_))throw std::runtime_error("prefetch incomplete");
        return stats_;
    }
};
}
