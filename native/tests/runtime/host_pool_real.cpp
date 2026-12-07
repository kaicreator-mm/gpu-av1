#include "hetero/host_pool.hpp"
#include "hetero/host_profile.hpp"
#include "hetero/cpu_runtime.hpp"
#include <fstream>
#include <iostream>
#include <stdexcept>
#include <string>
#include <sys/resource.h>
#include <unistd.h>
using namespace hetero;
void need(bool b,const char* m){if(!b)throw std::runtime_error(m);}
template<class F>void rejects(F f){bool yes=false;try{f();}catch(const std::logic_error&){yes=true;}need(yes,"expected denial");}
uint64_t locked(){
    std::ifstream in("/proc/self/status");std::string key,line;
    while(in>>key){if(key=="VmLck:"){uint64_t kb;need(bool(in>>kb),"VmLck");return kb*1024;}std::getline(in,line);}
    throw std::runtime_error("VmLck unavailable");
}
int main(){try{
    HostPolicy policy{};policy.ceilings[Resource::cpu_lanes]=1;policy.ceilings[Resource::host_bytes]=64*1024*1024;
    policy.ceilings[Resource::task_slots]=policy.ceilings[Resource::event_slots]=2;policy.reserve_bytes=256*1024*1024;
    auto p=admit_host(discover_host(1),policy);
    need(p.admitted[Resource::cpu_lanes]&&p.admitted[Resource::host_bytes]>=32*1024*1024,"host resource authority");
    auto before=locked();long page=sysconf(_SC_PAGESIZE);need(page>0,"page size");uint64_t bytes=2*uint64_t(page);
    rejects([&]{HostPool deny(p,2,page,HostMemory::page_locked);});
    need(locked()==before,"denied allocation unchanged");
    struct rlimit limit{};need(getrlimit(RLIMIT_MEMLOCK,&limit)==0,"lock limit");
    // Bounded host-only experiment, explicit grant of two pages under
    // actual memory envelope and OS lock limit. No CUDA/pinned DMA claim.
    if(limit.rlim_cur!=RLIM_INFINITY&&(before>limit.rlim_cur||bytes>limit.rlim_cur-before)){
        std::cout<<"page lock NOT_RUN: actual RLIMIT_MEMLOCK unavailable\n";return 77;
    }
    p.admitted[Resource::pinned_bytes]=bytes;
    rejects([&]{HostPool deny(p,3,page,HostMemory::page_locked);});
    std::shared_ptr<HostPool::Lease> hold;
    {
        HostPool pool(p,2,page,HostMemory::page_locked);
        need(pool.pinned_bytes()==bytes&&pool.reserved_bytes()==bytes,"lock charge");
        need(locked()==before+bytes,"OS observed locked bytes");
        auto a=pool.acquire(),b=pool.acquire();need(a&&b&&!pool.acquire(),"bounded lock slots");
        auto target=a->bytes();auto other=b->bytes();
        need(target.data()!=other.data()&&reinterpret_cast<uintptr_t>(target.data())%page==0,"dedicated aligned page");
        CpuRuntime run(p,{2,8,1},16*1024*1024+pool.reserved_bytes(),
            {{1,[target](int,std::span<const DataAccess>,std::span<const std::byte>){for(auto& x:target)x=std::byte{0x5a};}}});
        Credits c{};c[Resource::task_slots]=c[Resource::event_slots]=1;
        DataAccess d{{1,1,1},0,uint64_t(page),true};bool commit=false;
        need(run.submit({1,1,c,std::span(&d,1),{},[&]{for(auto x:target)need(x==std::byte{0x5a},"worker page data");commit=true;}}),"worker submit");
        run.drain();need(commit&&run.charged()==Credits{},"actual locked page worker");
        a.reset();auto recycled=pool.acquire();need(recycled&&recycled->bytes().data()==target.data(),"real locked page reuse");
        hold=b;b.reset();recycled.reset();need(pool.live()==1,"lease held");
    }
    need(locked()==before+bytes,"lease extends physical pool");
    hold.reset();need(locked()==before,"unlock after last lease");
    std::cout<<"{\"page_bytes\":"<<page<<",\"locked_bytes\":"<<bytes<<",\"denied_unapproved\":true,\"denied_excess\":true,\"actual_worker\":true,\"reuse\":true,\"lease_extends_lock\":true,\"final_locked_delta\":0}\n";
    return 0;
}catch(const std::exception& e){std::cerr<<e.what()<<"\n";return 1;}}
