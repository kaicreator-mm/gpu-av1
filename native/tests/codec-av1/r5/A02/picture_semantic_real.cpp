#include "gav1/picture_semantic.hpp"
#include "hetero/cpu_graph.hpp"
#include "hetero/graph_provider_seam.hpp"
#include "hetero/physical_graph.hpp"
#include <algorithm>
#include <array>
#include <cstring>
#include <iostream>
#include <stdexcept>

using namespace hetero;
using namespace gav1::r5;
namespace {
std::atomic<unsigned> checks=0;
void need(bool b,const char* m){++checks;if(!b)throw std::runtime_error(m);}
template<class F> void rejects(F f){bool rejected=false;try{f();}catch(const std::exception&){rejected=true;}need(rejected,"expected rejection");}
uint64_t sum(std::span<const std::byte> x){uint64_t n=0;for(auto b:x)n+=std::to_integer<unsigned>(b);return n;}
void put(std::span<std::byte> x,uint64_t n){need(x.size()>=8,"put");std::memcpy(x.data(),&n,8);}
PictureCapabilities capabilities(){
    PictureCapabilities c;Credits q{};q[Resource::cpu_lanes]=q[Resource::task_slots]=q[Resource::event_slots]=1;
    for(unsigned i=0;i<c.size();++i){auto s=PictureStage(i);c[i].push_back({operation(s),8301+i,equivalence(s),1,DeviceKind::cpu,1,1920*1088,false,false,false,q});}
    return c;
}
const SemanticNode& writer(const SemanticGraph& g,DataVersion d){
    for(const auto& n:g.nodes)for(auto a:n.accesses)if(a.write&&a.data==d)return n;
    throw std::runtime_error("writer missing");
}
bool edge(const SemanticGraph& g,Id a,Id b,DependencyKind k){
    return std::any_of(g.edges.begin(),g.edges.end(),[&](const auto& e){return e.from==a&&e.to==b&&e.phase==k;});
}
void inspect(const PictureConfig& c,const SemanticGraph& g){
    const auto n=c.region_bytes.size();
    need(g.nodes.size()==(c.frames==2?6+5*n:3+2*n),"node extent");
    need(g.aliases.size()==c.frames,"logical aliases");
    for(unsigned f=0;f<c.frames;++f)need(g.aliases[f].target==picture_version(c,f,PictureObject::original),"alias canonical original");
    for(unsigned r=0;r<n;++r)if(c.frames==2){
        const auto& m=writer(g,picture_version(c,1,PictureObject::search,r));
        const auto& p=writer(g,picture_version(c,0,PictureObject::manifest));
        const auto& s=writer(g,picture_version(c,1,PictureObject::shortlist,r));
        need(!edge(g,p.task,m.task,DependencyKind::committed)&&edge(g,p.task,s.task,DependencyKind::committed),"open vs closed readiness");
        need(std::none_of(m.accesses.begin(),m.accesses.end(),[&](auto a){return a.data==picture_version(c,0,PictureObject::filtered);}),"open loop original only");
        need(std::any_of(s.accesses.begin(),s.accesses.end(),[&](auto a){return !a.write&&a.data==picture_version(c,0,PictureObject::filtered);}),"closed loop filtered");
    }
}
struct Outcome{uint64_t computed{},committed{},proofs{},retired{};};
Outcome execute(const PictureConfig& c,const SemanticGraph& g,bool fault,GraphExecution mode){
    auto host=discover_host(81);HostPolicy policy{};policy.reserve_bytes=8ull*1024*1024*1024;policy.ceilings[Resource::host_bytes]=64*1024*1024;policy.ceilings[Resource::cpu_lanes]=2;policy.ceilings[Resource::task_slots]=policy.ceilings[Resource::event_slots]=2;
    auto profile=admit_host(host,policy);need(profile.cpu_ids.size()==2,"host admission");
    std::array<HardwareDevice,1> hd{{{1,1,DeviceKind::cpu,true,2,{}}}};
    std::array<HardwareStorage,1> hs{{{1,Location::host,1024*1024,64}}};
    HardwareProfileView hw{91,host,profile,hd,hs,{}};
    auto caps=capabilities();std::vector<RegisteredVariant> reg;for(auto& a:caps)reg.push_back({a[0],{},ReaderProofMode::terminal});
    Credits cc{};cc[Resource::cpu_lanes]=cc[Resource::task_slots]=cc[Resource::event_slots]=1;
    Capability commit_cap{8390,8391,8392,1,DeviceKind::cpu,1,1920*1088,false,false,false,cc};
    reg.push_back({commit_cap,{},ReaderProofMode::terminal});std::array<RegisteredCommit,1> commits{{{1,commit_cap}}};
    std::vector<InitialReplica> init;for(auto v:g.versions)if(v.origin==VersionOrigin::external)init.push_back({v.id,1});
    std::vector<RouteCostQuery> rq;std::vector<CommitCostQuery> cq;std::vector<ConservativeCost> prices;
    auto query=[&](Capability cap,Id items){
        CostEvidenceKey k{};k.subject=CostSubject::compute;k.hardware=91;k.toolchain=k.driver=k.provider=1;k.operation=cap.operation;k.implementation=cap.implementation;k.equivalence=cap.equivalence;k.device=1;k.shape=k.precision=k.layout=k.residency=k.pressure=k.protocol=1;k.work_units=items;k.batch=k.workers=1;k.slots=k.link=k.bytes=0;
        if(std::none_of(prices.begin(),prices.end(),[&](auto& p){return p.key==k;}))prices.push_back({k,81,1,CostWindowKind::route_service,1000});
        return CostQuery{k,81,1,1,CostWindowKind::route_service};
    };
    for(const auto& n:g.nodes){rq.push_back({n.task,query(n.capabilities[0],n.work_items)});if(n.commit_domain)cq.push_back({n.task,query(commit_cap,n.work_items)});}
    auto logical=generate_logical_alternatives(g,hw,reg,{},{});need(logical.status==LogicalStatus::valid&&bool(logical.baseline),"logical generated");
    auto phys=lower_baseline_with_commits(*logical.baseline,hw,reg,init,rq,{},commits,cq,{},prices,{},16*1024*1024);
    if(phys.status!=PhysicalStatus::valid){
        std::cerr<<"physical status="<<unsigned(phys.status)<<" rejected="<<phys.rejected_task<<" plan="<<unsigned(phys.plan.status)<<" reason="<<phys.plan.reason<<" attempts="<<phys.plan.attempts<<"\n";
        for(auto& t:phys.routes)std::cerr<<"route "<<t.task<<" decision="<<unsigned(t.decision)<<" cost="<<unsigned(t.cost.status)<<"\n";
        for(auto& t:phys.commits)std::cerr<<"commit "<<t.task<<" decision="<<unsigned(t.decision)<<" cost="<<unsigned(t.cost.status)<<"\n";
    }
    need(phys.status==PhysicalStatus::valid&&bool(phys.request),"generated physical baseline");
    std::vector<std::byte> a(64),b(64);for(unsigned i=0;i<64;++i){a[i]=std::byte(i);b[i]=std::byte(i+3);}
    std::vector<GraphInput> inputs{{picture_version(c,0,PictureObject::original),a},{picture_version(c,1,PictureObject::original),b}};
    std::atomic<bool> injected=false;
    std::vector<GraphImplementation> impls;
    for(unsigned i=0;i<caps.size();++i)impls.push_back({caps[i][0].implementation,[i,fault,&injected](int,std::span<const GraphAccess> x){
        auto s=PictureStage(i);
        if(fault&&s==PictureStage::open_loop){injected=true;throw std::runtime_error("injected motion failure");}
        std::vector<std::span<const std::byte>> reads;std::vector<std::span<std::byte>> writes;
        for(auto z:x){if(!z.read.empty())reads.push_back(z.read);if(!z.write.empty())writes.push_back(z.write);}
        if(s==PictureStage::analysis){put(writes.at(0),sum(reads.at(0)));return;}
        if(s==PictureStage::open_loop||s==PictureStage::shortlist){
            uint64_t n=0;for(auto v:reads)n+=sum(v);
            for(size_t j=0;j<writes.at(0).size();++j)writes[0][j]=std::byte((n+j)%256);
            return;
        }
        if(s==PictureStage::reconstruct){
            auto src=reads.at(0);auto n=std::to_integer<unsigned>(reads.at(1)[0]);
            for(size_t j=0;j<src.size();++j)writes[0][j]=std::byte((std::to_integer<unsigned>(src[j])+n)%256);
            put(writes.at(1),sum(writes[0]));return;
        }
        if(s==PictureStage::filter){size_t at=0;for(auto v:reads)for(auto z:v)writes[0][at++]=z;return;}
        size_t at=0;for(size_t j=1;j<reads.size();++j){std::copy(reads[j].begin(),reads[j].end(),writes[0].begin()+at);at+=reads[j].size();}
    }});
    std::vector<Id> seen;std::array<uint64_t,2> manifests{};std::array<bool,2> published{};bool failed=false;
    try{
        auto st=execute_cpu_graph(phys.request->execution_view(),phys.request->control_bytes(),inputs,std::move(impls),[&](Id id,std::span<const GraphAccess> x){
            seen.push_back(id);
            for(auto z:x)for(unsigned f=0;f<2;++f)if(z.version==picture_version(c,f,PictureObject::manifest)&&!z.read.empty()){manifests[f]=sum(z.read);published[f]=true;}
        },mode);
        need(!fault,"fault returned success");
        need(st.computed==g.nodes.size()&&st.committed==seen.size()&&st.proofs==st.computed+st.committed&&st.terminal==Credits{}&&st.provider.failed==0,"actual proof and release");
        need(st.retired==g.versions.size(),"all versions retired");
        // Independent fixture oracle, not AV1 bitstream or codec quality proof.
        std::array<uint64_t,2> expected{};std::vector<unsigned> prev;
        auto byte_sum=[](uint64_t n){uint64_t s=0;for(unsigned i=0;i<8;++i)s+=(n>>(i*8))&255;return s;};
        for(unsigned f=0;f<2;++f){
            auto& src=f?b:a;uint64_t analysis=sum(src);std::vector<unsigned> recon;size_t off=0,previous_len=0;
            for(auto len:c.region_bytes){
                uint64_t q=sum(std::span(src).subspan(off,len))+byte_sum(analysis);
                if(f){uint64_t m=sum(std::span(src).subspan(off,len))+sum(a)+byte_sum(analysis);for(unsigned i=0;i<c.candidates*candidate_record_bytes;++i)q+=(m+i)%256;for(auto z:prev)q+=z;}
                if(off){for(size_t i=off-previous_len;i<off;++i)q+=recon[i];}
                uint64_t rs=0;for(size_t j=0;j<len;++j){unsigned z=(std::to_integer<unsigned>(src[off+j])+q)%256;recon.push_back(z);rs+=z;}
                expected[f]+=byte_sum(rs);off+=len;previous_len=len;
            }
            prev=std::move(recon);
        }
        need(published[0]&&published[1]&&manifests==expected,"independent selected reconstruction oracle");
        need(std::is_sorted(seen.begin(),seen.end()),"ordered commits");
        return {st.computed,st.committed,st.proofs,st.retired};
    }catch(const std::exception&){if(!fault)throw;failed=true;}
    need(failed&&injected&&!published[1],"failed motion cannot publish P");
    return {};
}
}
int main(){
 try{
    PictureConfig c{1,1,PictureStrategy::staged_v1,{32,32},2,4};
    auto caps=capabilities();SemanticWindowCompiler compiler(c.session);
    auto w=compile_picture_window(compiler,c,caps);inspect(c,w.graph);
    rejects([&]{compile_picture_window(compiler,c,caps);});
    auto bad=c;bad.generation=2;bad.strategy=PictureStrategy::legacy_r4;rejects([&]{compile_picture_window(compiler,bad,caps);});
    bad=c;bad.generation=2;bad.region_bytes={0};rejects([&]{compile_picture_window(compiler,bad,caps);});
    bad=c;bad.generation=2;bad.region_bytes=std::vector<uint64_t>(9,1);rejects([&]{compile_picture_window(compiler,bad,caps);});
    bad=c;bad.generation=2;bad.candidates=17;rejects([&]{compile_picture_window(compiler,bad,caps);});
    auto invalid=caps;invalid[0][0].equivalence=7101;bad=c;bad.generation=2;rejects([&]{compile_picture_window(compiler,bad,invalid);});
    need(compiler.generation()==1,"rejection atomic");
    auto forged=w.graph;forged.aliases[0].target.version=99;std::vector<TaskDeclaration> decl;for(auto& n:forged.nodes)decl.push_back(n.declaration());
    need(!generate_semantic_graph({forged.versions,decl,forged.aliases}).graph,"foreign alias rejected");
    auto epoch=execute(c,w.graph,false,GraphExecution::epoch_barrier);
    auto rolling=execute(c,w.graph,false,GraphExecution::rolling);
    execute(c,w.graph,true,GraphExecution::rolling);
    for(Id gen=2;gen<=32;++gen){c.generation=gen;auto x=compile_picture_window(compiler,c,caps);need(x.required_predecessor==gen-1&&compiler.tracked_objects()==w.graph.versions.size(),"bounded successive windows");}
    need(w.graph.nodes.front().task==1,"old graph immutable");
    std::cout<<"A02_PICTURE "<<checks.load()<<" checks; 32 windows; epoch "<<epoch.computed<<","<<epoch.committed<<","<<epoch.proofs<<","<<epoch.retired<<" rolling "<<rolling.computed<<","<<rolling.committed<<","<<rolling.proofs<<","<<rolling.retired<<" fault rejected\n";
 }catch(const std::exception& e){std::cerr<<e.what()<<"\n";return 1;}
}
