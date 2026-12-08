#include "hetero/transform_mapping.hpp"
#include <limits>
#include <set>
#include <tuple>

namespace hetero {
namespace {
using R=RewriteStatus;
bool access_equal(const DataAccess& a,const DataAccess& b){
    return std::tie(a.data,a.offset,a.bytes,a.write)==std::tie(b.data,b.offset,b.bytes,b.write);
}
bool dep_equal(const Dependency& a,const Dependency& b){return a.task==b.task&&a.kind==b.kind;}
bool version_equal(const DeclaredVersion& a,const DeclaredVersion& b){
    return std::tie(a.id,a.bytes,a.origin,a.observable,a.sealed_ephemeral)==
           std::tie(b.id,b.bytes,b.origin,b.observable,b.sealed_ephemeral);
}
bool alias_equal(const VersionAlias& a,const VersionAlias& b){return a.name==b.name&&a.target==b.target;}
bool node_equal(const SemanticNode& a,const SemanticNode& b){
    return std::tie(a.task,a.operation,a.commit_domain,a.sequence,a.equivalence,a.work_items)==
           std::tie(b.task,b.operation,b.commit_domain,b.sequence,b.equivalence,b.work_items)&&
        std::equal(a.dependencies.begin(),a.dependencies.end(),b.dependencies.begin(),b.dependencies.end(),dep_equal)&&
        std::equal(a.accesses.begin(),a.accesses.end(),b.accesses.begin(),b.accesses.end(),access_equal);
}
bool caps_equal(const SemanticNode& a,const SemanticNode& b){
    return std::equal(a.capabilities.begin(),a.capabilities.end(),b.capabilities.begin(),b.capabilities.end(),same_capability);
}
// Check the supplied graph against independently regenerated canonical
// descriptors. Do not trust optimizer-supplied edge lists or topo labels.
RewriteResult integrity(const SemanticGraph& g){
    constexpr size_t limit=4096;
    if(g.nodes.empty()||g.nodes.size()>limit||g.versions.size()>limit||
       g.aliases.size()>limit||g.edges.size()>2*limit||
       g.topological_order.size()!=g.nodes.size())return {R::bounds,0};
    std::vector<TaskDeclaration> ts;
    ts.reserve(g.nodes.size());
    for(const auto& n:g.nodes)ts.push_back(n.declaration());
    auto canonical=generate_semantic_graph({g.versions,ts,g.aliases});
    if(!canonical.graph)return {R::invalid_graph,0};
    const auto& c=*canonical.graph;
    if(!std::equal(g.versions.begin(),g.versions.end(),c.versions.begin(),c.versions.end(),version_equal))return {R::version,0};
    if(!std::equal(g.aliases.begin(),g.aliases.end(),c.aliases.begin(),c.aliases.end(),alias_equal))return {R::alias,0};
    for(size_t i=0;i<g.nodes.size();++i)
        if(!node_equal(g.nodes[i],c.nodes[i])||!caps_equal(g.nodes[i],c.nodes[i]))return {R::invalid_graph,g.nodes[i].task};
    if(g.edges!=c.edges)return {R::edge,0};
    std::map<Id,size_t> position;
    for(size_t i=0;i<g.topological_order.size();++i)
        if(!position.emplace(g.topological_order[i],i).second)return {R::order,g.topological_order[i]};
    for(const auto& n:g.nodes)if(!position.contains(n.task))return {R::order,n.task};
    for(const auto& e:g.edges)if(position.at(e.from)>=position.at(e.to))return {R::order,e.to};
    return {R::valid,0};
}
}
RewriteResult verify_identity_rewrite(const SemanticGraph& a,const SemanticGraph& b,
        const HardwareProfileView& profile,std::span<const RegisteredVariant> registry){
    auto check=integrity(a);if(!check)return check;
    check=integrity(b);if(!check)return check;
    if(!std::equal(a.versions.begin(),a.versions.end(),b.versions.begin(),b.versions.end(),version_equal))return {R::version,0};
    if(!std::equal(a.aliases.begin(),a.aliases.end(),b.aliases.begin(),b.aliases.end(),alias_equal))return {R::alias,0};
    if(a.nodes.size()!=b.nodes.size())return {R::task,0};
    if(a.edges!=b.edges)return {R::edge,0};
    for(size_t i=0;i<a.nodes.size();++i){
        const auto& x=a.nodes[i];const auto& y=b.nodes[i];
        if(!node_equal(x,y))return {R::task,x.task};
        for(const auto& cap:y.capabilities){
            if(std::none_of(x.capabilities.begin(),x.capabilities.end(),
                  [&](const auto& old){return same_capability(old,cap);})||
               admit_variant(profile,y.declaration(),cap,registry)!=VariantAdmission::eligible)
                return {R::capability,x.task};
        }
    }
    return {R::valid,0};
}
std::optional<Credits> group_charge(const GroupEnvelope& e,const Credits& caps) noexcept {
    if(!e.work.valid()||!e.retained.valid()||!e.release.valid()||!caps.valid()||
       !e.work[Resource::task_slots]||!e.work[Resource::event_slots])return {};
    if(e.retained!=Credits{}&&(!e.release[Resource::task_slots]||!e.release[Resource::event_slots]))return {};
    if(e.retained==Credits{}&&e.release!=Credits{})return {};
    Credits charged{};
    for(size_t i=0;i<charged.v.size();++i){
        if(e.retained.v[i]>e.work.v[i]||e.release.v[i]>UINT64_MAX-e.retained.v[i])return {};
        charged.v[i]=std::max(e.work.v[i],e.retained.v[i]+e.release.v[i]);
        if(charged.v[i]>caps.v[i])return {};
    }
    return charged;
}
GroupResult verify_group(const SemanticGraph& g,const GroupProposal& p,
        const HardwareProfileView& hw,std::span<const RegisteredVariant> variants,
        std::span<const RegisteredGroup> registry){
    using S=GroupStatus;
    auto reject=[](S s){return GroupResult{s,{},{}};};
    if(!p.rule||p.members.empty()||p.members.size()>64||p.slices.size()>64||
       p.hidden.size()>4096||registry.size()>4096)return reject(S::bounds);
    if(!integrity(g))return reject(S::graph);
    const RegisteredGroup* cert=nullptr;
    for(const auto& r:registry)if(r.rule==p.rule){if(cert)return reject(S::registration);cert=&r;}
    if(!cert||!cert->provider_receipt||cert->hardware_identity!=hw.hardware_identity||
       cert->snapshot!=hw.admission.snapshot||cert->exact.rule!=p.rule||cert->exact.kind!=p.kind||
       !std::equal(p.members.begin(),p.members.end(),cert->exact.members.begin(),cert->exact.members.end(),
         [](const auto& a,const auto& b){return a.task==b.task&&same_capability(a.route,b.route);})||
       !std::equal(p.slices.begin(),p.slices.end(),cert->exact.slices.begin(),cert->exact.slices.end())||
       !std::equal(p.hidden.begin(),p.hidden.end(),cert->exact.hidden.begin(),cert->exact.hidden.end())||
       p.envelope.work!=cert->exact.envelope.work||p.envelope.retained!=cert->exact.envelope.retained||
       p.envelope.release!=cert->exact.envelope.release||cert->source_nodes.size()!=p.members.size())
        return reject(S::registration);
    if(p.kind!=GroupKind::batch&&p.kind!=GroupKind::chain&&p.kind!=GroupKind::split)return reject(S::registration);
    if((p.kind==GroupKind::split)!=(p.members.size()==1)||
       (p.kind!=GroupKind::split&&!p.slices.empty())||
       (p.kind!=GroupKind::chain&&!p.hidden.empty()))return reject(S::coverage);
    std::map<Id,const SemanticNode*> nodes;
    for(const auto& n:g.nodes)nodes.emplace(n.task,&n);
    std::map<Id,size_t> member;
    Credits minimum{};
    auto add=[&](const Credits& c){
        for(size_t i=0;i<c.v.size();++i){
            if(c.v[i]>UINT64_MAX-minimum.v[i])return false;
            minimum.v[i]+=c.v[i];
        }
        return true;
    };
    std::set<DataVersion> touched;
    const auto& first=p.members.front().route;
    for(size_t i=0;i<p.members.size();++i){
        const auto& m=p.members[i];auto it=nodes.find(m.task);
        if(it==nodes.end()||!member.emplace(m.task,i).second)return reject(S::member);
        const auto& n=*it->second;
        if(!node_equal(n,cert->source_nodes[i])||!caps_equal(n,cert->source_nodes[i]))return reject(S::registration);
        for(const auto& a:n.accesses)touched.insert(a.data);
        if(n.commit_domain)return reject(S::dependency); // commit mapping not supported in group v1
        if(m.route.device!=first.device||m.route.kind!=first.kind||
           admit_variant(hw,n.declaration(),m.route,variants)!=VariantAdmission::eligible)return reject(S::capability);
        if(p.kind==GroupKind::batch&&(!m.route.batch||m.route.operation!=first.operation||
           m.route.implementation!=first.implementation||m.route.equivalence!=first.equivalence||
           n.work_items!=nodes.at(p.members.front().task)->work_items))return reject(S::capability);
        if(p.kind==GroupKind::chain&&!m.route.fuse)return reject(S::capability);
        if(p.kind==GroupKind::split&&!m.route.split)return reject(S::capability);
        if(p.kind!=GroupKind::split&&!add(m.route.resources))return reject(S::envelope);
    }
    if(cert->source_versions.size()!=touched.size())return reject(S::registration);
    size_t vi=0;
    for(const auto& v:g.versions)if(touched.contains(v.id)){
        if(!version_equal(v,cert->source_versions[vi++]))return reject(S::registration);
    }
    if(p.kind==GroupKind::split){
        const auto& n=*nodes.at(p.members.front().task);
        if(p.slices.size()<2)return reject(S::coverage);
        uint64_t next=0;
        for(auto s:p.slices){
            if(s.begin!=next||!s.count||s.count>n.work_items-next||
               s.count<first.min_items||s.count>first.max_items)return reject(S::coverage);
            next+=s.count;
            if(!add(first.resources))return reject(S::envelope);
        }
        if(next!=n.work_items)return reject(S::coverage);
    }
    // Boundary obligations are returned exactly, not collapsed into
    // fake completion identities. Reject contraction cycles (external
    // paths between any two members) and preserve all phases.
    std::map<Id,std::vector<Id>> children;
    std::set<std::pair<size_t,size_t>> chain_links;
    std::vector<SemanticEdge> boundary;
    for(const auto& e:g.edges){
        bool from=member.contains(e.from),to=member.contains(e.to);
        children[e.from].push_back(e.to);
        if(from&&to){
            if(p.kind!=GroupKind::chain||member.at(e.from)>=member.at(e.to)||
               e.origin!=SemanticEdgeOrigin::data_publication||e.phase!=DependencyKind::published)
                return reject(S::dependency);
            chain_links.emplace(member.at(e.from),member.at(e.to));
        }else if(from||to){
            if(e.phase==DependencyKind::committed)return reject(S::dependency);
            boundary.push_back(e);
        }
    }
    std::set<Id> visited;std::vector<Id> todo;
    for(const auto& e:boundary)if(member.contains(e.from))todo.push_back(e.to);
    for(size_t i=0;i<todo.size();++i){
        Id id=todo[i];
        if(member.contains(id))return reject(S::dependency);
        if(!visited.insert(id).second)continue;
        for(Id child:children[id])todo.push_back(child);
    }
    if(p.kind==GroupKind::chain){
        for(size_t i=1;i<p.members.size();++i)if(!chain_links.contains({i-1,i}))return reject(S::dependency);
        std::set<DataVersion> internal;
        for(const auto& e:g.edges)if(member.contains(e.from)&&member.contains(e.to)){
            if(!e.version)return reject(S::intermediate);
            internal.insert(*e.version);
        }
        std::set<DataVersion> hidden(p.hidden.begin(),p.hidden.end());
        if(hidden.size()!=p.hidden.size()||hidden!=internal)return reject(S::intermediate);
        for(const auto& v:g.versions)if(hidden.contains(v.id)){
            if(v.observable||!v.sealed_ephemeral||v.origin!=VersionOrigin::produced)return reject(S::intermediate);
        }
        for(const auto& a:g.aliases)if(hidden.contains(a.target))return reject(S::intermediate);
        for(const auto& n:g.nodes)if(!member.contains(n.task))
            for(const auto& a:n.accesses)if(hidden.contains(a.data))return reject(S::intermediate);
    }
    // Conservative initial envelope: sum all constituent full charges,
    // even when sequential execution could legally reuse storage later.
    for(size_t i=0;i<minimum.v.size();++i)if(p.envelope.work.v[i]<minimum.v[i])return reject(S::envelope);
    auto charged=group_charge(p.envelope,hw.admission.admitted);
    if(!charged)return reject(S::envelope);
    return {S::valid,*charged,std::move(boundary)};
}
MappingStatus verify_group_outputs(const SemanticGraph& g,const GroupProposal& p,
    const HardwareProfileView& hw,std::span<const RegisteredVariant> variants,
    std::span<const RegisteredGroup> groups,const GroupImplementation& candidate,
    std::span<const GroupImplementation> trusted){
    using S=MappingStatus;
    if(!verify_group(g,p,hw,variants,groups))return S::group;
    if(!candidate.implementation||candidate.rule!=p.rule||!candidate.provider_receipt||
       candidate.outputs.size()>4096||trusted.size()>4096)return S::registration;
    const GroupImplementation* reg=nullptr;
    for(const auto& r:trusted)if(r.rule==p.rule){
        if(reg)return S::registration;
        reg=&r;
    }
    if(!reg||reg->implementation!=candidate.implementation||
       reg->provider_receipt!=candidate.provider_receipt||
       !std::equal(candidate.outputs.begin(),candidate.outputs.end(),reg->outputs.begin(),reg->outputs.end()))return S::registration;
    for(const auto& group:groups)if(group.rule==p.rule&&group.provider_receipt!=candidate.provider_receipt)return S::registration;
    std::set<DataVersion> hidden(p.hidden.begin(),p.hidden.end());
    std::map<std::pair<Id,DataVersion>,uint64_t> expected;
    for(const auto& m:p.members)for(const auto& n:g.nodes)if(n.task==m.task)
        for(const auto& a:n.accesses)if(a.write&&!hidden.contains(a.data))expected.emplace(std::pair{m.task,a.data},a.bytes);
    std::map<std::pair<Id,DataVersion>,std::vector<GroupOutput>> mapped;
    for(auto o:candidate.outputs){
        auto key=std::pair{o.member,o.version};
        if(!expected.contains(key)||!o.bytes||o.offset>expected.at(key)||o.bytes>expected.at(key)-o.offset)return S::coverage;
        mapped[key].push_back(o);
    }
    if(mapped.size()!=expected.size())return S::coverage;
    for(const auto& [key,bytes]:expected){
        auto& parts=mapped.at(key);
        const size_t count=p.kind==GroupKind::split?p.slices.size():1;
        if(parts.size()!=count)return S::coverage;
        std::sort(parts.begin(),parts.end(),[](auto a,auto b){return a.part<b.part;});
        uint64_t cursor=0;
        for(size_t i=0;i<count;++i){
            if(parts[i].part!=i||parts[i].offset!=cursor)return S::coverage;
            cursor+=parts[i].bytes;
        }
        if(cursor!=bytes)return S::coverage;
    }
    return S::valid;
}
ReuseResult verify_slot_reuse(const SemanticGraph& g,const SlotBinding& a,const SlotBinding& b){
    using S=ReuseStatus;
    auto reject=[](S s){return ReuseResult{s,0,{}};};
    if(!integrity(g))return reject(S::graph);
    if(!a.allocation||!a.storage||!a.bytes||a.offset>UINT64_MAX-a.bytes||
       a.allocation!=b.allocation||a.storage!=b.storage||a.offset!=b.offset||
       a.bytes!=b.bytes)return reject(S::binding);
    const DeclaredVersion *old=nullptr,*next=nullptr;
    for(const auto& v:g.versions){if(v.id==a.version)old=&v;if(v.id==b.version)next=&v;}
    if(!old||!next||old->bytes!=a.bytes||next->bytes!=b.bytes||
       a.version.session!=b.version.session||!(a.version<b.version)||
       old->origin!=VersionOrigin::produced||next->origin!=VersionOrigin::produced)return reject(S::version);
    if(old->observable||!old->sealed_ephemeral)return reject(S::observable);
    for(const auto& alias:g.aliases)if(alias.target==a.version)return reject(S::observable);
    Id previous_writer=0,next_writer=0;
    std::set<Id> obligations;
    for(const auto& n:g.nodes)for(const auto& x:n.accesses){
        if(x.data==a.version){
            if(x.write)previous_writer=n.task;
            obligations.insert(n.task);
        }
        if(x.data==b.version&&x.write)next_writer=n.task;
    }
    if(!previous_writer||!next_writer||obligations.contains(next_writer))return reject(S::order);
    // Require old producer and every reader before new writer in the
    // proposed conservative linearization. Added terminal obligations
    // therefore cannot introduce a cycle in the validated graph.
    std::map<Id,size_t> pos;
    for(size_t i=0;i<g.topological_order.size();++i)pos.emplace(g.topological_order[i],i);
    for(auto id:obligations)if(pos.at(id)>=pos.at(next_writer))return reject(S::order);
    // Commit-domain effects are not proven by a provider terminal event.
    // Conservative subset excludes them entirely for old-version users.
    for(const auto& n:g.nodes)if(obligations.contains(n.task)&&n.commit_domain)return reject(S::observable);
    return {S::valid,next_writer,{obligations.begin(),obligations.end()}};
}
}
