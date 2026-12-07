#pragma once
#include "hetero/contracts.hpp"
#include <functional>
#include <thread>
#include <stdexcept>
namespace hetero {
// Owner-side bridge for native asynchronous driver operations. The
// poll callback certifies actual device and host result visibility.
// Cancel is terminal: quiescence is not a successful operation proof.
class CudaCompletion final:public CompletionEvent {
    std::function<bool()> ready_,abort_;
    std::thread::id owner_=std::this_thread::get_id();
    EventStatus status_=EventStatus::pending;
    bool stopped_{},safe_{};
    bool stop()noexcept {
        if(stopped_)return safe_;
        if(owner_!=std::this_thread::get_id())return false;
        stopped_=true;
        try{safe_=abort_();}catch(...){safe_=false;}
        return safe_;
    }
public:
    CudaCompletion(const Operation& op,std::function<void()> launch,
                   std::function<bool()> ready,std::function<bool()> abort)
        :CompletionEvent(op),ready_(std::move(ready)),abort_(std::move(abort)){
        try{launch();}catch(...){status_=EventStatus::failed;stop();}
    }
    ~CudaCompletion()override{if(status_!=EventStatus::complete)quiesce();}
    EventStatus poll()override{
        if(owner_!=std::this_thread::get_id())throw std::logic_error("CUDA completion owner");
        if(status_==EventStatus::pending){
            try{if(ready_())status_=EventStatus::complete;}
            catch(...){status_=EventStatus::failed;stop();}
        }
        return status_;
    }
    bool quiesce()noexcept override{
        if(owner_!=std::this_thread::get_id())return false;
        if(status_==EventStatus::complete)return true;
        status_=EventStatus::failed;return stop();
    }
};
}
