#pragma once
// Test transport: real persistent host service thread, NOT CUDA or
// physical DMA. Completion is published only after the work returns.
#include "gav1/continuous.hpp"
#include <atomic>
#include <condition_variable>
#include <deque>
#include <exception>
#include <functional>
#include <mutex>
#include <stdexcept>
#include <thread>
namespace test_transport {
class Service {
    std::mutex m;std::condition_variable cv;std::deque<std::function<void()>> queue;
    bool stop{};std::thread worker;
    void loop(){
        std::unique_lock l(m);
        for(;;){
            cv.wait(l,[&]{return stop||!queue.empty();});
            if(queue.empty()&&stop)return;
            auto job=std::move(queue.front());queue.pop_front();l.unlock();job();l.lock();
        }
    }
public:
    Service():worker([this]{loop();}){}
    ~Service(){{std::lock_guard l(m);stop=true;cv.notify_all();}worker.join();}
    void enqueue(std::function<void()> f){std::lock_guard l(m);queue.push_back(std::move(f));cv.notify_one();}
};
class Event final:public gav1::ExternalEvent {
    Service& service;std::function<void()> fn,before;std::mutex m;std::condition_variable cv;
    bool submitted{},done{};std::exception_ptr error;
public:
    std::atomic<unsigned> retire_count{0};
    Event(Service& s,std::function<void()> f,std::function<void()> begin={}):service(s),fn(std::move(f)),before(std::move(begin)){}
    void start() override{
        if(submitted)throw std::logic_error("event reused");
        if(before)before();
        service.enqueue([this]{
            std::exception_ptr failure;try{fn();}catch(...){failure=std::current_exception();}
            std::lock_guard l(m);error=failure;done=true;cv.notify_all();
        });
        submitted=true;
    }
    bool ready() override{std::lock_guard l(m);if(error)std::rethrow_exception(error);return done;}
    void retire() noexcept override{
        if(submitted){std::unique_lock l(m);cv.wait(l,[&]{return done;});}
        ++retire_count;
    }
};
}
