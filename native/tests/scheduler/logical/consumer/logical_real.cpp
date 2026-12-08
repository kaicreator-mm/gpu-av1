#include "hetero/logical_graph.hpp"
#include <set>
#include "hetero/cpu_provider.hpp"
#include <array>
#include <iostream>
#include <stdexcept>
using namespace hetero;
namespace {
using Vec=std::array<uint64_t,4>;
void need(bool x,const char* why){if(!x)throw std::runtime_error(why);}
}
int main(){
    auto host=discover_host(110);HostPolicy policy{};policy.reserve_bytes=8ULL*1024*1024*1024;
    policy.ceilings[Resource::host_bytes]=64*1024*1024;policy.ceilings[Resource::cpu_lanes]=2;
    policy.ceilings[Resource::task_slots]=policy.ceilings[Resource::event_slots]=4;
    auto p=admit_host(host,policy);need(p.cpu_ids.size()==2,"workers");
    std::array<HardwareDevice,1> hd{{{1,1,DeviceKind::cpu,true,2,{}}}};
    std::array<HardwareStorage,1> hs{{{1,Location::host,65536,64}}};
    HardwareProfileView hw{7,host,p,hd,hs,{}};
    Credits c{};c[Resource::cpu_lanes]=c[Resource::task_slots]=c[Resource::event_slots]=1;c[Resource::host_bytes]=4096;
    Capability cap{10,1,10,1,DeviceKind::cpu,1,8,true,true,true,c};
    std::array<Capability,1> caps{cap};std::array<RegisteredVariant,1> variants{{{cap,{},ReaderProofMode::terminal}}};
    Credits sum=c;for(auto& n:sum.v)n*=2;
    DataVersion in{1,1,1},mid{1,2,1},out{1,3,1},side{1,4,1};
    std::array<DeclaredVersion,4> vs{{{in,32,VersionOrigin::external,false,false},
       {mid,32,VersionOrigin::produced,false,true},{out,32,VersionOrigin::produced,true,false},{side,32,VersionOrigin::produced,true,false}}};
    std::array<DataAccess,2> a{{{in,0,32,false},{mid,0,32,true}}},b{{{mid,0,32,false},{out,0,32,true}}},d{{{in,0,32,false},{side,0,32,true}}};
    std::array<TaskDeclaration,3> ts{{{{1,10,0,0,{},a,4},10,caps},{{2,10,0,0,{},b,4},10,caps},{{3,10,0,0,{},d,4},10,caps}}};
    auto gen=generate_semantic_graph({vs,ts,{}});need(bool(gen.graph),"graph");const auto& g=*gen.graph;
    std::array<GroupMember,2> chain_members{{{1,cap},{2,cap}}},batch_members{{{1,cap},{3,cap}}};
    std::array<GroupMember,1> split_members{{{1,cap}}};
    std::array<DataVersion,1> hidden{mid};std::array<WorkSlice,2> slices{{{0,2},{2,2}}};
    GroupProposal chain{7,GroupKind::chain,chain_members,{},hidden,{sum,{},{}}};
    GroupProposal batch{8,GroupKind::batch,batch_members,{},{},{sum,{},{}}};
    GroupProposal split{9,GroupKind::split,split_members,slices,{},{sum,{},{}}};
    std::array<SemanticNode,2> cn{g.nodes[0],g.nodes[1]},bn{g.nodes[0],g.nodes[2]};
    std::array<SemanticNode,1> sn{g.nodes[0]};
    std::array<DeclaredVersion,3> cv{vs[0],vs[1],vs[2]},bv{vs[0],vs[1],vs[3]};
    std::array<DeclaredVersion,2> sv{vs[0],vs[1]};
    std::array<RegisteredGroup,3> groups{{{7,70,chain,cn,cv,7,p.snapshot},{8,80,batch,bn,bv,7,p.snapshot},{9,90,split,sn,sv,7,p.snapshot}}};
    std::array<GroupOutput,1> co{{{2,0,out,0,32}}};
    std::array<GroupOutput,2> bo{{{1,0,mid,0,32},{3,0,side,0,32}}},so{{{1,0,mid,0,16},{1,1,mid,16,16}}};
    std::array<GroupImplementation,3> impl{{{7,70,7,co},{8,80,8,bo},{9,90,9,so}}};
    auto generated=generate_logical_alternatives(g,hw,variants,groups,impl);
    need(generated.status==LogicalStatus::valid&&generated.baseline&&generated.alternatives.size()==3&&generated.rejected.empty(),"generated candidates");
    // Test-only serial witness consumes generated boundaries and baseline.
    Vec x{},m{},y{},z{};
    // Same registered implementation handles all instances of the same
    // operation using declared input/output identities, not task IDs.
    auto backing=[&](DataVersion v)->Vec& {
        if(v==in)return x;
        if(v==mid)return m;
        if(v==out)return y;
        if(v==side)return z;
        throw std::runtime_error("unknown data backing");
    };
    auto unary=[&](std::span<const DataAccess> access,uint64_t delta){
        need(access.size()==2&&!access[0].write&&access[1].write,"unary access");
        need(access[0].bytes==32&&access[1].bytes==32&&!access[0].offset&&!access[1].offset,"extent");
        auto& src=backing(access[0].data);auto& dst=backing(access[1].data);
        for(size_t i=0;i<4;++i)dst[i]=src[i]+delta;
    };
    CpuProvider provider(p,{4,64,8},{
        {cap.implementation,[&](int,std::span<const DataAccess> access,std::span<const std::byte>){unary(access,1);}},
        {impl[0].implementation,[&](int,std::span<const DataAccess> access,std::span<const std::byte>){unary(access,2);}},
        {impl[1].implementation,[&](int,std::span<const DataAccess> access,std::span<const std::byte>){
            need(access.size()==3&&!access[0].write&&access[1].write&&access[2].write,"batch access");
            auto& src=backing(access[0].data);
            for(size_t j=1;j<3;++j){auto& dst=backing(access[j].data);for(size_t i=0;i<4;++i)dst[i]=src[i]+1;}
        }},
        {impl[2].implementation,[&](int,std::span<const DataAccess> access,std::span<const std::byte>){
            need(access.size()==2&&!access[0].write&&access[1].write,"split access");
            auto& src=backing(access[0].data);auto& dst=backing(access[1].data);
            for(auto sl:slices)for(uint64_t i=sl.begin;i<sl.begin+sl.count;++i)dst[i]=src[i]+1;
        }}});
    CreditLedger ledger(p.admitted);Id id=100;unsigned proofs=0;
    auto run=[&](Id implementation,Credits charge,std::span<const DataAccess> access){
        auto op=ledger.operation(id++);auto t=ledger.admit(charge,op);need(bool(t),"admit");
        auto event=provider.submit({implementation,op,access,{}});need(event->quiesce(),"quiesce");
        auto proof=event->proof();need(bool(proof),"real proof");ledger.complete(*t,*proof);++proofs;
    };
    unsigned comparisons=0;
    auto execute=[&](const LogicalGroup* group){
        if(group)need(validate_logical_group(g,*group,hw,variants,groups,impl)==LogicalHandoff::valid,"current candidate handoff");
        m.fill(UINT64_MAX);y.fill(UINT64_MAX);z.fill(UINT64_MAX);
        const auto& baseline=*generated.baseline;
        std::set<Id> done;
        auto member=[&](Id id){return group&&std::any_of(group->members.begin(),group->members.end(),[&](const auto& v){return v.task==id;});};
        auto node=[&](Id id)->const SemanticNode&{
            for(const auto& n:baseline.nodes)if(n.task==id)return n;
            throw std::runtime_error("unknown task");
        };
        auto ready=[&](Id id){for(const auto& e:baseline.edges)if(e.to==id&&!done.contains(e.from))return false;return true;};
        while(done.size()!=baseline.nodes.size()){
            auto before=done.size();
            for(auto id:baseline.topological_order){
                if(done.contains(id))continue;
                if(member(id)){
                    bool group_ready=true;
                    for(const auto& e:group->boundary)if(member(e.to)&&!done.contains(e.from))group_ready=false;
                    if(!group_ready)continue;
                    std::vector<DataAccess> access;
                    for(const auto& mbr:group->members)for(auto v:node(mbr.task).accesses){
                        if(std::find(group->hidden.begin(),group->hidden.end(),v.data)!=group->hidden.end())continue;
                        if(std::none_of(access.begin(),access.end(),[&](const auto& a){return a.data==v.data&&a.offset==v.offset&&a.bytes==v.bytes&&a.write==v.write;}))access.push_back(v);
                    }
                    run(group->implementation,group->charge,access);
                    for(const auto& mbr:group->members)done.insert(mbr.task);
                }else if(ready(id)){
                    const auto& n=node(id);
                    need(n.capabilities.size()==1,"fixture single baseline route");
                    run(n.capabilities.front().implementation,n.capabilities.front().resources,n.accesses);done.insert(id);
                }
            }
            need(done.size()>before,"candidate cannot make progress");
        }
    };
    for(uint64_t k=0;k<32;++k){
        for(size_t i=0;i<4;++i)x[i]=k*17+i*3;
        execute(nullptr);const auto original_y=y,original_z=z,original_m=m;
        for(const auto& candidate:generated.alternatives){
            execute(&candidate);
            need(y==original_y&&z==original_z,"generated observable differential");
            if(std::find(candidate.hidden.begin(),candidate.hidden.end(),mid)==candidate.hidden.end())
                need(m==original_m,"generated nonhidden intermediate");
            for(size_t i=0;i<4;++i)need(y[i]==x[i]+2&&z[i]==x[i]+1,"independent oracle");
            ++comparisons;
        }
    }
    auto s=provider.stats();need(s.submitted==proofs&&s.completed==proofs&&!s.failed&&ledger.used()==Credits{},"terminal zero");
    need(swap_quiet(host,discover_host(111)),"swap quiet");
    std::cout<<"generated logical candidates: "<<comparisons<<" differential comparisons; "<<proofs<<" actual operations/proofs; terminal zero\n";
}
