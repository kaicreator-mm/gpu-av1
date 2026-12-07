#include "hetero/host_pool.hpp"
#include <limits>
#include <new>
#include <stdexcept>
#include <sys/mman.h>
#include <unistd.h>
#include <system_error>
#include <cerrno>
namespace hetero {
namespace {constexpr size_t alignment=64;void need(bool b,const char* m){if(!b)throw std::logic_error(m);}}
struct HostPool::State {
    size_t stride,bytes,count;
    std::byte* data{};
    mutable std::mutex mutex;
    std::vector<size_t> free;
    HostMemory kind;
    State(size_t n,size_t b,size_t step,HostMemory k):stride(step),bytes(b),count(n),kind(k){
        free.reserve(n);for(size_t i=n;i>0;--i)free.push_back(i-1);
        if(kind==HostMemory::ordinary){
            data=static_cast<std::byte*>(::operator new(stride*n,std::align_val_t(alignment)));
        }else{
            // Own dedicated pages: lock/unlock cannot affect unrelated
            // allocations sharing a malloc page. Never fall back silently.
            void* mem=mmap(nullptr,stride*n,PROT_READ|PROT_WRITE,MAP_PRIVATE|MAP_ANONYMOUS,-1,0);
            if(mem==MAP_FAILED)throw std::system_error(errno,std::generic_category(),"host pool mmap");
            if(mlock(mem,stride*n)!=0){
                int err=errno;munmap(mem,stride*n);
                throw std::system_error(err,std::generic_category(),"host pool mlock");
            }
            data=static_cast<std::byte*>(mem);
        }
    }
    ~State(){
        if(kind==HostMemory::ordinary)::operator delete(data,std::align_val_t(alignment));
        else {munlock(data,stride*count);munmap(data,stride*count);}
    }
};
HostPool::HostPool(const ResourceProfile& p,size_t n,size_t b,HostMemory kind){
    need(p.snapshot&&p.admitted.valid()&&n&&b,"host pool shape");
    size_t align=alignment;
    if(kind==HostMemory::page_locked){
        long page=sysconf(_SC_PAGESIZE);need(page>0,"page size");align=size_t(page);
    }else need(kind==HostMemory::ordinary,"host pool kind");
    need(b<=SIZE_MAX-(align-1),"host pool alignment");
    auto stride=(b+align-1)/align*align;
    need(stride<=SIZE_MAX/n&&stride*n<=p.admitted[Resource::host_bytes],"host pool authority");
    if(kind==HostMemory::page_locked)
        need(stride*n<=p.admitted[Resource::pinned_bytes],"page lock authority");
    state_=std::make_shared<State>(n,b,stride,kind);
}
HostPool::Lease::Lease(std::shared_ptr<State> s,size_t i):state_(std::move(s)),index_(i){}
HostPool::Lease::~Lease(){std::lock_guard lock(state_->mutex);state_->free.push_back(index_);}
std::span<std::byte> HostPool::Lease::bytes()const noexcept{return {state_->data+index_*state_->stride,state_->bytes};}
std::shared_ptr<HostPool::Lease> HostPool::acquire(){
    // Reserve a free slot, then allocate its lease outside the mutex.
    // On allocation failure restore exactly once.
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
size_t HostPool::pinned_bytes()const noexcept{return state_->kind==HostMemory::page_locked?reserved_bytes():0;}
size_t HostPool::live()const{std::lock_guard lock(state_->mutex);return state_->count-state_->free.size();}
}
