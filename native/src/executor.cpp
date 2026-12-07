#include "gav1/executor.hpp"
#include <algorithm>
#include <condition_variable>
#include <exception>
#include <mutex>
#include <stdexcept>
#include <thread>
namespace gav1 {
struct Executor::Impl {
    struct Window {
        const std::vector<ExecutionTask>& tasks;
        std::vector<std::vector<uint32_t>> computed,committed;
        std::vector<size_t> pending;
        std::vector<uint32_t> ready;
        std::vector<bool> done;
        size_t head{},inflight{};
        RuntimeStats stats;
        std::exception_ptr error;
        explicit Window(const std::vector<ExecutionTask>& t,size_t workers):tasks(t),computed(t.size()),committed(t.size()),pending(t.size()),done(t.size()){
            ready.reserve(t.size());stats.tasks=t.size();stats.workers=workers;
            stats.completion_order.reserve(t.size());stats.commit_order.reserve(t.size());
            for(size_t i=0;i<t.size();++i){
                if(!t[i].work.compute||!t[i].work.commit)throw std::invalid_argument("callback");
                auto edges=[&](const auto& ds,auto& targets){
                    for(auto d:ds){
                        if(d>=i||std::count(ds.begin(),ds.end(),d)!=1)throw std::invalid_argument("dependency");
                        targets[d].push_back(i);++pending[i];
                    }
                };
                edges(t[i].work.dependencies,computed);edges(t[i].committed_dependencies,committed);
                if(!pending[i])ready.push_back(i);
            }
        }
        void unlock(const std::vector<uint32_t>& children){
            for(auto i:children)if(--pending[i]==0)ready.push_back(i);
        }
    };
    size_t cap;
    mutable std::mutex m;
    std::condition_variable cv;
    std::vector<std::thread> threads;
    Window* w{};
    bool stopping{},poison{};
    Impl(size_t n,size_t c):cap(c){
        if(!n||n>32||!c||c>4096)throw std::invalid_argument("executor bounds");
        threads.reserve(n);
        try{for(size_t i=0;i<n;i++)threads.emplace_back([this]{worker();});}
        catch(...){shutdown();throw;}
    }
    void shutdown() noexcept{
        {std::lock_guard l(m);stopping=true;cv.notify_all();}
        for(auto& t:threads)if(t.joinable())t.join();
    }
    ~Impl(){shutdown();}
    void worker(){
        while(true){
            std::unique_lock l(m);
            cv.wait(l,[&]{return stopping||(w&&!w->error&&w->head<w->ready.size());});
            if(stopping)return;
            auto* active=w;auto i=active->ready[active->head++];
            ++active->inflight;active->stats.peak_in_flight=std::max(active->stats.peak_in_flight,active->inflight);
            l.unlock();
            std::exception_ptr err;
            try{active->tasks[i].work.compute();}catch(...){err=std::current_exception();}
            l.lock();--active->inflight;
            if(err){if(!active->error)active->error=err;}
            else{
                active->done[i]=true;active->stats.completion_order.push_back(i);
                if(!active->error)active->unlock(active->computed[i]);
            }
            cv.notify_all();
        }
    }
    RuntimeStats run(const std::vector<ExecutionTask>& t){
        if(t.empty()||t.size()>cap)throw std::invalid_argument("window bound");
        Window local(t,threads.size());
        std::unique_lock l(m);
        if(poison||w)throw std::logic_error("executor poisoned or busy");
        w=&local;cv.notify_all();
        for(uint32_t i=0;i<t.size();i++){
            cv.wait(l,[&]{return local.error||local.done[i];});
            if(local.error)break;
            // Only the submitting thread changes contextual state. A
            // failure can occur concurrently; no rollback of prior commit.
            l.unlock();std::exception_ptr err;
            try{t[i].work.commit();}catch(...){err=std::current_exception();}
            l.lock();
            if(err){if(!local.error)local.error=err;break;}
            local.stats.commit_order.push_back(i);
            if(local.error)break;
            local.unlock(local.committed[i]);cv.notify_all();
        }
        // Never destroy a window while a worker is still using it.
        cv.wait(l,[&]{return local.inflight==0;});
        w=nullptr;cv.notify_all();
        if(local.error){poison=true;std::rethrow_exception(local.error);}
        return std::move(local.stats);
    }
};
Executor::Executor(size_t n,size_t c):impl_(std::make_unique<Impl>(n,c)){}
Executor::~Executor()=default;
RuntimeStats Executor::run(const std::vector<ExecutionTask>& t){return impl_->run(t);}
bool Executor::poisoned()const noexcept{std::lock_guard l(impl_->m);return impl_->poison;}
}
