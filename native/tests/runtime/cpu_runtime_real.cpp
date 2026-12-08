#include <algorithm>
#include "hetero/cpu_runtime.hpp"
#include "hetero/host_profile.hpp"
#include "gav1/cpu_score_adapter.hpp"
#include <fstream>
#include <iostream>
#include <iterator>
#include <cstring>
#include <stdexcept>
using namespace hetero;
using Bytes=std::vector<uint8_t>;
void need(bool b,const char* m){if(!b)throw std::runtime_error(m);}
Bytes read(const char* f){std::ifstream in(f,std::ios::binary);need(bool(in),"input");return {std::istreambuf_iterator<char>(in),{}};}
int main(int argc,char** argv){try{
    need(argc==6,"usage: cpu_runtime_real alg source4 ref oracle out");
    auto before=discover_host(1);HostPolicy policy{};policy.ceilings[Resource::cpu_lanes]=16;policy.ceilings[Resource::host_bytes]=128*1024*1024;
    policy.reserve_bytes=256*1024*1024;policy.ceilings[Resource::task_slots]=policy.ceilings[Resource::event_slots]=4;
    auto p=admit_host(before,policy);need(p.admitted[Resource::cpu_lanes]&&p.admitted[Resource::host_bytes]>=32*1024*1024,"real admitted profile");
    auto raw=read(argv[2]),ref=read(argv[3]),oracle=read(argv[4]);constexpr size_t frame=3110400;
    need(raw.size()==4*frame&&ref.size()==frame&&oracle.size()==49344,"actual input shape");
    std::vector<gav1::CpuScoreWork> work;
    // Three consecutive copies of the exact independent fixture to
    // exercise queue reuse beyond the old twelve-group wave.
    for(unsigned rep=0;rep<3;rep++)for(unsigned sb=0;sb<4;sb++)for(unsigned plane=0;plane<3;plane++){
        work.emplace_back();auto& g=work.back();unsigned n=plane?32:64,pw=plane?960:1920;
        size_t off=plane==0?0:plane==1?2073600:2592000;
        for(unsigned row=0;row<n;row++){
            size_t k=off+row*pw+sb*n;
            std::copy_n(raw.begin()+frame+k,n,g.source.begin()+row*n);
            std::copy_n(ref.begin()+k,n,g.prediction.begin()+row*n);
        }
        g.count=2;g.qindex=208;g.pixels=n*n;
        for(unsigned v=0;v<2;v++){
            auto& c=g.coeff[v];c.tx_size=n;c.eob=4;c.scan[0]=int(sb)-2;c.scan[1]=v?2:-1;c.scan[3]=plane+1;
        }
    }
    gav1::CpuScoreAdapter adapter(argv[1],work);
    CpuRuntime run(p,{4,sizeof(size_t),1},16*1024*1024,{adapter.implementation(1)});
    Credits c{};c[Resource::host_bytes]=sizeof(gav1::CpuScoreWork);c[Resource::task_slots]=c[Resource::event_slots]=1;
    Bytes out;out.reserve(3*oracle.size());size_t next_commit=0;
    for(size_t i=0;i<work.size();++i){
        DataAccess access{{1,i+1,1},0,sizeof(gav1::CpuScoreWork),true};
        CpuRequest req{i+1,1,c,std::span(&access,1),std::as_bytes(std::span(&i,1)),[&,i]{
            need(i==next_commit++,"ordered owner commit");
            for(const auto& r:work[i].result){
                need(!r.error&&r.pixels==work[i].pixels,"actual score result");
                for(unsigned k=0;k<8;k++)out.push_back((r.sse>>(8*k))&255);
                out.insert(out.end(),r.recon,r.recon+r.pixels);
            }
        }};
        while(!run.submit(req))need(run.progress(true),"rolling credit progress");
    }
    run.drain();need(!run.live()&&run.charged()==Credits{}&&next_commit==work.size(),"all work retired");
    need(out.size()==3*oracle.size(),"actual output size");
    for(unsigned i=0;i<3;i++)need(!std::memcmp(out.data()+i*oracle.size(),oracle.data(),oracle.size()),"independent oracle mismatch");
    std::ofstream f(argv[5],std::ios::binary);f.write(reinterpret_cast<const char*>(out.data()),out.size());need(bool(f),"output");
    auto s=run.stats();auto ps=run.provider_stats();auto after=discover_host(2);
    need(s.admitted==36&&s.committed==36&&s.peak_live==4&&ps.submitted==36&&ps.completed==36&&!ps.failed&&s.pressure>0,"real counts");
    std::cout<<"{\"workers\":"<<ps.workers<<",\"physical\":"<<p.physical_cores<<",\"logical\":"<<p.logical_cpus
     <<",\"groups\":"<<s.admitted<<",\"candidates\":"<<s.admitted*2<<",\"commits\":"<<s.committed<<",\"pressure\":"<<s.pressure
     <<",\"peak_live\":"<<s.peak_live<<",\"peak_provider_active\":"<<ps.peak_active<<",\"oracle_bytes\":"<<out.size()
     <<",\"all_reference_exact\":true,\"zero_credits\":true,\"swap_quiet\":"<<(swap_quiet(before,after)?"true":"false")<<"}\n";
    return 0;
}catch(const std::exception& e){std::cerr<<e.what()<<"\n";return 1;}}
