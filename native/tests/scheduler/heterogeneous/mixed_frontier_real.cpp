#include "hetero/mixed_frontier.hpp"
#include "hetero/cuda_transform_pool.hpp"
#include "hetero/cpu_provider.hpp"
#include "hetero/host_profile.hpp"
#include <algorithm>
#include <atomic>
#include <chrono>
#include <cstring>
#include <iostream>
#include <stdexcept>
#include <string>
using namespace hetero;
namespace {
void need(bool b,const char* m){if(!b)throw std::runtime_error(m);}
uint32_t transform(uint32_t x){
    for(unsigned j=0;j<32;j++){x=x*1664525U+1013904223U;x^=x>>13;}return x;
}
uint32_t oracle(uint32_t x){
    // Independent wider arithmetic and explicit truncation.
    uint64_t y=x;
    for(unsigned i=0;i<32;i++){y=(y*1664525ULL+1013904223ULL)&0xffffffffULL;y=y^(y/8192ULL);}
    return uint32_t(y);
}
constexpr size_t count=24,n=262144,bytes=n*4;
void run(const std::string& mode,size_t max_slots){
    bool gpu=mode!="cpu";bool serial=mode=="serial";
    auto before=discover_host(1);HostPolicy policy{};policy.reserve_bytes=256*1024*1024;
    policy.ceilings[Resource::host_bytes]=128*1024*1024;
    policy.ceilings[Resource::cpu_lanes]=1;policy.ceilings[Resource::task_slots]=8;policy.ceilings[Resource::event_slots]=4;
    auto profile=admit_host(before,policy);
    need(profile.cpu_ids.size()==1,"CPU authority");
    // Caller physical admission (exclusive lease in the external runner).
    // Input/output arrays + owner/control and provider stack envelope.
    need(profile.admitted[Resource::host_bytes]>=96*1024*1024,"host capacity");
    auto caps=profile.admitted;
    caps[Resource::task_slots]=2*max_slots+1;caps[Resource::event_slots]=max_slots+1;
    caps[Resource::host_bytes]-=96*1024*1024;
    ResourceProfile physical=profile;
    physical.gpu_admitted=gpu;physical.admitted=caps;
    physical.admitted[Resource::device_bytes]=max_slots*bytes;
    physical.admitted[Resource::pinned_bytes]=max_slots*bytes;
    std::vector<std::vector<uint32_t>> input(count,std::vector<uint32_t>(n)),output(count,std::vector<uint32_t>(n));
    for(size_t i=0;i<count;i++)for(size_t j=0;j<n;j++)input[i][j]=uint32_t((i+1)*1315423911ULL+j*2654435761ULL);
    std::unique_ptr<CudaTransformPool> pool;
    if(gpu){
        auto denied=physical;denied.gpu_admitted=false;
        bool reject=false;try{CudaTransformPool x(denied,n,max_slots);}catch(const std::logic_error&){reject=true;}
        need(reject,"GPU admission denied");
        pool=std::make_unique<CudaTransformPool>(physical,n,max_slots);
        auto s=pool->stats();need(s.slots==max_slots&&s.pinned_bytes<=caps[Resource::host_bytes],"physical pool authority");
        caps[Resource::host_bytes]-=s.pinned_bytes; // precharge pool once
    }
    // Device and pinned allocations are already charged separately in
    // physical pool; transient ledger owns logical slots and CPU lanes.
    std::atomic<unsigned> active_cpu=0;
    CpuProvider cpu(profile,{1,sizeof(size_t),1},{{1,[&](int,std::span<const DataAccess>,std::span<const std::byte> payload){
        size_t i;std::memcpy(&i,payload.data(),sizeof i);need(i<count,"CPU identity");
        ++active_cpu;struct Guard{std::atomic<unsigned>& a;~Guard(){--a;}} guard{active_cpu};
        for(size_t j=0;j<n;j++)output[i][j]=transform(input[i][j]);
    }}});
    Credits c{};c[Resource::task_slots]=c[Resource::event_slots]=1;c[Resource::cpu_lanes]=1;
    Credits d{};d[Resource::task_slots]=d[Resource::event_slots]=1;
    Credits kept{};kept[Resource::task_slots]=1;
    std::vector<MixedWork> jobs;
    for(size_t i=0;i<count;i++){
        DataVersion v{1,1,i+1};
        if(gpu&&i%2==1){
            jobs.push_back({i+1,d,kept,d,v,[&]{return pool->available();},
                [&,i,v](const Operation& op){return pool->produce(op,v,input[i]);},
                [&,i,v](const Operation& op){return pool->consume(op,v,output[i]);}});
        }else jobs.push_back({i+1,c,{},{},{},[&]{return cpu.available();},
            [&,i](const Operation& op){return cpu.submit({1,op,{},std::as_bytes(std::span(&i,1))});},{}});
    }
    auto s=execute_mixed_frontier(caps,jobs,serial);
    need(s.completed==count&&s.admitted==count&&s.proofs==count+(gpu?count/2:0)&&s.retired==(gpu?count/2:0)&&s.terminal==Credits{}&&!active_cpu,"frontier counts");
    uint64_t digest=1469598103934665603ULL;
    for(size_t i=0;i<count;i++)for(size_t j=0;j<n;j++){need(output[i][j]==oracle(input[i][j]),"independent numeric oracle");digest=(digest^output[i][j])*1099511628211ULL;}
    TransformPoolStats ps{};
    if(pool){
        ps=pool->stats();need(ps.generations==count/2&&ps.recycles==ps.generations-ps.peak_live&&ps.h2d==count/2*bytes&&ps.d2h==ps.h2d,"physical reuse");
        pool->close();ps=pool->stats();need(ps.destroyed,"teardown");
    }
    need(swap_quiet(before,discover_host(2)),"swap quiet");
    std::cout<<"{\"mode\":\""<<mode<<"\",\"requested_slots\":"<<max_slots<<",\"groups\":"<<count<<",\"elements\":"<<count*n
        <<",\"cpu_groups\":"<<cpu.stats().completed<<",\"gpu_groups\":"<<ps.generations<<",\"proofs\":"<<s.proofs<<",\"retired\":"<<s.retired
        <<",\"peak_active\":"<<s.peak_active<<",\"peak_task_slots\":"<<s.peak[Resource::task_slots]
        <<",\"denials\":"<<s.denials<<",\"polls\":"<<s.polls<<",\"wait_ns\":"<<s.wait_ns<<",\"wall_ns\":"<<s.wall_ns
        <<",\"device_bytes\":"<<ps.device_bytes<<",\"pinned_bytes\":"<<ps.pinned_bytes<<",\"h2d\":"<<ps.h2d<<",\"d2h\":"<<ps.d2h
        <<",\"recycles\":"<<ps.recycles<<",\"peak_physical_leases\":"<<ps.peak_live<<",\"kernel_ns\":"<<ps.kernel_ns
        <<",\"upload_ns\":"<<ps.upload_ns<<",\"download_ns\":"<<ps.download_ns<<",\"digest\":"<<digest
        <<",\"exact\":true,\"terminal_credits_zero\":true,\"swap_quiet\":true,\"context_destroyed\":"<<(ps.destroyed?"true":"false")<<"}\n";
}
void cancel(){
    auto before=discover_host(1);
    ResourceProfile p{};p.snapshot=1;p.gpu_admitted=true;
    auto& c=p.admitted;c[Resource::host_bytes]=c[Resource::pinned_bytes]=c[Resource::device_bytes]=bytes;
    c[Resource::task_slots]=2;c[Resource::event_slots]=1;
    CudaTransformPool pool(p,n,1);
    CreditLedger ledger(c);auto op=ledger.operation(1);VersionLifetime v({1,1,1},op);
    Credits work{},kept{},release{};work[Resource::task_slots]=work[Resource::event_slots]=1;
    kept[Resource::task_slots]=1;release=work;
    auto t=ledger.admit_retained(work,kept,release,v);need(bool(t),"cancel admission");
    std::vector<uint32_t> in(n,17),out(n);
    auto e=pool.produce(op,v.id(),in);
    need(pool.stats().generations==1&&!pool.available(),"actual launched slot");
    bool rejected=false;auto g=ledger.operation(2);
    try{pool.consume(g,{1,1,2},out);}catch(const std::logic_error&){rejected=true;}
    need(rejected,"foreign generation rejected");
    need(e->quiesce()&&e->poll()==EventStatus::failed&&!e->proof(),"cancel proof denial");
    ledger.quarantine(*t);
    need(ledger.live()==1&&ledger.used()[Resource::task_slots]==2&&!v.available()&&pool.stats().destroyed&&!pool.available(),"quarantine/teardown");
    need(swap_quiet(before,discover_host(2)),"swap quiet");
    std::cout<<"{\"mode\":\"cancel\",\"actual_launch\":true,\"foreign_generation_rejected\":true,\"quiesced\":true,\"proof_denied\":true,\"credits_quarantined\":true,\"context_destroyed\":true}\n";
}

}
int main(int argc,char** argv){try{
    need(argc==3,"usage: mixed_frontier_real cpu|serial|mixed 1|2");
    std::string mode=argv[1];need(mode=="cpu"||mode=="serial"||mode=="mixed"||mode=="cancel","mode");
    auto slots=std::stoul(argv[2]);need(slots==1||slots==2,"slot count");
    if(mode=="cancel")cancel();else run(mode,slots);return 0;
}catch(const std::exception& e){std::cerr<<e.what()<<"\n";return 1;}}
