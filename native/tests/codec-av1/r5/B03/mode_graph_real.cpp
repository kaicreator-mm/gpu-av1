#include "gav1/picture_semantic.hpp"
#include "mode_batch.hpp"
#include <tuple>
// Reuse accepted A02 bounded graph fixture; only P shortlist is real B03 batch scoring.
// Expanded samples below are a nonnormative graph fixture, not AV1 motion compensation.
#include "hetero/cpu_graph.hpp"
#include "hetero/graph_provider_seam.hpp"
#include "hetero/physical_graph.hpp"
#include <algorithm>
#include <array>
#include <cstring>
#include <iostream>
#include <numeric>
#include <stdexcept>

using namespace hetero;
using namespace gav1::r5;
namespace {
std::atomic<unsigned> checks=0,batches=0;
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
    need(std::all_of(g.versions.begin(),g.versions.end(),[](const auto& v){return v.sealed_ephemeral&&!v.observable;}),"closed-window backing scope");
    for(const auto& node:g.nodes){
        need(node.operation>=8101&&node.operation<=8106&&node.equivalence==node.operation+100,"strategy namespace");
        for(const auto& cap:node.capabilities)need(cap.operation==node.operation&&cap.equivalence==node.equivalence,"variant exact identity");
    }
    for(unsigned f=0;f<c.frames;++f)for(unsigned r=1;r<n;++r){
        const auto& prior=writer(g,picture_version(c,f,PictureObject::recon,r-1));
        const auto& current=writer(g,picture_version(c,f,PictureObject::shortlist,r));
        need(edge(g,prior.task,current.task,DependencyKind::committed),"ordered causal region");
    }
    for(unsigned f=0;f<c.frames;++f)need(g.aliases[f].target==picture_version(c,f,PictureObject::original),"alias canonical original");
    for(unsigned r=0;r<n;++r)if(c.frames==2){
        const auto& m=writer(g,picture_version(c,1,PictureObject::search,r));
        const auto& p=writer(g,picture_version(c,0,PictureObject::manifest));
        const auto& s=writer(g,picture_version(c,1,PictureObject::shortlist,r));
        // Check transitive reachability, not merely absence of a direct edge.
        std::set<Id> reachable{p.task};
        for(auto id:g.topological_order)if(reachable.contains(id))
            for(const auto& e:g.edges)if(e.from==id)reachable.insert(e.to);
        need(!reachable.contains(m.task)&&edge(g,p.task,s.task,DependencyKind::committed),"open vs closed readiness");
        const auto& filtered=writer(g,picture_version(c,0,PictureObject::filtered));
        need(edge(g,filtered.task,s.task,DependencyKind::published),"filtered data publication");
        need(std::none_of(m.accesses.begin(),m.accesses.end(),[&](auto a){return a.data==picture_version(c,0,PictureObject::filtered);}),"open loop original only");
        need(std::any_of(s.accesses.begin(),s.accesses.end(),[&](auto a){return !a.write&&a.data==picture_version(c,0,PictureObject::filtered);}),"closed loop filtered");
    }
}
struct Outcome{uint64_t computed{},committed{},proofs{},retired{};};
// P-only bounded fixture: expand the actual versioned read spans into 32x32 YUV
// samples. This exercises rank through real graph readiness, not codec prediction.
std::array<uint32_t,4> scalar_order(std::span<const std::byte> source,std::span<const std::byte> ref,unsigned seed){
    std::array<uint32_t,4> sums{},order{0,1,2,3};
    for(unsigned c=0;c<4;++c){unsigned off=0;
        for(unsigned n:{32u,16u,16u}){
            for(unsigned y=0;y<n;y+=4)for(unsigned x=0;x<n;x+=4){
                auto at=off+y*n+x;
                auto a=std::to_integer<int>(source[at%source.size()]);
                auto b=std::to_integer<int>(ref[(at+(c?seed+c:0))%ref.size()]);
                sums[c]+=unsigned(std::abs(a-b));
            }
            off+=n*n;
        }
    }
    std::sort(order.begin()+1,order.end(),[&](unsigned a,unsigned b){return std::tuple(sums[a],a)<std::tuple(sums[b],b);});
    return order;
}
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
    const auto extent=std::accumulate(c.region_bytes.begin(),c.region_bytes.end(),uint64_t(0));
    need(extent<=256&&c.frames==2,"fixture extent");
    std::vector<std::byte> a(extent),b(extent);for(unsigned i=0;i<extent;++i){a[i]=std::byte(i%256);b[i]=std::byte((i+3)%256);}
    std::vector<GraphInput> inputs{{picture_version(c,0,PictureObject::original),a},{picture_version(c,1,PictureObject::original),b}};
    std::atomic<bool> injected=false;
    std::vector<GraphImplementation> impls;
    for(unsigned i=0;i<caps.size();++i)impls.push_back({caps[i][0].implementation,[i,fault,&injected,&c](int,std::span<const GraphAccess> x){
        auto s=PictureStage(i);
        if(fault&&s==PictureStage::open_loop){injected=true;throw std::runtime_error("injected motion failure");}
        std::vector<std::span<const std::byte>> reads;std::vector<std::span<std::byte>> writes;
        for(auto z:x){if(!z.read.empty())reads.push_back(z.read);if(!z.write.empty())writes.push_back(z.write);}
        if(s==PictureStage::analysis){put(writes.at(0),sum(reads.at(0)));return;}
        if(s==PictureStage::shortlist&&reads.size()>=4){
            unsigned region=c.region_bytes.size();
            for(unsigned r=0;r<c.region_bytes.size();++r)for(const auto& a:x)
                if(!a.write.empty()&&a.version==picture_version(c,1,PictureObject::shortlist,r))region=r;
            need(region<c.region_bytes.size()&&c.candidates==4,"exact P shortlist identity");
            auto has=[&](DataVersion v){return std::any_of(x.begin(),x.end(),[&](const auto& a){return a.version==v&&!a.read.empty();});};
            need(has(picture_version(c,1,PictureObject::original))&&has(picture_version(c,0,PictureObject::filtered))&&has(picture_version(c,1,PictureObject::search,region)),"actual P reference and proposal");
            if(region)need(has(picture_version(c,1,PictureObject::recon,region-1)),"actual prior region");
            need(reads.size()==4+unsigned(region!=0)&&writes.at(0).size()==64,"actual batch extent");
            auto source=reads[0],ref=reads[3];
            unsigned seed=std::to_integer<unsigned>(reads[2][0])+(region?unsigned(sum(reads[4])%ref.size()):0);
            constexpr unsigned extent=1536;
            std::array<uint8_t,extent> samples{};
            std::array<uint8_t,extent*4> predictions{};
            std::array<int32_t,8> vectors{0,0,0,4,0,8,0,12};
            std::array<uint32_t,4> scores{},order{};
            for(unsigned j=0;j<extent;++j){
                samples[j]=std::to_integer<uint8_t>(source[j%source.size()]);
                for(unsigned k=0;k<4;++k)predictions[k*extent+j]=std::to_integer<uint8_t>(ref[(j+(k?seed+k:0))%ref.size()]);
            }
            need(r5_mode_rank(32,4,4,samples.data(),samples.size(),predictions.data(),predictions.size(),vectors.data(),vectors.size(),scores.data(),scores.size(),order.data(),order.size())==4,"native graph batch");
            need(order==scalar_order(source,ref,seed),"graph scalar parity");
            for(unsigned k=0;k<4;++k){
                std::array<uint32_t,4> record{order[k],scores[order[k]],0,4*order[k]};
                std::memcpy(writes[0].data()+16*k,record.data(),16);
            }
            ++batches;return;
        }
        if(s==PictureStage::open_loop||s==PictureStage::shortlist){
            uint64_t n=0;for(auto v:reads)n+=sum(v);
            for(size_t j=0;j<writes.at(0).size();++j)writes[0][j]=std::byte((n+j)%256);
            return;
        }
        if(s==PictureStage::reconstruct){
            auto src=reads.at(0);bool inter=std::any_of(x.begin(),x.end(),[&](const auto& a){return !a.read.empty()&&a.version==picture_version(c,0,PictureObject::filtered);});
            auto n=std::to_integer<unsigned>(reads.at(1)[inter?16:0]);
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
                if(f){uint64_t m=sum(std::span(src).subspan(off,len))+sum(a)+byte_sum(analysis);q=m%256;}
                if(off){uint64_t neighbor=0;for(size_t i=off-previous_len;i<off;++i)neighbor+=recon[i];q+=f?neighbor%prev.size():neighbor;}
                if(f){std::vector<std::byte> ref;for(auto z:prev)ref.push_back(std::byte(z));q=scalar_order(std::span(src).subspan(off,len),ref,unsigned(q))[1];}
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
    need(batches==4,"two P regions in each of two successful executions");
    std::cout<<"B03_GRAPH_PASS "<<checks.load()<<" checks; batches="<<batches.load()<<" epoch "<<epoch.computed<<","<<epoch.committed<<","<<epoch.proofs<<","<<epoch.retired<<" rolling "<<rolling.computed<<","<<rolling.committed<<","<<rolling.proofs<<","<<rolling.retired<<" fault rejected\n";
 }catch(const std::exception& e){std::cerr<<e.what()<<"\n";return 1;}
}
