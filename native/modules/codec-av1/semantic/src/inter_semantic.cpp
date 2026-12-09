#include "gav1/inter_semantic.hpp"
#include <algorithm>
#include <stdexcept>
namespace gav1 {
using namespace hetero;
namespace {
using B=CodecBuffer;using S=InterStage;
void require(bool b,const char* m){if(!b)throw std::runtime_error(m);}
B plane(unsigned i){return B(unsigned(B::source_y)+i);}
bool equal_bytes(CodecBytes a,CodecBytes b){return a.size()==b.size()&&std::equal(a.begin(),a.end(),b.begin());}
bool disjoint(CodecBytes a,CodecBytes b){
    const auto x=reinterpret_cast<uintptr_t>(a.data()),y=reinterpret_cast<uintptr_t>(b.data());
    return x<=y?y-x>=a.size():x-y>=b.size();
}
bool observable(B b){return b==B::visible_reference||b==B::committed_packet||b==B::committed_recon;}
CodecBytes backing(const CodecBinding& b){return b.writer?*b.output:b.input;}
}
VersionedGop::VersionedGop(Id session,uint32_t w,uint32_t h,bool split_rd,unsigned numeric_window,bool intra_analysis):
    session_(session),sb_(Id(w/64)*((h+63)/64)),width_(w),height_(h),
    extents_{size_t(w)*(h==1080?1088:h),size_t(w)*(h==1080?1088:h)/4,size_t(w)*(h==1080?1088:h)/4},
    visible_(size_t(w)*h*3/2),compiler_(session),split_rd_(split_rd),numeric_window_(numeric_window),intra_analysis_(intra_analysis){
    require(!numeric_window_||(split_rd_&&(numeric_window_==2||numeric_window_==4)),"numeric window scope");
    require(session&&((w==640&&h==384)||(w==1920&&h==1080)),"GOP geometry");
}
DataVersion VersionedGop::version(B b)const{
    if(b==B::visible_reference)return {session_,unsigned(B::committed_recon)+1,1};
    return {session_,unsigned(b)+1,frame_};
}
Id VersionedGop::task_id(const InterStageTask& t)const{
    return (frame_-1)*2048+(t.stage==S::prepare?1:t.id+1);
}
SemanticWindow VersionedGop::begin(const InterFrontier& f){
    require(!failed_&&!active_&&phase_!=Phase::done,"GOP not ready");
    failed_=true; // any exception poisons this owner
    const bool inter=frame_==2;
    require(f.split_rd==(split_rd_&&inter&&phase_==Phase::raster),"split RD scope");
    require(bool(f.intra_prepare)==(intra_analysis_&&!inter&&phase_==Phase::raster),"intra analysis scope");
    require(bool(f.numeric_group)==(numeric_window_&&inter&&phase_==Phase::raster),"numeric group scope");
    require(f.source_bytes==extents_&&f.reference_bytes==(inter?extents_:std::array<size_t,3>{}),"frame extents");
    require(!f.tasks.empty()&&f.tasks.size()<=8,"frontier size");
    std::map<B,const CodecBinding*> bindings;
    for(auto& b:f.bindings)require(bindings.emplace(b.role,&b).second,"duplicate byte binding");
    std::vector<DeclaredVersion> versions;
    std::vector<B> roles;
    exports_.clear();
    auto bind=[&](B role,size_t bytes,Id writer,bool export_it,bool new_external=false){
        require(bindings.contains(role),"missing byte binding");
        const auto& b=*bindings.at(role);
        require(bytes&&b.bytes==bytes&&b.writer==writer,"byte extent/writer");
        if(writer)require(b.output&&b.output->empty()&&b.input.empty(),"unpublished output");
        else{
            require(!b.output&&b.input.data()&&b.input.size()==bytes,"actual immutable input");
            if(!new_external){
                const auto it=prior_.find(version(role));
                require(it!=prior_.end()&&it->second.data()==b.input.data()&&it->second.size()==bytes,"unbound/stale import");
            }
        }
        versions.push_back({version(role),bytes,writer?VersionOrigin::produced:VersionOrigin::external,observable(role),false});
        roles.push_back(role);if(export_it)exports_.push_back(role);
    };
    auto count=f.tasks.size();
    if(phase_==Phase::prepare){
        require(!f.finalization&&count==1&&f.tasks[0].stage==S::prepare&&f.tasks[0].id==1&&f.tasks[0].ordinal==0&&f.tasks[0].items==1,"prepare order");
        bind(B::visible_source,visible_,0,false,true);
        if(inter)bind(B::visible_reference,visible_,0,false);
        for(unsigned i=0;i<(inter?6u:3u);++i)bind(plane(i),extents_[i%3],1,true);
    }else if(phase_==Phase::raster){
        const auto n=std::min<Id>(f.split_rd?(numeric_window_?numeric_window_:2):4,sb_-next_+1);
        require(!f.finalization&&count==n*(inter?2:1),"raster extent");
        for(unsigned i=0;i<(inter?6u:3u);++i)bind(plane(i),extents_[i%3],0,true);
    }else if(phase_==Phase::finish){
        require(f.finalization&&count==3,"finish extent");
        bind(B::staged_recon,visible_,2*sb_+3,true);
    }else{
        require(!f.finalization&&count==1&&f.tasks[0].stage==S::publication&&f.tasks[0].id==2*sb_+4&&f.tasks[0].ordinal==sb_+1&&f.tasks[0].items==1,"publication order");
        require(bindings.contains(B::staged_packet),"packet backing");
        const auto bytes=bindings.at(B::staged_packet)->bytes;
        require(bytes<=(width_==640?12500u:50000u),"packet cap");
        bind(B::staged_packet,bytes,0,false,true);
        bind(B::staged_recon,visible_,0,false);
        bind(B::committed_packet,bytes,2*sb_+4,true);
        bind(B::committed_recon,visible_,2*sb_+4,true);
    }
    require(roles.size()==bindings.size(),"unexpected byte binding");
    std::array<Capability,8> caps{};
    for(size_t i=0;i<caps.size();++i){
        Credits c{};c[Resource::cpu_lanes]=c[Resource::task_slots]=c[Resource::event_slots]=1;
        if(i<2)c[Resource::host_bytes]=512*1024; // numeric payload only
        Id op=7101+i;caps[i]={op,op,op,1,DeviceKind::cpu,1,i==0?35u:i==3?510u*6977u:1u,false,false,false,c};
    }
    caps[0].min_items=7;
    std::array<std::vector<Dependency>,8> deps;
    std::array<std::vector<DataAccess>,8> accesses;
    std::vector<TaskDeclaration> decls;
    for(size_t i=0;i<count;++i){
        const auto& t=f.tasks[i];const auto id=task_id(t);
        require(bool(t.run)&&t.items&&bool(t.commit)==(f.split_rd&&t.stage==S::rd_context),"task body/commit");
        bool ordered=false;
        if(phase_==Phase::raster){
            const auto ordinal=next_+i/(inter?2:1);
            const bool num=inter&&i%2==0;
            require(t.ordinal==ordinal&&t.id==(inter?2*ordinal-(num?1:0):ordinal)&&
                t.stage==(inter?(num?S::numeric:S::rd_context):S::intra_rd)&&
                (num?(t.items==7||t.items==35):t.items==1),"raster task");
            if(!num){
                if(inter)deps[i].push_back({id-1,DependencyKind::computed});
                if(i>(inter?1u:0u))deps[i].push_back({id-(inter?2u:1u),f.split_rd?DependencyKind::committed:DependencyKind::computed});
                ordered=true;
            }
        }else if(phase_==Phase::finish){
            require(t.ordinal==sb_+1&&t.id==2*sb_+1+i&&t.stage==S(unsigned(S::entropy)+i)&&
                (i?t.items==1:t.items<=sb_*(inter?6977u:3461u)),"finish task");
            if(i)deps[i].push_back({id-1,DependencyKind::computed});
        }else if(phase_==Phase::publish)ordered=true;
        for(auto role:roles){
            const auto& b=*bindings.at(role);
            // All exact reads/writes in prep, raster and publication.
            // In finish only the reconstruction body writes known bytes;
            // entropy/packet staging is owner-ordered variable-length work.
            if(b.writer==t.id||(b.writer==0&&phase_!=Phase::finish))
                accesses[i].push_back({version(role),0,b.bytes,b.writer!=0});
        }
        auto& cap=caps.at(unsigned(t.stage));
        decls.push_back({{id,cap.operation,ordered?1u:0u,ordered?(frame_-1)*2048+t.ordinal:0,deps[i],accesses[i],t.items},cap.equivalence,{&cap,1}});
    }
    std::vector<DataVersion> exports;
    for(auto role:exports_)exports.push_back(version(role));
    auto g=compiler_.compile(compiler_.generation()+1,{{versions,decls,{}},{},true},exports);
    require(g.status==WindowStatus::ok&&g.window&&g.window->required_predecessor+1==g.window->generation,"neutral sealed compilation");
    pending_bindings_=f.bindings.data();pending_count_=f.bindings.size();pending_tasks_=count;
    active_=true;failed_=false;
    return std::move(*g.window);
}
void VersionedGop::complete(const InterFrontier& f){
    require(!failed_&&active_&&f.bindings.data()==pending_bindings_&&f.bindings.size()==pending_count_&&f.tasks.size()==pending_tasks_,"wrong completion");
    failed_=true;
    std::map<B,CodecBytes> bytes;
    for(auto& b:f.bindings){
        auto x=backing(b);require(x.data()&&x.size()==b.bytes,"actual produced backing absent");
        require(bytes.emplace(b.role,x).second,"duplicate completed backing");
    }
    if(phase_==Phase::prepare){
        for(unsigned k=0;k<(frame_==2?2u:1u);++k){
            auto in=bytes.at(k?B::visible_reference:B::visible_source);
            size_t offset=0;
            for(unsigned i=0;i<3;++i){
                const size_t scale=i?2:1,w=width_/scale,h=height_/scale;
                auto out=bytes.at(plane(k*3+i));const size_t n=w*h;
                require(disjoint(in,out)&&equal_bytes(in.subspan(offset,n),out.first(n)),"actual padded source copy");
                for(size_t row=h;row<out.size()/w;++row)require(equal_bytes(out.subspan((h-1)*w,w),out.subspan(row*w,w)),"actual edge padding");
                offset+=n;
            }
            require(offset==in.size(),"visible input extent");
        }
        if(frame_==2)++reference_imports_;
        phase_=Phase::raster;
    }else if(phase_==Phase::raster){
        next_+=pending_tasks_/(frame_==2?2:1);
        if(next_==sb_+1)phase_=Phase::finish;
    }else if(phase_==Phase::finish)phase_=Phase::publish;
    else{
        for(auto p:{std::pair{B::staged_packet,B::committed_packet},std::pair{B::staged_recon,B::committed_recon}}){
            auto a=bytes.at(p.first),b=bytes.at(p.second);
            require(disjoint(a,b)&&equal_bytes(a,b),"actual immutable publication");
        }
        ++published_;
        // Construct exported identities with the current frame first.
    }
    std::map<DataVersion,CodecBytes> next;
    for(auto role:exports_)next.emplace(version(role),bytes.at(role));
    prior_.swap(next);
    if(phase_==Phase::publish&&f.tasks[0].stage==S::publication){
        if(frame_==1){frame_=2;next_=1;phase_=Phase::prepare;}else phase_=Phase::done;
    }
    active_=false;failed_=false;pending_bindings_=nullptr;pending_count_=pending_tasks_=0;
}
DeclaredGopOutput encode_ip_declared(Id session,uint32_t w,uint32_t h,CodecBytes key_input,CodecBytes p_input,
    const char* algorithm,const WindowConsumer& consume,bool split_rd,const InverseBatchExecutor& inverse_batch,InverseResultMode result_mode,unsigned numeric_window,const NumericBatchExecutor& numeric_batch,const IntraAnalysisExecutor& intra_analysis){
    require(bool(consume)&&(!inverse_batch||split_rd)&&(!numeric_batch||split_rd),"window consumer/numeric batch scope");
    VersionedGop owner(session,w,h,split_rd,numeric_window,bool(intra_analysis));
    auto runner=[&](const InterFrontier& f){
        auto window=owner.begin(f);
        std::vector<Id> ids;ids.reserve(f.tasks.size());
        for(auto& task:f.tasks)ids.push_back(owner.task_id(task));
        consume(window,f,ids);
        owner.complete(f);
    };
    try{
        auto key=encode_key_declared(w,h,key_input,algorithm,runner,true,intra_analysis);
        require(owner.published_frames()==1&&!owner.finished(),"key publication");
        // The owner keeps the actual published backing alive through P
        // preparation; no caller-supplied substitute reference is possible.
        auto inter=encode_global_p_declared(w,h,p_input,key.visible_recon,algorithm,runner,true,split_rd,inverse_batch,result_mode,numeric_window,numeric_batch);
        require(owner.finished()&&owner.published_frames()==2&&owner.reference_imports()==1,"GOP publication");
        return {std::move(key),std::move(inter),owner.generation(),owner.tracked_objects(),owner.published_frames(),owner.reference_imports()};
    }catch(...){owner.abort();throw;}
}
}
