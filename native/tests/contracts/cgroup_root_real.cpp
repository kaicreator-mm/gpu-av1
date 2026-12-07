#include "../../modules/contracts/src/host_cgroup.hpp"
#include <filesystem>
#include <fstream>
#include <iostream>
#include <limits>
#include <stdexcept>
#include <unistd.h>
using namespace hetero;
namespace fs=std::filesystem;
void need(bool b,const char* m){if(!b)throw std::runtime_error(m);}
struct Fixture {
    fs::path tmp,root,membership,mountinfo;
    Fixture(){
        char name[]="/tmp/hetero-cgroup-XXXXXX";auto dir=mkdtemp(name);need(dir,"temp");
        tmp=dir;root=tmp/"root";membership=tmp/"membership";mountinfo=tmp/"mountinfo";
        fs::create_directories(root/"child");write(root/"cgroup.controllers","cpu memory\n");
        write(root/"cgroup.subtree_control","cpu memory\n");
        write(root/"child/memory.max","max\n");write(root/"child/cpu.max","max 100000\n");
        mount("/");write(membership,"0::/child\n");
    }
    ~Fixture(){std::error_code e;fs::remove_all(tmp,e);}
    static void write(const fs::path& p,const std::string& v){std::ofstream f(p);f<<v;need(bool(f),"fixture");}
    void mount(const std::string& r){write(mountinfo,"35 25 0:30 "+r+" "+root.string()+" rw - cgroup2 cgroup2 rw\n");}
    HostSnapshot get(bool initial){
        HostSnapshot s{};s.generation=1;s.available_bytes=8ull*1024*1024*1024;s.memory_available_known=true;s.topology_known=true;
        for(int i=0;i<8;++i)s.lanes.push_back({i,0,i});
        detail::read_cgroup_limits(s,root,membership,mountinfo,initial);return s;
    }
};
int main(){try{
    constexpr auto inf=std::numeric_limits<uint64_t>::max();
    Fixture f;HostPolicy p{};p.ceilings[Resource::cpu_lanes]=8;p.ceilings[Resource::host_bytes]=8ull*1024*1024*1024;
    p.ceilings[Resource::task_slots]=p.ceilings[Resource::event_slots]=8;
    auto real=f.get(true);need(real.memory_limit_known&&real.quota_known&&real.memory_limit_headroom==inf&&real.cpu_quota_lanes==inf,"confirmed global root");
    f.write(f.root/"memory.max","4294967296\n");f.write(f.root/"memory.current","528764928\n");f.write(f.root/"cpu.max","400000 100000\n");f.write(f.root/"cgroup.type","domain\n");
    auto child=f.get(false);need(child.memory_limit_headroom==3766202368ull&&child.cpu_quota_lanes==4,"finite namespace root must be read");
    need(!child.memory_limit_known&&!child.quota_known&&!admit_host(child,p).admitted[Resource::host_bytes]&&!admit_host(child,p).admitted[Resource::cpu_lanes],"hidden ancestors deny admission");
    f.write(f.membership,"0::/\n");auto direct=f.get(false);
    need(direct.memory_limit_headroom==child.memory_limit_headroom&&direct.cpu_quota_lanes==4&&!direct.memory_limit_known,"direct root same bound");
    f.write(f.membership,"0::/child\n");f.write(f.root/"child/memory.max","2147483648\n");f.write(f.root/"child/memory.current","1073741824\n");f.write(f.root/"child/cpu.max","200000 100000\n");
    auto min=f.get(false);need(min.memory_limit_headroom==1073741824ull&&min.cpu_quota_lanes==2,"min child/root visible limits");
    f.mount("/hidden");auto hidden=f.get(true);need(!hidden.memory_limit_known&&!hidden.quota_known,"subtree mount unknown");
    f.mount("/");fs::remove(f.root/"cgroup.type");fs::remove(f.root/"memory.max");fs::remove(f.root/"cpu.max");
    fs::remove(f.root/"child/memory.max");auto missing=f.get(true);need(!missing.memory_limit_known&&missing.quota_known,"missing nonroot controller unknown");
    f.write(f.root/"child/memory.max","max\n");f.write(f.root/"child/cpu.max","max 100000\n");
    auto no_ns=f.get(false);need(!no_ns.memory_limit_known&&!no_ns.quota_known,"mount slash alone not root authority");
    f.write(f.membership,"0::/../child\n");auto escape=f.get(true);need(!escape.memory_limit_known&&!escape.quota_known,"invalid ancestor path");
    std::cout<<"finite root headroom="<<child.memory_limit_headroom<<" quota="<<child.cpu_quota_lanes
      <<" hidden ancestor denied; direct/child/min/global/missing cases PASS\n";return 0;
}catch(const std::exception& e){std::cerr<<e.what()<<"\n";return 1;}}
