#include "resident_provider.hpp"
#include "hetero/cuda_completion.hpp"
#include <algorithm>
#include <map>
#include <set>
#include <limits>
namespace gav1 {
namespace {
void need(bool b,const char* why){if(!b)throw std::logic_error(why);}
bool valid(hetero::DataVersion v){return v.session&&v.object&&v.version;}
bool same(const hetero::DataAccess& a,const hetero::DataAccess& b){
    return a.data==b.data&&a.offset==b.offset&&a.bytes==b.bytes&&a.write==b.write;
}
}
struct ResidentProvider::State {
    std::unique_ptr<CudaFrontier> frontier;
    Version source,ref,pending{};bool prefetch_enabled{},pending_ready{};
    uint64_t frame{};
    unsigned slots{},groups{};
    std::map<Version,std::shared_ptr<Score>> retained;
    std::set<Version> best_active;
    std::thread::id owner=std::this_thread::get_id();
    bool stopped{};
    void owned()const{need(owner==std::this_thread::get_id(),"resident adapter owner");}
    void usable()const{owned();need(!stopped,"resident adapter terminal");}
    bool abort()noexcept{
        if(owner!=std::this_thread::get_id())return false;
        stopped=true;
        return frontier->abort();
    }
};
std::span<const ResidentSummary> ResidentProvider::Score::summaries()const{
    need(ready_,"score not complete");return summary_;
}
std::span<const gav1_score_result> ResidentProvider::Gather::results()const{
    need(ready_&&results_,"gather not complete");return *results_;
}
ResidentProvider::ResidentProvider(const char* cubin,const hetero::ResourceProfile& p,
    Version source_id,Version ref_id,uint32_t w,uint32_t h,std::span<const uint8_t> source,
    std::span<const uint8_t> ref,unsigned max_slots,unsigned max_groups,bool prefetch){
    using hetero::Resource;
    need(p.snapshot&&p.gpu_admitted&&p.admitted.valid()&&p.admitted[Resource::task_slots]&&
         p.admitted[Resource::event_slots]&&valid(source_id)&&valid(ref_id)&&source_id!=ref_id,
         "missing explicit GPU/credit authority or source identity");
    need(max_slots&&max_slots<=8&&max_groups&&max_groups<=32,"adapter limits");
    // Physical pool authority, not a lease acquisition. Reserve enough
    // task slots for retained + dependent gather; event slot per lane.
    auto slots=std::min<uint64_t>({max_slots,p.admitted[Resource::task_slots]/2,p.admitted[Resource::event_slots]});
    need(slots,"no retained release path slot budget");
    for(auto k:{Resource::device_bytes,Resource::pinned_bytes,Resource::scratch_bytes})
        need(p.admitted[k]<=std::numeric_limits<size_t>::max(),"device budget size");
    CudaFrontierLimits limits{size_t(p.admitted[Resource::device_bytes]),size_t(p.admitted[Resource::pinned_bytes]),
        size_t(p.admitted[Resource::scratch_bytes]),unsigned(slots),max_groups,prefetch};
    auto s=std::make_shared<State>();
    s->source=source_id;s->ref=ref_id;s->prefetch_enabled=prefetch;s->frame=source.size();
    s->frontier=std::make_unique<CudaFrontier>(cubin,w,h,source,ref,limits);
    auto stats=s->frontier->stats();s->slots=stats.admitted_slots;s->groups=stats.admitted_groups;
    state_=std::move(s);
}
ResidentProvider::~ResidentProvider(){
    if(state_&&!state_->stopped)state_->abort();
}
std::shared_ptr<const ResidentProvider::Score> ResidentProvider::stage_score(
    const Op& op,Version output,std::span<const ResidentGroup> groups){
    return stage_score_pair(op,output,state_->source,state_->ref,groups);
}
std::shared_ptr<const ResidentProvider::Score> ResidentProvider::stage_score_pair(
    const Op& op,Version output,Version source,Version ref,std::span<const ResidentGroup> groups){
    auto s=state_;s->usable();
    bool next=source==s->pending&&ref==s->source&&s->pending_ready;
    need(next||(source==s->source&&ref==s->ref),"score pair identity/readiness");
    need(!staged_&&valid(output)&&output!=s->source&&output!=s->ref&&output!=s->pending&&
        !s->retained.contains(output)&&!s->best_active.contains(output)&&s->retained.size()+s->best_active.size()<s->slots&&
        !groups.empty()&&groups.size()<=s->groups,"score staging/capacity");
    auto result=std::shared_ptr<Score>(new Score(output));
    for(auto& g:groups){
        unsigned n=g.coeff[0].tx_size;
        need((n==16||n==32||n==64)&&g.count>=1&&g.count<=2,"score shape");
        result->sizes_.push_back(n*n);result->counts_.push_back(g.count);
        result->bytes_+=uint64_t(g.count)*(12+n*n);
    }
    std::vector<ResidentGroup> copy(groups.begin(),groups.end());
    staged_=std::make_unique<Command>(Command{op,score_id,
        {{source,0,s->frame,false},{ref,0,s->frame,false},{output,0,result->bytes_,true}},
        [s,result,next,copy=std::move(copy)]{
            s->usable();
            need(s->retained.emplace(result->id_,result).second,"duplicate active score");
            result->batch_=s->frontier->reserve_resident(copy,next,result->id_.object);
            need(bool(result->batch_),"admitted physical slot unavailable");
            result->batch_->start();
        },
        [s,result]{
            s->usable();
            if(!result->batch_->ready())return false;
            result->batch_->retire();
            auto v=result->batch_->summaries();result->summary_.assign(v.begin(),v.end());
            result->ready_=true;return true;
        }});
    return result;
}
std::shared_ptr<const ResidentProvider::Gather> ResidentProvider::stage_best_pair(
    const Op& op,Version output,Version source,Version ref,std::span<const ResidentGroup> groups){
    auto s=state_;s->usable();
    bool next=source==s->pending&&ref==s->source&&s->pending_ready;
    need(next||(source==s->source&&ref==s->ref),"best pair identity/readiness");
    need(!staged_&&valid(output)&&output!=s->source&&output!=s->ref&&output!=s->pending&&
        !s->retained.contains(output)&&!s->best_active.contains(output)&&s->retained.size()+s->best_active.size()<s->slots&&
        !groups.empty()&&groups.size()<=s->groups,"best staging/capacity");
    uint64_t bytes=0;for(auto& g:groups){auto n=g.coeff[0].tx_size;need(g.count==2&&(n==16||n==32||n==64),"best shape");bytes+=uint64_t(n)*n;}
    auto result=std::make_shared<Gather>();auto selection=std::make_shared<SelectionBatch>();
    std::vector<ResidentGroup> copy(groups.begin(),groups.end());
    staged_=std::make_unique<Command>(Command{op,best_id,
        {{source,0,s->frame,false},{ref,0,s->frame,false},{output,0,bytes,true}},
        [s,output,next,selection,copy=std::move(copy)]{
            s->usable();need(s->best_active.insert(output).second,"duplicate best output");
            *selection=s->frontier->reserve_resident_best(copy,next);selection->event->start();
        },
        [s,output,result,selection]{
            s->usable();if(!selection->event->ready())return false;
            selection->event->retire();result->results_=selection->results;result->ready_=true;
            selection->event.reset();need(s->best_active.erase(output)==1,"best output identity");return true;
        }});
    return result;
}
std::shared_ptr<const ResidentProvider::Gather> ResidentProvider::stage_gather(
    const Op& op,Version score,Version output,std::span<const uint32_t> choices){
    auto s=state_;s->usable();auto it=s->retained.find(score);
    need(!staged_&&it!=s->retained.end()&&valid(output)&&output!=score&&
         output!=s->source&&output!=s->ref&&output!=s->pending&&!s->retained.contains(output)&&!s->best_active.contains(output),"gather staging");
    auto src=it->second;
    need(src->ready_&&!src->gathered_&&choices.size()==src->sizes_.size(),"score not available");
    uint64_t bytes=0;size_t offset=0;
    for(size_t i=0;i<choices.size();++i){
        auto c=choices[i];
        if(c!=UINT32_MAX){
            need(c<src->counts_[i]&&!src->summary_[offset+c].error,"illegal gather choice");
            bytes+=src->sizes_[i];
        }
        offset+=src->counts_[i];
    }
    need(bytes,"empty gather unsupported");
    auto result=std::make_shared<Gather>();
    auto selection=std::make_shared<SelectionBatch>();
    std::vector<uint32_t> copy(choices.begin(),choices.end());
    staged_=std::make_unique<Command>(Command{op,gather_id,
        {{score,0,src->bytes_,false},{output,0,bytes,true}},
        [s,src,selection,copy=std::move(copy)]{
            s->usable();need(!src->gathered_,"duplicate gather");
            *selection=src->batch_->select(copy);src->gathered_=true;
            selection->event->start();
        },
        [s,src,result,selection]{
            s->usable();
            if(!selection->event->ready())return false;
            selection->event->retire();result->results_=selection->results;result->ready_=true;
            selection->event.reset();src->batch_.reset();
            need(s->retained.erase(src->id_)==1,"retained score identity");return true;
        }});
    return result;
}
std::span<const ResidentProvider::Access> ResidentProvider::staged_accesses()const{
    state_->usable();need(bool(staged_),"no staged request");return staged_->accesses;
}
void ResidentProvider::prefetch_pair(Version source_id,Version expected_ref,std::span<const uint8_t> source){
    auto s=state_;s->usable();
    need(s->prefetch_enabled&&!valid(s->pending)&&expected_ref==s->source&&valid(source_id)&&
         source_id.session==s->source.session&&source_id.version==s->source.version&&
         s->source.object<UINT64_MAX&&source_id.object==s->source.object+1&&source.size()==s->frame,"prefetch identity");
    s->frontier->prefetch_resident(source);s->pending=source_id;s->pending_ready=false;
}
std::unique_ptr<hetero::CompletionEvent> ResidentProvider::submit_prefetch(const Op& op,Version source,Version ref,std::span<const uint8_t> bytes){
    auto s=state_;s->usable();
    need(!staged_&&s->prefetch_enabled&&!valid(s->pending)&&ref==s->source&&valid(source)&&
         source.session==s->source.session&&source.version==s->source.version&&
         s->source.object<UINT64_MAX&&source.object==s->source.object+1&&bytes.size()==s->frame,"graph DMA identity");
    return std::make_unique<hetero::CudaCompletion>(op,[s,source,bytes,op]{
        s->frontier->prefetch_resident(bytes,op.task()/2);s->pending=source;s->pending_ready=false;
    },[s]{
        s->usable();if(!s->frontier->poll_prefetch())return false;s->pending_ready=true;return true;
    },[s]{return s->abort();});
}
void ResidentProvider::enable_completion_signal(std::shared_ptr<hetero::CompletionSignal> signal){state_->usable();need(!staged_&&state_->retained.empty()&&state_->best_active.empty(),"signal lifetime");state_->frontier->enable_completion_signal(std::move(signal));}
void ResidentProvider::finish_prefetch(){
    auto s=state_;s->usable();need(!staged_&&s->retained.empty()&&s->best_active.empty()&&valid(s->pending),"prefetch completion lifetime");
    s->frontier->finish_prefetch();s->pending_ready=true;
}
void ResidentProvider::rotate_after_readers(Version source_id,Version expected_ref,std::span<const uint8_t> source){
    auto s=state_;s->usable();
    need(!staged_&&s->prefetch_enabled&&s->pending_ready&&s->pending==source_id&&
         expected_ref==s->source&&valid(source_id)&&source.size()==s->frame,"last-reader pair identity");
    s->frontier->rotate_after_readers(source);
    s->ref=expected_ref;s->source=source_id;s->pending={};s->pending_ready=false;
}
void ResidentProvider::advance_pair(Version source_id,Version expected_ref,std::span<const uint8_t> source){
    auto s=state_;s->usable();
    need(!staged_&&s->retained.empty()&&s->best_active.empty()&&expected_ref==s->source&&valid(source_id)&&
         source_id.session==s->source.session&&source_id.version==s->source.version&&
         source_id.object>s->source.object&&source.size()==s->frame,"rolling pair identity/lifetime");
    need(!s->prefetch_enabled||s->pending==source_id,"prefetch version mismatch");
    s->frontier->advance_resident(source);
    s->ref=expected_ref;s->source=source_id;s->pending={};s->pending_ready=false;
}
void ResidentProvider::cancel_stage(){state_->usable();staged_.reset();}
std::unique_ptr<hetero::CompletionEvent> ResidentProvider::submit(const hetero::Submission& req){
    auto s=state_;s->usable();
    need(staged_&&req.operation==staged_->op&&req.implementation==staged_->implementation&&
         req.payload.empty()&&req.accesses.size()==staged_->accesses.size()&&
         std::equal(req.accesses.begin(),req.accesses.end(),staged_->accesses.begin(),same),
         "submission does not match staged immutable descriptor");
    auto command=std::move(staged_);
    // CompletionEvent binds the admitted operation before launch. If
    // binding fails, no GPU submission occurs; caller owns ledger action.
    return std::make_unique<hetero::CudaCompletion>(command->op,std::move(command->launch),
        std::move(command->ready),[s]{return s->abort();});
}
void ResidentProvider::enable_timeline(size_t capacity){state_->usable();state_->frontier->enable_timeline(capacity);}
const CudaTimeline& ResidentProvider::timeline()const{state_->owned();return state_->frontier->timeline();}
CudaFrontierStats ResidentProvider::stats()const{state_->owned();return state_->frontier->stats();}
void ResidentProvider::close(){
    auto& s=*state_;s.usable();need(!staged_&&s.retained.empty()&&s.best_active.empty()&&!valid(s.pending),"live retained versions or prefetch");
    s.frontier->close();s.stopped=true;
}
bool ResidentProvider::abort()noexcept{return state_->abort();}
}
