#include "hetero/host_profile.hpp"
#include "host_cgroup.hpp"
#include <charconv>
#include <algorithm>
#include <fstream>
#include <filesystem>
#include <limits>
#include <sched.h>
#include <set>
#include <sstream>
#include <stdexcept>
namespace hetero {
namespace {
namespace fs=std::filesystem;
constexpr auto unlimited=std::numeric_limits<uint64_t>::max();
std::optional<uint64_t> number(const fs::path& path){
    std::ifstream f(path);uint64_t n;if(f>>n)return n;return {};
}
int topology(int cpu,const char* name){
    auto v=number("/sys/devices/system/cpu/cpu"+std::to_string(cpu)+"/topology/"+name);
    return v&&*v<=uint64_t(std::numeric_limits<int>::max())?int(*v):-1;
}
uint64_t remainder(uint64_t n,uint64_t reserve){return n>reserve?n-reserve:0;}
}
namespace detail {
namespace {
bool absent(const fs::path& p){
    std::error_code ec;auto status=fs::symlink_status(p,ec);
    return status.type()==fs::file_type::not_found&&
        (!ec||ec==std::errc::no_such_file_or_directory);
}
std::optional<uint64_t> decimal(const std::string& text){
    uint64_t n{};auto [ptr,ec]=std::from_chars(text.data(),text.data()+text.size(),n);
    if(ec!=std::errc{}||ptr!=text.data()+text.size())return {};
    return n;
}
}
void read_cgroup_limits(HostSnapshot& s,const fs::path& root,
    const fs::path& membership,const fs::path& mountinfo,bool initial_namespace){
    s.memory_limit_headroom=unlimited;s.cpu_quota_lanes=unlimited;
    s.memory_limit_known=s.quota_known=false;
    bool mounted=false,full_mount=false;
    std::ifstream mounts(mountinfo);std::string line;
    while(std::getline(mounts,line)){
        std::istringstream row(line);std::string id,parent,dev,mount_root,target;
        if(row>>id>>parent>>dev>>mount_root>>target&&target==root.string()
           &&line.find(" - cgroup2 ")!=std::string::npos){
            mounted=true;full_mount=mount_root=="/";break;
        }
    }
    if(!mounted)return;
    // In Linux the initial cgroup namespace has a fixed kernel nsfs
    // identity. A visible subtree can also report mount_root="/".
    // Only the independently confirmed global root may omit limit files.
    const bool global_root=initial_namespace&&full_mount&&absent(root/"cgroup.type")
        &&bool(std::ifstream(root/"cgroup.controllers"))&&bool(std::ifstream(root/"cgroup.subtree_control"));
    std::ifstream cg(membership);
    while(std::getline(cg,line))if(line.starts_with("0::")){
        fs::path rel=line.substr(3);
        if(!rel.is_absolute())return;
        for(const auto& part:rel)if(part=="..")return;
        auto p=(root/rel.relative_path()).lexically_normal();
        if(p.filename().empty())p=p.parent_path();
        if(!fs::exists(p))return;
        // Retain known visible bounds even if hidden ancestors make the
        // complete authority unknown. admit_host then denies memory work.
        s.memory_limit_known=s.quota_known=global_root;
        for(;;){
            bool at_root=p==root;
            std::ifstream mf(p/"memory.max");std::string m;
            if(mf>>m){
                if(m!="max"){
                    auto max=decimal(m),used=number(p/"memory.current");
                    if(!max||!used)s.memory_limit_known=false;
                    else s.memory_limit_headroom=std::min(s.memory_limit_headroom,remainder(*max,*used));
                }
            }else if(!(at_root&&global_root&&absent(p/"memory.max")))s.memory_limit_known=false;
            std::ifstream cf(p/"cpu.max");std::string q;uint64_t period=0;
            if(cf>>q>>period&&period){
                if(q!="max"){
                    auto quota=decimal(q);if(!quota)s.quota_known=false;
                    else s.cpu_quota_lanes=std::min(s.cpu_quota_lanes,*quota/period);
                }
            }else if(!(at_root&&global_root&&absent(p/"cpu.max")))s.quota_known=false;
            if(at_root)break; // root limits were processed, not skipped
            p=p.parent_path();
            if(p.empty()){s.memory_limit_known=s.quota_known=false;break;}
        }
        return;
    }
}
}
HostSnapshot discover_host(Id generation){
    if(!generation)throw std::invalid_argument("zero snapshot generation");
    HostSnapshot s;s.generation=generation;
    cpu_set_t mask;CPU_ZERO(&mask);
    if(sched_getaffinity(0,sizeof mask,&mask))throw std::runtime_error("CPU affinity unavailable");
    s.topology_known=true;
    for(int i=0;i<CPU_SETSIZE;i++)if(CPU_ISSET(i,&mask)){
        CpuLane l{i,topology(i,"physical_package_id"),topology(i,"core_id")};
        if(l.package<0||l.core<0)s.topology_known=false;
        s.lanes.push_back(l);
    }
    if(s.lanes.empty())throw std::runtime_error("empty CPU affinity");
#if defined(__x86_64__) || defined(__i386__)
    __builtin_cpu_init();s.avx2=__builtin_cpu_supports("avx2");s.avx512f=__builtin_cpu_supports("avx512f");
#endif
    std::ifstream mem("/proc/meminfo");std::string key,line;
    uint64_t kb=0;
    while(mem>>key){if(key=="MemAvailable:"){if(mem>>kb&&kb<=unlimited/1024){s.available_bytes=kb*1024;s.memory_available_known=true;}break;}std::getline(mem,line);}
    // Linux PROC_CGROUP_INIT_INO (0xEFFFFFFB = 4026531835).
    // Unknown/new namespace identity is conservative; no fallback
    // assumption based on /proc/1 or mountinfo alone.
    std::error_code ns_error;
    auto ns=fs::read_symlink("/proc/self/ns/cgroup",ns_error);
    bool initial_namespace=!ns_error&&ns=="cgroup:[4026531835]";
    detail::read_cgroup_limits(s,"/sys/fs/cgroup","/proc/self/cgroup","/proc/self/mountinfo",initial_namespace);
    std::ifstream vm("/proc/vmstat");uint64_t n;bool si=false,so=false;
    while(vm>>key>>n){if(key=="pswpin"){s.swap_in=n;si=true;}if(key=="pswpout"){s.swap_out=n;so=true;}}
    s.swap_counters_known=si&&so;
    return s;
}
ResourceProfile admit_host(const HostSnapshot& s,const HostPolicy& policy){
    if(!s.generation||!policy.ceilings.valid())throw std::invalid_argument("invalid host authority");
    ResourceProfile r{};r.snapshot=s.generation;r.logical_cpus=uint32_t(s.lanes.size());
    r.host_available=s.available_bytes;r.avx2=s.avx2;r.avx512f=s.avx512f;
    std::set<std::pair<int,int>> cores;
    if(s.topology_known)for(auto l:s.lanes)cores.emplace(l.package,l.core);
    r.physical_cores=uint32_t(cores.size());
    std::vector<int> physical,siblings;std::set<std::pair<int,int>> visited;
    for(auto l:s.lanes){
        if(s.topology_known&&visited.emplace(l.package,l.core).second)physical.push_back(l.logical);
        else siblings.push_back(l.logical);
    }
    if(!s.topology_known&&!s.lanes.empty()){physical.push_back(s.lanes.front().logical);siblings.clear();}
    if(policy.allow_smt)physical.insert(physical.end(),siblings.begin(),siblings.end());
    uint64_t lanes=physical.size();
    // Unknown quota/memory limit: conservative host-only one lane,
    // explicit caller cap; no assumption of unrestricted host.
    if(s.quota_known)lanes=std::min(lanes,s.cpu_quota_lanes);else lanes=std::min({lanes,uint64_t(1),s.cpu_quota_lanes});
    r.admitted[Resource::cpu_lanes]=std::min(lanes,policy.ceilings[Resource::cpu_lanes]);
    r.cpu_ids.assign(physical.begin(),physical.begin()+r.admitted[Resource::cpu_lanes]);
    uint64_t available=s.memory_available_known?s.available_bytes:0;
    if(s.memory_limit_known)available=std::min(available,s.memory_limit_headroom);
    else available=0; // unknown cgroup authority: no memory admission
    r.admitted[Resource::host_bytes]=std::min(policy.ceilings[Resource::host_bytes],remainder(available,policy.reserve_bytes));
    if(!r.admitted[Resource::cpu_lanes]||!r.admitted[Resource::host_bytes])return r;
    // Ordinary host discovery is not permission to pin or allocate device
    // memory. Provider-specific admission supplies that later.
    r.admitted[Resource::task_slots]=policy.ceilings[Resource::task_slots];
    r.admitted[Resource::event_slots]=policy.ceilings[Resource::event_slots];
    return r;
}
bool swap_quiet(const HostSnapshot& a,const HostSnapshot& b)noexcept{
    return a.swap_counters_known&&b.swap_counters_known&&a.swap_in==b.swap_in&&a.swap_out==b.swap_out;
}
}
