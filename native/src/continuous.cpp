#include "gav1/continuous.hpp"
#include <algorithm>
#include <condition_variable>
#include <exception>
#include <mutex>
#include <stdexcept>
#include <thread>
namespace gav1 {
struct Continuous::Impl {
    enum State {empty,queued,running,computed,committing};
    struct Slot {uint64_t id{};State state{empty};Job job{};};
    std::vector<Slot> slots;
    size_t cap,bytes{},running_count{};
    uint64_t next{1},head{1};
    mutable std::mutex m;std::condition_variable cv;
    std::vector<std::thread> workers;
    bool stop{},in_commit{};
    std::exception_ptr error;
    ContinuousStats s;
    static size_t checked(size_t c){if(!c||c>4096)throw std::invalid_argument("slot bound");return c;}
    Impl(size_t n,size_t c,size_t b):slots(checked(c)),cap(b){
        if(!n||n>32||!c||c>4096||!b)throw std::invalid_argument("continuous bounds");
        try{for(size_t i=0;i<n;i++)workers.emplace_back([this]{worker();});}
        catch(...){shutdown();throw;}
    }
    ~Impl(){shutdown();}
    void shutdown() noexcept{
        {std::lock_guard l(m);stop=true;cv.notify_all();}
        for(auto& t:workers)if(t.joinable())t.join();
    }
    Slot& at(uint64_t id){return slots[(id-1)%slots.size()];}
    bool ready(Slot& x){
        if(x.state!=queued)return false;
        for(auto e:x.job.deps){
            if(e.ticket<head)continue;
            if(e.after==ReadyAfter::committed)return false;
            auto& d=at(e.ticket);
            if(d.id!=e.ticket||(d.state!=computed&&d.state!=committing))return false;
        }
        return true;
    }
    Slot* pick(){
        for(uint64_t id=head;id<next;++id){auto& x=at(id);if(ready(x))return &x;}
        return nullptr;
    }
    void worker(){
        std::unique_lock l(m);
        for(;;){
            cv.wait(l,[&]{return stop||(!error&&pick());});
            if(stop)return;
            auto* x=pick();x->state=running;++running_count;
            s.peak_running=std::max(s.peak_running,running_count);
            l.unlock();std::exception_ptr failure;
            try{x->job.compute();}catch(...){failure=std::current_exception();}
            l.lock();--running_count;
            x->state=computed;
            if(failure){if(!error)error=failure;}else ++s.computed;
            cv.notify_all();
        }
    }
    void check(){if(error)std::rethrow_exception(error);if(in_commit)throw std::logic_error("reentrant owner");}
    bool submit(Job&& j,uint64_t& ticket){
        std::unique_lock l(m);
        if(error)cv.wait(l,[&]{return running_count==0;});
        check();
        if(!j.compute||!j.commit||!j.bytes||j.bytes>cap||j.deps.size()>slots.size()||next==UINT64_MAX)throw std::invalid_argument("job bounds");
        for(size_t i=0;i<j.deps.size();i++){
            auto e=j.deps[i];
            if(!e.ticket||e.ticket>=next||(e.after!=ReadyAfter::computed&&e.after!=ReadyAfter::committed))throw std::invalid_argument("dependency");
            for(size_t k=0;k<i;k++)if(j.deps[k].ticket==e.ticket)throw std::invalid_argument("duplicate dependency");
        }
        if(next-head==slots.size()||j.bytes>cap-bytes){++s.backpressure;return false;}
        auto& x=at(next);x.id=next;x.job=std::move(j);x.state=queued;bytes+=x.job.bytes;
        ticket=next++;++s.admitted;s.peak_live=std::max(s.peak_live,size_t(next-head));s.peak_bytes=std::max(s.peak_bytes,bytes);
        cv.notify_all();return true;
    }
    bool progress(bool wait){
        std::unique_lock l(m);if(in_commit)throw std::logic_error("reentrant owner");
        auto fail=[&]{if(error){cv.wait(l,[&]{return running_count==0;});std::rethrow_exception(error);}};
        fail();if(head==next)return false;
        if(wait)cv.wait(l,[&]{return error||at(head).state==computed;});
        fail();auto& x=at(head);if(x.state!=computed)return false;
        x.state=committing;in_commit=true;l.unlock();std::exception_ptr failure;
        try{x.job.commit();}catch(...){failure=std::current_exception();}
        l.lock();in_commit=false;
        if(failure&&!error)error=failure;
        fail();bytes-=x.job.bytes;x.job={};x.state=empty;++head;++s.committed;cv.notify_all();return true;
    }
};
Continuous::Continuous(size_t n,size_t c,size_t b):p(std::make_unique<Impl>(n,c,b)){}
Continuous::~Continuous()=default;
bool Continuous::submit(Job&& j,uint64_t& t){return p->submit(std::move(j),t);}
bool Continuous::progress(bool w){return p->progress(w);}
void Continuous::drain(){while(progress(true)){}}
void Continuous::cancel(){
    std::unique_lock l(p->m);
    if(p->in_commit)throw std::logic_error("reentrant owner");
    if(!p->error)p->error=std::make_exception_ptr(std::runtime_error("cancelled"));
    p->cv.notify_all();p->cv.wait(l,[&]{return p->running_count==0;});
}
ContinuousStats Continuous::stats()const{std::lock_guard l(p->m);return p->s;}
bool Continuous::poisoned()const{std::lock_guard l(p->m);return bool(p->error);}
}
