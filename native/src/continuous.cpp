#include "gav1/continuous.hpp"
#include <algorithm>
#include <chrono>
#include <condition_variable>
#include <exception>
#include <mutex>
#include <stdexcept>
#include <thread>
namespace gav1 {
struct Continuous::Impl {
    enum State {empty,queued,running,external_running,finishing,computed,committing};
    struct Slot {uint64_t id{};State state{empty};Job job{};};
    std::vector<Slot> slots;
    size_t cap,bytes{},running_count{},external_count{};
    uint64_t next{1},head{1};
    mutable std::mutex m;std::condition_variable cv;
    std::vector<std::thread> workers;
    bool stop{},in_owner_callback{};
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
        // Owner joins the provider before its callback/storage can be freed.
        for(auto& x:slots)if(x.state==external_running){x.job.external->retire();x.state=computed;}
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
        for(uint64_t id=head;id<next;++id){auto& x=at(id);if(!x.job.external&&ready(x))return &x;}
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
    void check_owner(){if(in_owner_callback)throw std::logic_error("reentrant owner");}
    void quiesce(std::unique_lock<std::mutex>& l){
        cv.notify_all();cv.wait(l,[&]{return running_count==0;});
        // A partially submitted operation also owns its memory until retire.
        for(auto& x:slots)if(x.state==external_running){
            in_owner_callback=true;l.unlock();x.job.external->retire();l.lock();in_owner_callback=false;
            x.state=computed;--external_count;
        }
    }
    void fail(std::unique_lock<std::mutex>& l){
        if(error){quiesce(l);std::rethrow_exception(error);}
    }
    template<class F>void owner_call(std::unique_lock<std::mutex>& l,F fn){
        in_owner_callback=true;l.unlock();std::exception_ptr failure;
        try{fn();}catch(...){failure=std::current_exception();}
        l.lock();in_owner_callback=false;
        if(failure&&!error)error=failure;
        fail(l);
    }
    void service(std::unique_lock<std::mutex>& l){
        // All ready events may be outstanding at once, even behind an
        // earlier CPU/commit ticket. No wait inside a CPU worker.
        for(uint64_t id=head;id<next;++id){
            auto& x=at(id);
            if(x.job.external&&ready(x)){
                x.state=external_running;++external_count;++s.external_started;
                s.peak_external=std::max(s.peak_external,external_count);
                owner_call(l,[&]{x.job.external->start();});
            }
        }
        for(uint64_t id=head;id<next;++id){
            auto& x=at(id);
            if(x.state!=external_running)continue;
            bool done=false;++s.external_polls;
            owner_call(l,[&]{done=x.job.external->ready();});
            if(done){
                // ready is a completion proof, retire releases provider
                // resources but must not invalidate the job's output.
                in_owner_callback=true;l.unlock();x.job.external->retire();l.lock();in_owner_callback=false;
                x.state=finishing;--external_count;fail(l);
                if(x.job.on_completed)owner_call(l,[&]{x.job.on_completed();});
                x.state=computed;++s.computed;++s.external_completed;cv.notify_all();
            }
        }
    }
    bool submit(Job&& j,uint64_t& ticket){
        std::unique_lock l(m);check_owner();fail(l);
        if((j.on_completed&&!j.external)||bool(j.compute)==bool(j.external)||!j.commit||!j.bytes||j.bytes>cap||j.deps.size()>slots.size()||next==UINT64_MAX)throw std::invalid_argument("job bounds");
        for(size_t i=0;i<j.deps.size();i++){
            auto e=j.deps[i];
            if(!e.ticket||e.ticket>=next||(e.after!=ReadyAfter::computed&&e.after!=ReadyAfter::committed))throw std::invalid_argument("dependency");
            for(size_t k=0;k<i;k++)if(j.deps[k].ticket==e.ticket)throw std::invalid_argument("duplicate dependency");
        }
        if(j.external)for(uint64_t id=head;id<next;++id)
            if(at(id).job.external==j.external)throw std::invalid_argument("duplicate live external event");
        if(next-head==slots.size()||j.bytes>cap-bytes){++s.backpressure;return false;}
        auto& x=at(next);x.id=next;x.job=std::move(j);x.state=queued;bytes+=x.job.bytes;
        ticket=next++;++s.admitted;s.peak_live=std::max(s.peak_live,size_t(next-head));s.peak_bytes=std::max(s.peak_bytes,bytes);
        cv.notify_all();return true;
    }
    bool progress(bool wait){
        std::unique_lock l(m);check_owner();fail(l);if(head==next)return false;
        for(;;){
            service(l);fail(l);auto& x=at(head);
            if(x.state==computed){
                x.state=committing;owner_call(l,[&]{x.job.commit();});
                bytes-=x.job.bytes;x.job={};x.state=empty;++head;++s.committed;cv.notify_all();return true;
            }
            if(!wait)return false;
            // Provider events cannot signal this CV. Poll with a bounded
            // sleep; CPU completions still wake the owner immediately.
            if(external_count)cv.wait_for(l,std::chrono::microseconds(200));
            else cv.wait(l,[&]{
                if(error||at(head).state==computed)return true;
                for(uint64_t id=head;id<next;++id){auto& y=at(id);if(y.job.external&&ready(y))return true;}
                return false;
            });
        }
    }
};
Continuous::Continuous(size_t n,size_t c,size_t b):p(std::make_unique<Impl>(n,c,b)){}
Continuous::~Continuous()=default;
bool Continuous::submit(Job&& j,uint64_t& t){return p->submit(std::move(j),t);}
bool Continuous::progress(bool w){return p->progress(w);}
void Continuous::drain(){while(progress(true)){}}
void Continuous::cancel(){
    std::unique_lock l(p->m);p->check_owner();
    if(!p->error)p->error=std::make_exception_ptr(std::runtime_error("cancelled"));
    p->quiesce(l);
}
ContinuousStats Continuous::stats()const{std::lock_guard l(p->m);return p->s;}
bool Continuous::poisoned()const{std::lock_guard l(p->m);return bool(p->error);}
}
