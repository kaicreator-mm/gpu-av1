#include "hetero/cpu_runtime.hpp"
#include "hetero/host_pool.hpp"
#include "hetero/host_profile.hpp"
#include "gav1/cpu_score_adapter.hpp"
#include <algorithm>
#include <cstring>
#include <fstream>
#include <iostream>
#include <iterator>
#include <memory>
#include <stdexcept>
#include <type_traits>
using namespace hetero;
using Bytes=std::vector<uint8_t>;
void need(bool b,const char* m){if(!b)throw std::runtime_error(m);}
Bytes read(const char* f){std::ifstream s(f,std::ios::binary);need(bool(s),"input");return {std::istreambuf_iterator<char>(s),{}};}
uint64_t le64(const uint8_t* p){uint64_t v=0;for(unsigned i=0;i<8;i++)v|=uint64_t(p[i])<<(8*i);return v;}
struct Slot {gav1::CpuScoreWork work;gav1_score_result selected;};
static_assert(std::is_trivially_destructible_v<Slot>);
struct Gather {size_t slot;unsigned chosen;};
int main(int argc,char** argv){try{
    need(argc==7,"usage: cpu_retained_real alg source4 ref oracle selected.bin physical|smt");
    auto before=discover_host(1);HostPolicy policy{};policy.ceilings[Resource::cpu_lanes]=16;
    policy.ceilings[Resource::host_bytes]=128*1024*1024;policy.reserve_bytes=256*1024*1024;
    policy.ceilings[Resource::task_slots]=policy.ceilings[Resource::event_slots]=4;
    policy.allow_smt=std::string(argv[6])=="smt";
    auto p=admit_host(before,policy);
    need(p.admitted[Resource::cpu_lanes]&&p.admitted[Resource::host_bytes]>=32*1024*1024,"host profile");
    auto raw=read(argv[2]),ref=read(argv[3]),oracle=read(argv[4]);constexpr size_t frame=3110400;
    need(raw.size()==4*frame&&ref.size()==frame&&oracle.size()==49344,"fixture");
    HostPool pool(p,2,sizeof(Slot));std::array<Slot*,2> slots{};
    {
        auto a=pool.acquire(),b=pool.acquire();need(a&&b&&!pool.acquire(),"actual pool capacity");
        slots={std::construct_at(reinterpret_cast<Slot*>(a->bytes().data())),
               std::construct_at(reinterpret_cast<Slot*>(b->bytes().data()))};
    }
    need(!pool.live(),"pool release");
    std::array<gav1::CpuScoreWork*,2> works{&slots[0]->work,&slots[1]->work};
    gav1::CpuScoreAdapter adapter(argv[1],works);
    CpuImplementation gather{2,[&](int,std::span<const DataAccess> a,std::span<const std::byte> bytes){
        Gather q{};need(bytes.size()==sizeof q&&a.size()==1,"gather descriptor");std::memcpy(&q,bytes.data(),sizeof q);
        need(q.slot<slots.size()&&q.chosen<2&&!a[0].write,"gather identity");
        auto& s=*slots[q.slot];need(a[0].data==s.work.identity&&a[0].bytes==sizeof(gav1::CpuScoreWork),"gather version");
        s.selected=s.work.result[q.chosen]; // actual dependent worker consumption
    }};
    // Static host pool is charged once against the shared envelope; logical
    // task/event charges are separate. 16 MiB provider allowance covers
    // descriptor and scoped worker scratch/stack estimates, not measured RSS.
    CpuRuntime run(p,{4,sizeof(Gather),1},16*1024*1024+pool.reserved_bytes(),{adapter.implementation(1),gather});
    Credits work{},kept{},release{};work[Resource::task_slots]=work[Resource::event_slots]=1;
    kept[Resource::task_slots]=1;release[Resource::task_slots]=release[Resource::event_slots]=1;
    // Four task credits permit two retained chains, while actual physical
    // storage has two slots. Retained outputs are not copied to owner
    // before selection except the summaries read from host memory.
    std::array<size_t,12> offsets{},pixels{};size_t o=0;
    for(size_t i=0;i<12;i++){offsets[i]=o;pixels[i]=(i%3?1024:4096);o+=2*(8+pixels[i]);}
    need(o==oracle.size(),"oracle layout");
    std::vector<Bytes> selected(36);std::array<size_t,2> generations{};
    size_t ordinal=0,commits=0,pool_pressure=0,credit_pressure=0,peak_pool=0;
    auto add=[&](size_t index){
        auto lease=pool.acquire();if(!lease)return false;
        peak_pool=std::max(peak_pool,pool.live());
        auto* slot=reinterpret_cast<Slot*>(lease->bytes().data());size_t k=slot==slots[0]?0:1;
        need(slot==slots[k],"stable block");
        *slot={};auto& g=slot->work;
        size_t local=index%12;unsigned sb=local/3,plane=local%3,n=plane?32:64,pw=plane?960:1920;
        size_t off=plane==0?0:plane==1?2073600:2592000;
        for(unsigned row=0;row<n;row++){
            size_t pos=off+row*pw+sb*n;
            std::copy_n(raw.begin()+frame+pos,n,g.source.begin()+row*n);
            std::copy_n(ref.begin()+pos,n,g.prediction.begin()+row*n);
        }
        g.count=2;g.qindex=208;g.pixels=n*n;g.identity={1,k+1,++generations[k]};
        for(unsigned v=0;v<2;v++){auto& c=g.coeff[v];c.tx_size=n;c.eob=4;c.scan[0]=int(sb)-2;c.scan[1]=v?2:-1;c.scan[3]=plane+1;}
        DataAccess a{g.identity,0,sizeof(g),true},b{g.identity,0,sizeof(g),false};
        auto base=offsets[local];auto len=pixels[local];
        auto expected=le64(oracle.data()+base+8+len)<le64(oracle.data()+base)?1u:0u;
        CpuRetainedRequest r{2*index+1,1,2*index+2,2,g.identity,work,kept,release,
            std::span(&a,1),std::as_bytes(std::span(&k,1)),std::span(&b,1),
            [&,slot,k,base,len,expected]{
                const auto& results=slot->work.result;
                for(unsigned j=0;j<2;j++){auto pos=base+j*(8+len);
                    need(!results[j].error&&results[j].pixels==len&&results[j].sse==le64(oracle.data()+pos),"actual summary");
                    need(!std::memcmp(results[j].recon,oracle.data()+pos+8,len),"actual candidate oracle");
                }
                unsigned chosen=results[1].sse<results[0].sse?1:0;need(chosen==expected,"actual selection");
                Gather q{k,chosen};auto bytes=std::as_bytes(std::span(&q,1));return std::vector<std::byte>(bytes.begin(),bytes.end());
            },
            [&,slot,index,base,len,expected]{
                auto& r=slot->selected;auto pos=base+expected*(8+len);
                need(!r.error&&r.pixels==len&&r.sse==le64(oracle.data()+pos)&&
                     !std::memcmp(r.recon,oracle.data()+pos+8,len),"actual selected consumer");
                selected[index].assign(r.recon,r.recon+len);++commits;
            },lease};
        need(run.submit_retained(r),"retained admission");return true;
    };
    while(ordinal<selected.size()){
        if(add(ordinal)){
            ++ordinal;
            if(pool.live()==2){
                // Actual extra ordinary request must be rejected even
                // if a producer already completed in its physical slot.
                DataAccess a{{2,1,1},0,1,true};size_t n=0;
                Credits c=work;c[Resource::task_slots]=1;
                bool accepted=run.submit({10000,1,c,std::span(&a,1),std::as_bytes(std::span(&n,1)),[]{throw std::logic_error("ordinary stole reservation");}});
                need(!accepted,"reserved release credit stolen");++credit_pressure;
            }
        }else{++pool_pressure;need(run.progress(true),"pool release progress");}
    }
    run.drain();need(commits==36&&!pool.live()&&!run.live()&&run.charged()==Credits{},"all real leases/credits retired");
    Bytes out;for(auto& x:selected)out.insert(out.end(),x.begin(),x.end());
    Bytes want;for(size_t i=0;i<36;i++){size_t local=i%12,base=offsets[local],len=pixels[local];
        unsigned sel=le64(oracle.data()+base+8+len)<le64(oracle.data()+base)?1:0;
        auto pos=base+sel*(8+len)+8;want.insert(want.end(),oracle.begin()+pos,oracle.begin()+pos+len);}
    need(out==want,"selected aggregate oracle");
    std::ofstream f(argv[5],std::ios::binary);f.write(reinterpret_cast<const char*>(out.data()),out.size());need(bool(f),"output");
    auto s=run.stats();auto ps=run.provider_stats();auto after=discover_host(2);
    need(s.retained_admitted==36&&s.retained_published==36&&s.retained_released==36&&ps.submitted==72&&ps.completed==72&&!ps.failed&&peak_pool==2&&credit_pressure>0&&pool_pressure>0,"actual counts");
    std::cout<<"{\"workers\":"<<ps.workers<<",\"physical\":"<<p.physical_cores<<",\"logical\":"<<p.logical_cpus
        <<",\"groups\":"<<s.retained_admitted<<",\"candidates\":72,\"gathers\":"<<s.retained_released<<",\"provider_events\":"<<ps.completed
        <<",\"credit_pressure\":"<<credit_pressure<<",\"pool_pressure\":"<<pool_pressure<<",\"peak_pool\":"<<peak_pool
        <<",\"pool_bytes\":"<<pool.reserved_bytes()<<",\"peak_live\":"<<s.peak_live<<",\"selected_bytes\":"<<out.size()
        <<",\"all_reference_exact\":true,\"zero_credits\":true,\"zero_pool_leases\":true,\"swap_quiet\":"<<(swap_quiet(before,after)?"true":"false")<<"}\n";
    return 0;
}catch(const std::exception& e){std::cerr<<e.what()<<"\n";return 1;}}
