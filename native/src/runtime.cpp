#include "gav1/runtime.hpp"
#include <algorithm>
#include <condition_variable>
#include <exception>
#include <mutex>
#include <stdexcept>
#include <thread>
#include <vector>
namespace gav1 {
RuntimeStats run_ready_graph(const std::vector<RuntimeTask>& tasks,size_t workers,size_t cap){
    if(tasks.empty()||tasks.size()>cap||cap>4096||!workers||workers>32)throw std::invalid_argument("runtime bounds");
    size_t n=tasks.size();workers=std::min(workers,n);
    std::vector<std::vector<uint32_t>> children(n);
    std::vector<size_t> pending(n);
    std::vector<uint32_t> queue;queue.reserve(n);
    for(size_t i=0;i<n;i++){
        if(!tasks[i].compute||!tasks[i].commit)throw std::invalid_argument("callback");
        for(auto d:tasks[i].dependencies){
            // Topological index is part of the explicit task contract.
            if(d>=i||std::count(tasks[i].dependencies.begin(),tasks[i].dependencies.end(),d)!=1)throw std::invalid_argument("dependency");
            children[d].push_back(i);++pending[i];
        }
        if(!pending[i])queue.push_back(i);
    }
    RuntimeStats stats;stats.tasks=n;stats.workers=workers;stats.completion_order.reserve(n);stats.commit_order.reserve(n);
    std::mutex m;std::condition_variable cv;size_t head=0,inflight=0,finished=0;bool stop=false;
    std::exception_ptr error;
    auto fail=[&](std::exception_ptr e){if(!error)error=e;stop=true;cv.notify_all();};
    auto worker=[&]{
        while(true){
            uint32_t i;
            {std::unique_lock l(m);cv.wait(l,[&]{return stop||head<queue.size()||finished==n;});
            if(stop||finished==n)return;
            i=queue[head++];++inflight;stats.peak_in_flight=std::max(stats.peak_in_flight,inflight);}
            try{tasks[i].compute();}
            catch(...){std::lock_guard l(m);--inflight;fail(std::current_exception());return;}
            {std::lock_guard l(m);--inflight;++finished;stats.completion_order.push_back(i);
             if(!stop)for(auto c:children[i])if(--pending[c]==0)queue.push_back(c);
             cv.notify_all();}
        }
    };
    std::vector<std::thread> threads;threads.reserve(workers);
    try{for(size_t i=0;i<workers;i++)threads.emplace_back(worker);}
    catch(...){std::lock_guard l(m);fail(std::current_exception());}
    for(auto& t:threads)t.join();
    if(error)std::rethrow_exception(error);
    if(finished!=n)throw std::logic_error("incomplete graph");
    // Barrier at end of bounded window; no per-task wait. No commit
    // occurs if any compute failed. Commit failure poisons caller state;
    // previously committed entries cannot be rolled back by this runtime.
    for(uint32_t i=0;i<n;i++){tasks[i].commit();stats.commit_order.push_back(i);}
    return stats;
}
}
