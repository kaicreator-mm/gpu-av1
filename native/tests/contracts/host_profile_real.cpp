#include "hetero/host_profile.hpp"
#include <iostream>
#include <stdexcept>
using namespace hetero;
void need(bool b,const char* m){if(!b)throw std::runtime_error(m);}
int main(){try{
    constexpr uint64_t MiB=1024*1024;
    HostPolicy p{};p.ceilings[Resource::cpu_lanes]=16;p.ceilings[Resource::host_bytes]=512*MiB;
    p.ceilings[Resource::task_slots]=4;p.ceilings[Resource::event_slots]=4;p.reserve_bytes=256*MiB;
    auto s=discover_host(1);auto a=admit_host(s,p);
    need(!s.lanes.empty()&&a.logical_cpus==s.lanes.size()&&!a.gpu_admitted,"actual host identity");
    need(a.admitted[Resource::cpu_lanes]<=s.lanes.size()&&a.admitted[Resource::host_bytes]<=512*MiB,"actual ceilings");
    need(a.cpu_ids.size()==a.admitted[Resource::cpu_lanes],"selected CPU identities");
    need(!a.admitted[Resource::pinned_bytes]&&!a.admitted[Resource::device_bytes],"no GPU/pinned authority");
    std::cout<<"{\"logical\":"<<a.logical_cpus<<",\"physical\":"<<a.physical_cores<<",\"host_available\":"<<s.available_bytes
      <<",\"memory_limit_known\":"<<(s.memory_limit_known?"true":"false")<<",\"memory_headroom\":"<<s.memory_limit_headroom
      <<",\"quota_known\":"<<(s.quota_known?"true":"false")<<",\"quota_lanes\":"<<s.cpu_quota_lanes
      <<",\"cpu_budget\":"<<a.admitted[Resource::cpu_lanes]<<",\"host_budget\":"<<a.admitted[Resource::host_bytes]
      <<",\"avx2\":"<<(a.avx2?"true":"false")<<",\"avx512f\":"<<(a.avx512f?"true":"false")
      <<",\"swap_counters_known\":"<<(s.swap_counters_known?"true":"false")<<"}\n";
    // Deterministic policy checks, distinct from actual discovery.
    HostSnapshot f{};f.generation=2;f.lanes={{0,0,0},{1,0,0},{2,0,1},{3,0,1}};f.topology_known=true;
    f.memory_available_known=f.memory_limit_known=f.quota_known=true;f.available_bytes=1024*MiB;
    f.memory_limit_headroom=384*MiB;f.cpu_quota_lanes=3;
    auto no=admit_host(f,p);need(no.admitted[Resource::cpu_lanes]==2&&no.admitted[Resource::host_bytes]==128*MiB,"topology and memory limit");
    p.allow_smt=true;auto yes=admit_host(f,p);need(yes.admitted[Resource::cpu_lanes]==3&&yes.cpu_ids==std::vector<int>({0,2,1}),"physical first SMT quota");
    f.memory_limit_headroom=128*MiB;auto low=admit_host(f,p);need(!low.admitted[Resource::host_bytes]&&!low.admitted[Resource::task_slots],"headroom denial");
    f.memory_limit_known=false;need(!admit_host(f,p).admitted[Resource::host_bytes],"unknown memory denied");
    f.swap_counters_known=true;auto g=f;need(swap_quiet(f,g),"swap quiet");++g.swap_out;need(!swap_quiet(f,g),"swap change");
    return 0;
}catch(const std::exception& e){std::cerr<<e.what()<<"\n";return 1;}}
