#include "hetero/host_pool.hpp"
#include <limits>
#include <new>
#include <stdexcept>
namespace hetero {
namespace {constexpr size_t alignment=64;void need(bool b,const char* m){if(!b)throw std::logic_error(m);}}
struct HostPool::State {
    size_t stride,bytes,count;
    std::byte* data{};
    mutable std::mutex mutex;
    std::vector<size_t> free;
    State(size_t n,size_t b):stride((b+alignment-1)/alignment*alignment),bytes(b),count(n){
        free.reserve(n);for(size_t i=n;i>0;--i)free.push_back(i-1);
        data=static_cast<std::byte*>(::operator new(stride*n,std::align_val_t(alignment)));
    }
    ~State(){::operator delete(data,std::align_val_t(alignment));}
};
HostPool::HostPool(const ResourceProfile& p,size_t n,size_t b){
    need(p.snapshot&&p.admitted.valid()&&n&&b&&b<=SIZE_MAX-(alignment-1),"host pool shape");
    auto stride=(b+alignment-1)/alignment*alignment;
    need(stride<=SIZE_MAX/n&&stride*n<=p.admitted[Resource::host_bytes],"host pool authority");
    state_=std::make_shared<State>(n,b);
}
HostPool::Lease::Lease(std::shared_ptr<State> s,size_t i):state_(std::move(s)),index_(i){}
HostPool::Lease::~Lease(){std::lock_guard lock(state_->mutex);state_->free.push_back(index_);}
std::span<std::byte> HostPool::Lease::bytes()const noexcept{return {state_->data+index_*state_->stride,state_->bytes};}
std::shared_ptr<HostPool::Lease> HostPool::acquire(){
    // Allocate lease/control block before removing capacity. Destruction
    // must not occur while holding the pool mutex.
    std::unique_lock lock(state_->mutex);
    if(state_->free.empty())return {};
    auto i=state_->free.back();state_->free.pop_back();lock.unlock();
    // If allocation of the shared control block fails, shared_ptr deletes
    // the newly constructed lease; if new Lease fails restore manually.
    Lease* lease=nullptr;
    try{lease=new Lease(state_,i);}
    catch(...){std::lock_guard restore(state_->mutex);state_->free.push_back(i);throw;}
    return std::shared_ptr<Lease>(lease);
}
size_t HostPool::reserved_bytes()const noexcept{return state_->stride*state_->count;}
size_t HostPool::live()const{std::lock_guard lock(state_->mutex);return state_->count-state_->free.size();}
}
