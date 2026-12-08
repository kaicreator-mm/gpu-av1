#include "hetero/cpu_provider.hpp"
#include <algorithm>
#include <condition_variable>
#include <limits>
#include <mutex>
#include <sched.h>
#include <set>
#include <stdexcept>
#include <thread>
namespace hetero {
namespace {
void need(bool b,const char* m){if(!b)throw std::logic_error(m);}
struct State {
    std::mutex m;std::condition_variable cv;EventStatus status=EventStatus::pending;
    void finish(EventStatus s){
        {std::lock_guard lock(m);status=s;}cv.notify_all();
    }
};
class CpuEvent final:public CompletionEvent {
    std::shared_ptr<State> state_;
public:
    CpuEvent(const Operation& op,std::shared_ptr<State> s):CompletionEvent(op),state_(std::move(s)){}
    EventStatus poll() override {std::lock_guard lock(state_->m);return state_->status;}
    bool quiesce()noexcept override{
        std::unique_lock lock(state_->m);state_->cv.wait(lock,[&]{return state_->status!=EventStatus::pending;});return true;
    }
    ~CpuEvent()override{quiesce();}
};
}
struct CpuProvider::Impl {
    struct Slot {
        bool active{};size_t implementation{};
        std::vector<DataAccess> accesses;std::vector<std::byte> payload;
        std::shared_ptr<State> state;
    };
    const std::thread::id owner=std::this_thread::get_id();
    CpuLimits limits;std::vector<CpuImplementation> implementations;std::shared_ptr<CompletionSignal> signal;
    mutable std::mutex m;std::condition_variable ready,started_cv,completed_cv;
    uint64_t epoch{};
    std::vector<Slot> slots;std::vector<size_t> queue;size_t head{},tail{},queued{},active{},started{};
    std::vector<std::thread> workers;bool stop{},startup_error{};CpuStats stats;
    void owner_only()const{need(std::this_thread::get_id()==owner,"CPU provider owner");}
    Impl(const ResourceProfile& p,CpuLimits l,std::vector<CpuImplementation> handlers,std::shared_ptr<CompletionSignal> s):limits(l),implementations(std::move(handlers)),signal(std::move(s)){
        need(p.snapshot&&p.admitted.valid()&&p.admitted[Resource::cpu_lanes]&&
             p.cpu_ids.size()==p.admitted[Resource::cpu_lanes]&&l.slots&&l.payload_bytes&&l.accesses&&
             l.slots<=p.admitted[Resource::task_slots]&&l.slots<=p.admitted[Resource::event_slots],"CPU provider admission");
        // Bound copied descriptor storage using the caller's host envelope.
        // Worker stacks, handler scratch and output storage are separate
        // resource charges owned by the composing runtime/codec.
        auto cap=p.admitted[Resource::host_bytes];
        need(l.payload_bytes<=cap/l.slots&&l.accesses<=cap/l.slots/sizeof(DataAccess)&&
             l.payload_bytes<=cap/l.slots-l.accesses*sizeof(DataAccess),"CPU descriptor budget");
        cpu_set_t allowed;CPU_ZERO(&allowed);need(sched_getaffinity(0,sizeof allowed,&allowed)==0,"CPU affinity");
        std::set<int> cpus;
        for(int c:p.cpu_ids)need(c>=0&&c<CPU_SETSIZE&&CPU_ISSET(c,&allowed)&&cpus.insert(c).second,"CPU lane identity");
        std::set<Id> ids;
        for(const auto& h:implementations)need(h.id&&bool(h.execute)&&ids.insert(h.id).second,"CPU implementation");
        need(!implementations.empty(),"empty CPU implementations");
        slots.resize(l.slots);queue.resize(l.slots);
        for(auto& s:slots){s.accesses.reserve(l.accesses);s.payload.reserve(l.payload_bytes);}
        workers.reserve(p.cpu_ids.size());
        try{
            for(int c:p.cpu_ids)workers.emplace_back([this,c]{loop(c);});
            std::unique_lock lock(m);started_cv.wait(lock,[&]{return started==workers.size();});
            need(!startup_error,"CPU worker pinning");
            stats.workers=workers.size();
        }catch(...){shutdown();throw;}
    }
    void shutdown()noexcept{
        {std::lock_guard lock(m);stop=true;}ready.notify_all();
        for(auto& t:workers)if(t.joinable())t.join();
    }
    ~Impl(){shutdown();}
    void loop(int cpu)noexcept{
        cpu_set_t mask;CPU_ZERO(&mask);CPU_SET(cpu,&mask);
        bool pinned=sched_setaffinity(0,sizeof mask,&mask)==0;
        {std::lock_guard lock(m);startup_error|=!pinned;++started;}started_cv.notify_one();
        if(!pinned)return;
        for(;;){
            size_t index;
            {std::unique_lock lock(m);ready.wait(lock,[&]{return stop||queued;});
             if(!queued)return;
             index=queue[head];head=(head+1)%queue.size();--queued;}
            auto& slot=slots[index];
            auto result=EventStatus::complete;
            try{implementations[slot.implementation].execute(cpu,slot.accesses,slot.payload);}
            catch(...){result=EventStatus::failed;}
            std::shared_ptr<State> state;
            // No descriptor or backing data access after this boundary.
            {std::lock_guard lock(m);state=std::move(slot.state);slot.accesses.clear();slot.payload.clear();
             slot.active=false;--active;
             if(result==EventStatus::complete)++stats.completed;else ++stats.failed;}
            state->finish(result);
            {std::lock_guard lock(m);++epoch;}completed_cv.notify_one();
            if(signal)signal->notify(CompletionKind::cpu);
        }
    }
};
CpuProvider::CpuProvider(const ResourceProfile& p,CpuLimits l,std::vector<CpuImplementation> h,std::shared_ptr<CompletionSignal> s):impl_(std::make_unique<Impl>(p,l,std::move(h),std::move(s))){}
CpuProvider::~CpuProvider()=default;
bool CpuProvider::available()const{
    impl_->owner_only();std::lock_guard lock(impl_->m);return !impl_->stop&&impl_->active<impl_->slots.size();
}
std::unique_ptr<CompletionEvent> CpuProvider::submit(const Submission& s){
    auto& p=*impl_;p.owner_only();
    need(s.accesses.size()<=p.limits.accesses&&s.payload.size()<=p.limits.payload_bytes,"CPU descriptor size");
    for(const auto& a:s.accesses)need(a.data.session&&a.data.object&&a.data.version&&a.bytes&&a.offset<=UINT64_MAX-a.bytes,"CPU access range");
    auto h=std::find_if(p.implementations.begin(),p.implementations.end(),[&](const auto& x){return x.id==s.implementation;});
    need(h!=p.implementations.end(),"unknown CPU implementation");
    auto state=std::make_shared<State>();
    std::unique_lock lock(p.m);
    need(!p.stop&&p.active<p.slots.size(),"CPU capacity");
    auto pos=std::find_if(p.slots.begin(),p.slots.end(),[](const auto& x){return !x.active;});
    auto index=size_t(pos-p.slots.begin());need(index<p.slots.size(),"CPU slot accounting");
    auto& slot=*pos;slot.accesses.assign(s.accesses.begin(),s.accesses.end());slot.payload.assign(s.payload.begin(),s.payload.end());
    // All throwing preparation precedes event binding and queue publication.
    auto event=std::make_unique<CpuEvent>(s.operation,state);
    slot.implementation=size_t(h-p.implementations.begin());slot.state=std::move(state);slot.active=true;
    p.queue[p.tail]=index;p.tail=(p.tail+1)%p.queue.size();++p.queued;++p.active;
    ++p.stats.submitted;p.stats.peak_active=std::max(p.stats.peak_active,p.active);
    lock.unlock();p.ready.notify_one();return event;
}
uint64_t CpuProvider::completion_epoch()const{impl_->owner_only();std::lock_guard lock(impl_->m);return impl_->epoch;}
void CpuProvider::wait_completion(uint64_t after){impl_->owner_only();std::unique_lock lock(impl_->m);impl_->completed_cv.wait(lock,[&]{return impl_->epoch!=after;});}
CpuStats CpuProvider::stats()const{impl_->owner_only();std::lock_guard lock(impl_->m);return impl_->stats;}
}
