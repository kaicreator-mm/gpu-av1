#include "gav1/picture_semantic.hpp"
#include <algorithm>
#include <limits>
#include <numeric>
#include <stdexcept>

namespace gav1::r5 {
using namespace hetero;
namespace {
void need(bool b,const char* m){if(!b)throw std::invalid_argument(m);}
constexpr Id task_stride=128;
constexpr Id object_stride=128;
constexpr uint64_t max_plane_bytes=1920ull*1088;
Id object(unsigned f,PictureObject k,unsigned r){
    need(f<2&&r<max_regions&&unsigned(k)>=1&&unsigned(k)<=8,"object scope");
    return 1+f*object_stride+(unsigned(k)-1)*max_regions+r;
}
}
DataVersion picture_version(const PictureConfig& c,unsigned f,PictureObject k,unsigned r){
    need(c.session&&c.generation&&f<c.frames,"picture identity");
    return {c.session,object(f,k,r),c.generation};
}
SemanticWindow compile_picture_window(SemanticWindowCompiler& compiler,const PictureConfig& c,const PictureCapabilities& caps){
    need(c.session&&c.generation&&c.generation<=std::numeric_limits<Id>::max()/task_stride,"generation scope");
    need(c.strategy==PictureStrategy::staged_v1,"legacy strategy has separate owner");
    need(c.frames>=1&&c.frames<=2&&c.region_bytes.size()>=1&&c.region_bytes.size()<=max_regions&&c.candidates>=1&&c.candidates<=16,"bounded picture scope");
    uint64_t total=0;
    for(auto n:c.region_bytes){need(n&&n<=max_plane_bytes-total,"plane extent");total+=n;}
    for(unsigned i=0;i<caps.size();++i){
        if(i==unsigned(PictureStage::open_loop)&&c.frames==1)continue;
        need(!caps[i].empty()&&caps[i].size()<=8,"capability scope");
        for(const auto& v:caps[i])need(v.operation==operation(PictureStage(i))&&v.equivalence==equivalence(PictureStage(i)),"strategy capability mismatch");
    }
    const unsigned nr=static_cast<unsigned>(c.region_bytes.size());
    std::vector<uint64_t> offset(nr);
    for(unsigned r=1;r<nr;++r)offset[r]=offset[r-1]+c.region_bytes[r-1];
    std::vector<DeclaredVersion> vs;
    std::vector<VersionAlias> aliases;
    struct Body{Id id,domain,sequence;PictureStage stage;uint64_t items;std::vector<Dependency> deps;std::vector<DataAccess> access;};
    std::vector<Body> bodies;
    auto v=[&](unsigned f,PictureObject k,unsigned r=0){return picture_version(c,f,k,r);};
    auto declare=[&](DataVersion d,uint64_t bytes,bool external=false){
        // Closed window: only the synchronous ordered commit sink consumes
        // final output. No backing escapes, and no future reader is admitted.
        vs.push_back({d,bytes,external?VersionOrigin::external:VersionOrigin::produced,false,true});
    };
    auto read=[](DataVersion d,uint64_t bytes,uint64_t offset=0){return DataAccess{d,offset,bytes,false};};
    auto write=[](DataVersion d,uint64_t bytes){return DataAccess{d,0,bytes,true};};
    Id next=(c.generation-1)*task_stride+1,sequence=0;
    auto add=[&](PictureStage st,uint64_t items,std::vector<DataAccess> a,std::vector<Dependency> d={},bool ordered=false){
        const Id id=next++;
        bodies.push_back({id,ordered?1u:0u,ordered?(c.generation-1)*task_stride+(++sequence):0u,st,items,std::move(d),std::move(a)});
        return id;
    };
    std::array<Id,2> pub{};
    for(unsigned f=0;f<c.frames;++f){
        declare(v(f,PictureObject::original),total,true);
        // Logical alias only, canonical DataVersion used for every access.
        aliases.push_back({900+f,v(f,PictureObject::original)});
        declare(v(f,PictureObject::analysis),decision_bytes);
        add(PictureStage::analysis,total,{read(v(f,PictureObject::original),total),write(v(f,PictureObject::analysis),decision_bytes)});
        std::vector<Id> commits;
        for(unsigned r=0;r<nr;++r){
            const auto n=c.region_bytes[r],off=offset[r],cb=c.candidates*candidate_record_bytes;
            if(f){
                declare(v(f,PictureObject::search,r),cb);
                // Open-loop is deliberately independent of reconstructed refs.
                add(PictureStage::open_loop,c.candidates,{read(v(f,PictureObject::original),n,off),read(v(f-1,PictureObject::original),total),read(v(f,PictureObject::analysis),decision_bytes),write(v(f,PictureObject::search,r),cb)});
            }
            declare(v(f,PictureObject::shortlist,r),cb);
            std::vector<DataAccess> a{read(v(f,PictureObject::original),n,off),read(v(f,PictureObject::analysis),decision_bytes)};
            std::vector<Dependency> deps;
            if(f){
                a.push_back(read(v(f,PictureObject::search,r),cb));
                a.push_back(read(v(f-1,PictureObject::filtered),total));
                deps.push_back({pub[f-1],DependencyKind::committed});
            }
            // Conservative causal boundary: previous selected region must
            // have committed before any dependent candidate generation.
            if(r){a.push_back(read(v(f,PictureObject::recon,r-1),c.region_bytes[r-1]));deps.push_back({commits.back(),DependencyKind::committed});}
            a.push_back(write(v(f,PictureObject::shortlist,r),cb));
            add(PictureStage::shortlist,c.candidates,std::move(a),std::move(deps));
            declare(v(f,PictureObject::recon,r),n);
            declare(v(f,PictureObject::decision,r),decision_bytes);
            std::vector<DataAccess> b{read(v(f,PictureObject::original),n,off),read(v(f,PictureObject::shortlist,r),cb)};
            if(f)b.push_back(read(v(f-1,PictureObject::filtered),total));
            if(r)b.push_back(read(v(f,PictureObject::recon,r-1),c.region_bytes[r-1]));
            b.push_back(write(v(f,PictureObject::recon,r),n));b.push_back(write(v(f,PictureObject::decision,r),decision_bytes));
            commits.push_back(add(PictureStage::reconstruct,n,std::move(b),{},true));
        }
        declare(v(f,PictureObject::filtered),total);
        std::vector<DataAccess> fa;std::vector<Dependency> fd;
        for(unsigned r=0;r<nr;++r){fa.push_back(read(v(f,PictureObject::recon,r),c.region_bytes[r]));fd.push_back({commits[r],DependencyKind::committed});}
        fa.push_back(write(v(f,PictureObject::filtered),total));
        add(PictureStage::filter,total,std::move(fa),std::move(fd));
        declare(v(f,PictureObject::manifest),nr*decision_bytes);
        std::vector<DataAccess> pa{read(v(f,PictureObject::filtered),total)};
        for(unsigned r=0;r<nr;++r)pa.push_back(read(v(f,PictureObject::decision,r),decision_bytes));
        pa.push_back(write(v(f,PictureObject::manifest),nr*decision_bytes));
        pub[f]=add(PictureStage::publish,nr,std::move(pa),{},true);
    }
    need(bodies.size()<task_stride,"task bound");
    std::vector<TaskDeclaration> ts;ts.reserve(bodies.size());
    for(const auto& b:bodies)ts.push_back({{b.id,operation(b.stage),b.domain,b.sequence,b.deps,b.access,b.items},equivalence(b.stage),caps[unsigned(b.stage)]});
    // No external future consumers in this bounded closed-window profile.
    // Commit-only sink outputs are sealed; no observable/exported backing.
    auto result=compiler.compile(c.generation,{{vs,ts,aliases},{},true},{});
    need(result.status==WindowStatus::ok&&bool(result.window),"neutral declaration rejected");
    return std::move(*result.window);
}
}
