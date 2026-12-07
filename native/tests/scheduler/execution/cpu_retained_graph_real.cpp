#include "hetero/cpu_graph.hpp"
#include "hetero/host_profile.hpp"
#include "gav1/cpu_score_adapter.hpp"
#include <algorithm>
#include <atomic>
#include <cstring>
#include <fstream>
#include <iostream>
#include <iterator>
#include <stdexcept>
using namespace hetero;
namespace {
using Bytes=std::vector<uint8_t>;
void need(bool b,const char* m){if(!b)throw std::runtime_error(m);}
Bytes read(const char* f){std::ifstream s(f,std::ios::binary);need(bool(s),"input");return {std::istreambuf_iterator<char>(s),{}};}
uint64_t le64(const uint8_t* p){uint64_t v=0;for(unsigned i=0;i<8;i++)v|=uint64_t(p[i])<<(8*i);return v;}
constexpr size_t frame=3110400, groups=36;
using Pair=std::array<gav1_score_result,2>;
template<class T>T load(std::span<const std::byte> s){need(s.size()==sizeof(T),"typed read");T x;std::memcpy(&x,s.data(),sizeof x);return x;}
template<class T>void store(std::span<std::byte> s,const T& x){need(s.size()==sizeof(T),"typed write");std::memcpy(s.data(),&x,sizeof x);}
}
int main(int argc,char** argv){try{
    need(argc==7,"usage: retained_score_graph alg source4 ref oracle selected physical|smt");
    auto before=discover_host(1);HostPolicy policy{};policy.reserve_bytes=256*1024*1024;
    policy.ceilings[Resource::cpu_lanes]=2;policy.allow_smt=std::string(argv[6])=="smt";
    policy.ceilings[Resource::host_bytes]=128*1024*1024;policy.ceilings[Resource::task_slots]=policy.ceilings[Resource::event_slots]=2;
    auto p=admit_host(before,policy);
    auto raw=read(argv[2]),ref=read(argv[3]),oracle=read(argv[4]);
    need(raw.size()==4*frame&&ref.size()==frame&&oracle.size()==49344,"fixture");
    std::array<size_t,12> offset{},pixels{};size_t off=0;
    for(size_t i=0;i<12;i++){offset[i]=off;pixels[i]=i%3?1024:4096;off+=2*(8+pixels[i]);}
    need(off==oracle.size(),"reference layout");
    std::array<Id,1> loc{1};DataVersion source_id{1,1000,1},ref_id{1,1001,1};
    std::vector<PlanData> data{{source_id,frame,loc,true},{ref_id,frame,loc,true}};
    std::array<GraphInput,2> inputs{{{source_id,std::as_bytes(std::span(raw).subspan(frame,frame))},{ref_id,std::as_bytes(std::span(ref))}}};
    std::vector<std::vector<DataAccess>> access(3*groups);
    std::vector<PlanTask> tasks;
    std::vector<GraphRetention> retention;
    PlanStorage storage{1,Location::host,2*frame+6*sizeof(Pair)+6*sizeof(gav1_score_result)};
    PlanDevice device{1,DeviceKind::cpu,1,uint32_t(p.cpu_ids.size())};
    Credits c{};c[Resource::cpu_lanes]=c[Resource::task_slots]=c[Resource::event_slots]=1;
    c[Resource::host_bytes]=256*1024;
    std::array<Variant,3> v{{{{1,1,1,1,DeviceKind::cpu,1,4096,false,false,false,c},{200000,CostKind::conservative}},
                            {{2,2,1,1,DeviceKind::cpu,1,4096,false,false,false,c},{10000,CostKind::conservative}},
                            {{3,3,1,1,DeviceKind::cpu,1,4096,false,false,false,c},{1000,CostKind::conservative}}}};
    for(size_t i=0;i<groups;i++){
        Id a=3*i+1,b=a+1,d=b+1;DataVersion scored{1,a,1},selected{1,b,1};
        data.push_back({scored,sizeof(Pair),{},true});data.push_back({selected,sizeof(gav1_score_result),{},true});
        access[3*i]={{source_id,0,frame,false},{ref_id,0,frame,false},{scored,0,sizeof(Pair),true}};
        access[3*i+1]={{scored,0,sizeof(Pair),false},{selected,0,sizeof(gav1_score_result),true}};
        tasks.push_back({{a,1,0,0,{},access[3*i],pixels[i%12]},1,std::span(&v[0],1),{}});
        tasks.push_back({{b,2,0,0,{},access[3*i+1],pixels[i%12]},1,std::span(&v[1],1),{}});
        access[3*i+2]={{selected,0,sizeof(gav1_score_result),false}};
        tasks.push_back({{d,3,1,i+1,{},access[3*i+2],1},1,std::span(&v[2],1),{1000,CostKind::conservative}});
        Credits kept{};kept[Resource::task_slots]=1;
        // Logical retained provider slot; arena bytes are precharged.
        retention.push_back({a,b,scored,kept});
    }
    // Use existing actual score implementation unchanged, with one
    // preallocated scratch work object per admitted CPU lane. The
    // coordinator owns immutable frame and score/gather result bytes.
    std::vector<gav1::CpuScoreWork> work(p.cpu_ids.size());
    gav1::CpuScoreAdapter adapter(argv[1],work);
    auto score=adapter.implementation(1);
    auto scorer=[&](int cpu,std::span<const GraphAccess> a){
        size_t k=std::find(p.cpu_ids.begin(),p.cpu_ids.end(),cpu)-p.cpu_ids.begin();
        need(k<work.size(),"actual affinity");
        auto& g=work[k];g={};g.identity=a[2].version;
        size_t i=(g.identity.object-1)/3, local=i%12;unsigned sb=local/3,plane=local%3,n=plane?32:64,pw=plane?960:1920;
        size_t base=plane==0?0:plane==1?2073600:2592000;
        for(unsigned row=0;row<n;row++){
            size_t pos=base+row*pw+sb*n;
            std::memcpy(g.source.data()+row*n,a[0].read.data()+pos,n);
            std::memcpy(g.prediction.data()+row*n,a[1].read.data()+pos,n);
        }
        g.count=2;g.qindex=208;g.pixels=n*n;
        for(unsigned j=0;j<2;j++){auto& coeff=g.coeff[j];coeff.tx_size=n;coeff.eob=4;coeff.scan[0]=int(sb)-2;coeff.scan[1]=j?2:-1;coeff.scan[3]=plane+1;}
        DataAccess x{g.identity,0,sizeof(g),true};
        score.execute(cpu,std::span(&x,1),std::as_bytes(std::span(&k,1)));
        store(a[2].write,g.result);
    };
    auto gather=[&](int,std::span<const GraphAccess> a){
        auto results=load<Pair>(a[0].read);
        size_t local=(a[0].version.object-1)/3%12,base=offset[local],len=pixels[local];
        for(unsigned j=0;j<2;j++){
            auto pos=base+j*(8+len);auto& r=results[j];
            need(!r.error&&r.pixels==len&&r.sse==le64(oracle.data()+pos)&&!std::memcmp(r.recon,oracle.data()+pos+8,len),"actual candidate oracle");
        }
        auto sel=results[1].sse<results[0].sse?1:0;
        store(a[1].write,results[sel]);
    };
    Bytes selected;size_t ordinal=0;
    auto commit=[&](Id id,std::span<const GraphAccess> a){
        need(id==3*ordinal+3,"ordered selected commit");
        size_t local=ordinal%12,base=offset[local],len=pixels[local];
        auto sel=le64(oracle.data()+base+8+len)<le64(oracle.data()+base)?1:0;
        auto pos=base+sel*(8+len);auto r=load<gav1_score_result>(a[0].read);
        need(!r.error&&r.pixels==len&&r.sse==le64(oracle.data()+pos)&&!std::memcmp(r.recon,oracle.data()+pos+8,len),"actual selected oracle");
        selected.insert(selected.end(),r.recon,r.recon+len);++ordinal;
    };
    PlanRequest req{p,1,std::span(&device,1),std::span(&storage,1),data,{},tasks,{}};
    req.limits.epoch_tasks=9;
    // External fixture input and adapter scratch are covered by a
    // conservative caller reservation; measure process RSS separately.
    auto mode=GraphExecution::rolling;
    auto noop=[](int,std::span<const GraphAccess> a){need(a.size()==1&&!a[0].read.empty()&&a[0].write.empty(),"commit input");};
    auto s=execute_cpu_graph(req,48*1024*1024,inputs,{{1,scorer},{2,gather},{3,noop}},commit,mode,retention);
    need(ordinal==groups&&selected.size()==73728&&s.computed==108&&s.committed==36&&s.proofs==144&&s.retired==74&&s.epochs==12&&s.terminal==Credits{},"actual retained graph counts");
    need(s.provider.submitted==108&&s.provider.completed==108&&s.reused_bytes>0&&swap_quiet(before,discover_host(2)),"actual execution and reuse");
    need(s.retained_admitted==groups&&s.retained_published==groups&&s.retained_released==groups&&
        s.release_priority_launches==groups&&s.peak_retained==1&&s.retained_denials>0&&
        s.peak_charged[Resource::task_slots]==2,"retained pressure and reserved release");
    // Preflight denial: all compute steps are individually eligible but
    // the producer plus retained release reservation cannot fit one slot.
    auto denied=req;denied.profile.admitted[Resource::task_slots]=1;
    unsigned launched=0;bool rejected=false;
    try{execute_cpu_graph(denied,48*1024*1024,inputs,
        {{1,[&](int,std::span<const GraphAccess>){++launched;}},{2,gather},{3,noop}},
        [](Id,std::span<const GraphAccess>){},mode,retention);}
    catch(const std::logic_error&){rejected=true;}
    need(rejected&&!launched,"release capacity preflight");
    // Both actual producer and actual release failures quiesce every
    // submitted worker, and cannot produce a dependent ordered commit.
    for(unsigned phase:{1U,2U}){
        std::atomic<unsigned> active=0;std::atomic<bool> fault=false;unsigned bad_commit=0;rejected=false;
        auto wrap=[&](unsigned id,auto fn){return [&,id,fn](int cpu,std::span<const GraphAccess> a){
            ++active;struct Guard{std::atomic<unsigned>& a;~Guard(){--a;}} guard{active};
            if(phase==id&&((id==1&&a[2].version.object==1)||(id==2&&a[0].version.object==1))){
                fault=true;throw std::runtime_error("actual retained worker failure");
            }
            fn(cpu,a);
        };};
        try{execute_cpu_graph(req,48*1024*1024,inputs,{{1,wrap(1,scorer)},{2,wrap(2,gather)},{3,noop}},
            [&](Id id,std::span<const GraphAccess>){if(id==3)++bad_commit;},mode,retention);}
        catch(const std::logic_error&){rejected=true;}
        need(rejected&&fault&&!active&&!bad_commit,"actual retained failure quiescence");
    }
    std::ofstream f(argv[5],std::ios::binary);f.write(reinterpret_cast<const char*>(selected.data()),selected.size());need(bool(f),"output");
    std::cout<<"{\"mode\":\""<<(mode==GraphExecution::rolling?"rolling":"epoch")<<"\",\"workers\":"<<p.cpu_ids.size()<<",\"epochs\":"<<s.epochs<<",\"groups\":"<<groups<<",\"candidates\":"<<2*groups
      <<",\"gathers\":"<<ordinal<<",\"proofs\":"<<s.proofs<<",\"retired\":"<<s.retired<<",\"arena_bytes\":"<<s.arena_bytes
      <<",\"logical_version_bytes\":"<<s.logical_version_bytes<<",\"reused_bytes\":"<<s.reused_bytes<<",\"copied_input_bytes\":"<<s.copied_input_bytes
      <<",\"planning_ns\":"<<s.planning_ns<<",\"dispatch_ns\":"<<s.dispatch_ns<<",\"wait_ns\":"<<s.wait_ns
      <<",\"retirement_ns\":"<<s.retirement_ns<<",\"wall_ns\":"<<s.wall_ns<<",\"selected_bytes\":"<<selected.size()
      <<",\"alias_edges\":"<<s.alias_edges<<",\"cross_epoch_launches\":"<<s.cross_epoch_launches<<",\"early_retirements\":"<<s.early_retirements<<",\"ready_wait_ns\":"<<s.ready_wait_ns<<",\"setup_ns\":"<<s.setup_ns
      <<",\"retained_admitted\":"<<s.retained_admitted<<",\"retained_published\":"<<s.retained_published<<",\"retained_released\":"<<s.retained_released
      <<",\"release_priority_launches\":"<<s.release_priority_launches<<",\"peak_retained\":"<<s.peak_retained<<",\"retained_denials\":"<<s.retained_denials
      <<",\"peak_task_slots\":"<<s.peak_charged[Resource::task_slots]<<",\"release_capacity_denied\":true,\"producer_and_release_fault_quiesced\":true"
      <<",\"oracle_exact\":true,\"terminal_credits_zero\":true,\"swap_quiet\":true}\n";
    return 0;
}catch(const std::exception& e){std::cerr<<e.what()<<"\n";return 1;}}
