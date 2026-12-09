#include "bounded_backing_pool.hpp"
#include <array>
#include <atomic>
#include <barrier>
#include <cstdlib>
#include <cstring>
#include <iostream>
#include <thread>
using namespace hetero;
void need(bool x){if(!x)throw std::runtime_error("contract");}
uint64_t alloc(PoolSpace,uint64_t n){return reinterpret_cast<std::uintptr_t>(std::malloc(n));}
bool release(PoolSpace,uint64_t p){std::free(reinterpret_cast<void*>(static_cast<std::uintptr_t>(p)));return true;}
int main(){
    BoundedBackingPool pool(256,128,8,alloc,release);
    auto a=pool.borrow(PoolSpace::device,64,1);need(!a.reused);
    auto b=pool.borrow(PoolSpace::pinned,32,1);need(!b.reused);
    need(!pool.give_back(a,2,true)&&!pool.close(true));
    need(pool.give_back(a,1,true)&&pool.give_back(b,1,true));
    auto c=pool.borrow(PoolSpace::device,64,2);
    need(c.reused&&c.handle==a.handle&&c.ticket!=a.ticket&&!pool.give_back(a,1,true));
    need(pool.give_back(c,2,true));
    std::barrier gate(4);std::atomic<unsigned> count{};
    std::array<std::jthread,4> threads;
    for(unsigned i=0;i<4;++i)threads[i]=std::jthread([&,i]{
        for(unsigned j=0;j<100;++j){
            auto x=pool.borrow(PoolSpace::device,64,i+10);
            auto y=pool.borrow(PoolSpace::pinned,32,i+10);
            std::memset(reinterpret_cast<void*>(static_cast<std::uintptr_t>(x.handle)),int(i+1),64);
            gate.arrive_and_wait();
            auto* data=reinterpret_cast<unsigned char*>(static_cast<std::uintptr_t>(x.handle));
            for(unsigned k=0;k<64;++k)need(data[k]==i+1);
            need(pool.give_back(x,i+10,true)&&pool.give_back(y,i+10,true));
            ++count;
        }
    });
    for(auto& t:threads)t.join();
    auto s=pool.stats();need(count==400&&s.allocations==8&&s.live==0&&s.borrows==803&&s.returns==803&&s.reuses==795&&s.cross_owner_reuses>0&&s.peak_device==256&&s.peak_pinned==128);
    bool exhausted=false;try{pool.borrow(PoolSpace::device,65,3);}catch(const std::runtime_error&){exhausted=true;}need(exhausted);
    need(!pool.close(false)&&pool.close(true)&&pool.close(true));
    s=pool.stats();need(s.frees==8&&s.device_bytes==0&&s.pinned_bytes==0);
    BoundedBackingPool quarantine(64,64,2,alloc,release);
    auto q=quarantine.borrow(PoolSpace::pinned,64,1);
    need(quarantine.give_back(q,1,false)&&!quarantine.close(false));
    bool denied=false;try{quarantine.borrow(PoolSpace::pinned,64,2);}catch(const std::runtime_error&){denied=true;}need(denied);
    need(quarantine.close(true)&&quarantine.stats().quarantined==1&&quarantine.stats().failed&&quarantine.stats().frees==1);
    BoundedBackingPool fail(64,64,2,[](auto,auto){return uint64_t{0};},release);
    bool noalloc=false;try{fail.borrow(PoolSpace::device,64,1);}catch(const std::runtime_error&){noalloc=true;}
    need(noalloc&&fail.stats().allocations==0&&fail.close(true));
    BoundedBackingPool cleanup(64,64,2,[](auto,auto){return uint64_t{1};},[](auto,auto){return false;});
    auto z=cleanup.borrow(PoolSpace::device,64,1);need(cleanup.give_back(z,1,true)&&!cleanup.close(true)&&!cleanup.close(true)&&cleanup.stats().failed);
    std::cout<<"400 concurrent tasks, 803 borrows/returns, 8 allocations, 795 reuses, stale/owner/budget/quarantine/allocation/cleanup checks PASS\n";
}
