#include "hetero/transform_mapping.hpp"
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
    auto verify=[&](const GroupProposal& prop,const GroupImplementation& m){return verify_group_outputs(g,prop,hw,variants,groups,m,impl);};
    need(verify(chain,impl[0])==MappingStatus::valid&&verify(batch,impl[1])==MappingStatus::valid&&verify(split,impl[2])==MappingStatus::valid,"registered maps");
    auto wrong=impl[0];wrong.implementation=99;need(verify(chain,wrong)==MappingStatus::registration,"unknown grouped implementation");
    co[0].version=mid;need(verify(chain,impl[0])==MappingStatus::coverage,"hidden output cannot escape");co[0].version=out;
    so[1].offset=8;need(verify(split,impl[2])==MappingStatus::coverage,"overlapping output");so[1].offset=16;
    so[1].bytes=8;need(verify(split,impl[2])==MappingStatus::coverage,"missing output bytes");so[1].bytes=16;
    bo[1].version=mid;need(verify(batch,impl[1])==MappingStatus::coverage,"misrouted member output");bo[1].version=side;
    // Two distinct neutral graph families: fanout (batch), producer chain
    // (fusion and split). Native provider executes registered bodies.
    Vec x{},m{},y{},z{};
    CpuProvider provider(p,{4,64,8},{
        {1,[&](int,std::span<const DataAccess>,std::span<const std::byte>){for(size_t i=0;i<4;++i)m[i]=x[i]+1;}},
        {2,[&](int,std::span<const DataAccess>,std::span<const std::byte>){for(size_t i=0;i<4;++i)y[i]=m[i]+1;}},
        {3,[&](int,std::span<const DataAccess>,std::span<const std::byte>){for(size_t i=0;i<4;++i)z[i]=x[i]+1;}},
        {7,[&](int,std::span<const DataAccess>,std::span<const std::byte>){for(size_t i=0;i<4;++i)y[i]=x[i]+2;}},
        {8,[&](int,std::span<const DataAccess>,std::span<const std::byte>){for(size_t i=0;i<4;++i)m[i]=z[i]=x[i]+1;}},
        {9,[&](int,std::span<const DataAccess>,std::span<const std::byte>){for(auto sl:slices)for(uint64_t i=sl.begin;i<sl.begin+sl.count;++i)m[i]=x[i]+1;}}});
    CreditLedger ledger(p.admitted);Id id=100;unsigned proofs=0;
    auto run=[&](Id implementation,Credits charge,std::span<const DataAccess> access){
        auto op=ledger.operation(id++);auto t=ledger.admit(charge,op);need(bool(t),"admit");
        auto event=provider.submit({implementation,op,access,{}});need(event->quiesce(),"quiesce");
        auto proof=event->proof();need(bool(proof),"real proof");ledger.complete(*t,*proof);++proofs;
    };
    std::array<DataAccess,2> ca{{{in,0,32,false},{out,0,32,true}}};
    std::array<DataAccess,3> ba{{{in,0,32,false},{mid,0,32,true},{side,0,32,true}}};
    for(uint64_t k=0;k<32;++k){
        for(size_t i=0;i<4;++i)x[i]=k*17+i*3;
        run(1,c,a);run(2,c,b);run(3,c,d);auto original_y=y,original_z=z,original_m=m;
        y.fill(UINT64_MAX);run(impl[0].implementation,verify_group(g,chain,hw,variants,groups).charge,ca);
        need(y==original_y,"chain differential");
        m.fill(UINT64_MAX);z.fill(UINT64_MAX);run(impl[1].implementation,verify_group(g,batch,hw,variants,groups).charge,ba);
        need(m==original_m&&z==original_z,"batch differential");
        m.fill(UINT64_MAX);run(impl[2].implementation,verify_group(g,split,hw,variants,groups).charge,a);
        run(2,c,b);need(m==original_m&&y==original_y,"split differential");
        for(size_t i=0;i<4;++i)need(y[i]==x[i]+2&&z[i]==x[i]+1,"independent oracle");
    }
    // Reuse candidate has a complete old-reader set and real terminal
    // obligations, not a numeric task label pretending to be proof.
    SlotBinding old{1,1,0,32,mid},next{1,1,0,32,side};
    auto reuse=verify_slot_reuse(g,old,next);
    need(reuse&&reuse.next_writer==3&&reuse.terminal_predecessors==std::vector<Id>{1,2},"whole-slot reuse obligation");
    auto partial=next;partial.offset=8;need(verify_slot_reuse(g,old,partial).status==ReuseStatus::binding,"partial alias");
    auto bad=g;bad.topological_order={1,3,2};need(verify_slot_reuse(bad,old,next).status==ReuseStatus::order,"reader after overwrite");
    auto persistent=old;persistent.version=out;need(verify_slot_reuse(g,persistent,next).status==ReuseStatus::observable,"observable version");
    auto s=provider.stats();need(s.submitted==proofs&&s.completed==proofs&&!s.failed&&ledger.used()==Credits{},"terminal zero");
    need(swap_quiet(host,discover_host(111)),"swap quiet");
    std::cout<<"actual differential cases=32 transformations=96 provider operations="<<proofs<<" proofs="<<proofs<<" exact outputs; slot obligations and negative mappings pass; terminal zero\n";
}
