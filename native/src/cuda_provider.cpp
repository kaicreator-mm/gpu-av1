#include "gav1/cuda_provider.hpp"
#include "gav1/residency.hpp"
#include "../modules/contracts/include/hetero/completion_signal.hpp"
#include "../modules/backends/cuda/include/hetero/cuda_budget.hpp"
#include "../modules/backends/cuda/include/hetero/cuda_driver.hpp"
#include <algorithm>
#include <array>
#include <cstring>
#include <dlfcn.h>
#include <fstream>
#include <iterator>
#include <stdexcept>
#include <string>
#include <thread>
#include <ctime>
#include <cmath>
namespace gav1 {
namespace {
using V=void*;using D=uint64_t;using U=unsigned;using Z=size_t;using I=int;
constexpr Z input_cap=16*64+32*(8+128+8192),output_cap=64*(12+4096);

void need(bool v,const char* why){if(!v)throw std::runtime_error(why);}
void check(I rc,const char* why){if(rc)throw std::runtime_error(std::string(why)+"="+std::to_string(rc));}
using Api=hetero::CudaDriver;
void put(std::vector<uint8_t>& b,U v){for(unsigned k=0;k<4;k++)b.push_back((v>>(8*k))&255);}
U get(const uint8_t* b){return U(b[0])|U(b[1])<<8|U(b[2])<<16|U(b[3])<<24;}
struct Ticket{U n,offset;};
struct Packed{std::vector<uint8_t> input;std::vector<Ticket> tickets;Z output{};};
Packed pack(std::span<const gav1_score_group> groups){
    need(!groups.empty()&&groups.size()<=32,"group cap");U count=0;
    for(auto& g:groups){
        auto n=g.coeff[0].tx_size;
        need(g.count>=1&&g.count<=2&&g.qindex==208&&(n==16||n==32||n==64)&&g.pixels==Z(n)*n&&g.source&&g.prediction,"group shape");
        for(U j=0;j<g.count;j++){
            std::array<int32_t,1024> dense{};U t=std::min<U>(n,32);
            need(g.coeff[j].tx_size==n&&g.coeff[j].eob>=2&&gav1_coeff_unpack(&g.coeff[j],dense.data(),t*t)==GAV1_OK,"sparse coefficients");
        }
        count+=g.count;
    }
    need(count<=64,"candidate cap");
    Packed p;std::vector<uint8_t> payload;
    for(auto& g:groups){
        U n=g.coeff[0].tx_size,offset=16*count+payload.size();
        put(payload,n);put(payload,g.qindex);
        for(U j=0;j<g.count;j++)for(auto v:g.coeff[j].scan)put(payload,U(int32_t(v)));
        payload.insert(payload.end(),g.source,g.source+g.pixels);
        payload.insert(payload.end(),g.prediction,g.prediction+g.pixels);
        for(U j=0;j<g.count;j++){
            put(p.input,offset);put(p.input,j);put(p.input,g.count);put(p.input,p.output);
            p.tickets.push_back({n,U(p.output)});p.output+=12+g.pixels;
        }
    }
    p.input.insert(p.input.end(),payload.begin(),payload.end());
    need(p.input.size()<=input_cap&&p.output<=output_cap,"wire cap");return p;
}
}
struct CudaFrontier::State {
    struct Slot {D in{},out{},aux{};V hi{},ho{},stream{},event{},score_begin{},score_end{};bool reserved{};std::array<V,5> trace{};};
    Api a;V ctx{},module{},fn{},resident_fn{},select_fn{},best_fn{};D source{},reference{},spare{};V frame_pin{},frame_stream{},frame_begin{},frame_end{},clock_origin{};U width{},height{};Z frame_bytes{};
    std::unique_ptr<Residency> registry;Replica source_rep{},reference_rep{};uint64_t next_reader{1},next_frame{3};Replica pending_rep{};bool pending{},prefetch_ready{};std::array<std::pair<double,double>,256> score_intervals{};size_t interval_count{};std::vector<Slot> slots;hetero::CudaLayout layout{};
    struct Notice{std::shared_ptr<hetero::CompletionSignal> signal;hetero::CompletionKind kind;};
    std::array<std::unique_ptr<Notice>,3> notices;
    I(*host_func)(V,void(*)(void*),void*){};
    static void wake(void* opaque) noexcept {
        auto* n=static_cast<Notice*>(opaque);n->signal->notify(n->kind);
    }
    void notify_on(V stream,size_t k){
        if(host_func)check(host_func(stream,&wake,notices.at(k).get()),"CUDA completion notification");
    }
    void quarantine_notices()noexcept{
        // Context quiescence uncertain: keep the bounded callback backing
        // alive rather than permit a late callback to touch freed storage.
        for(auto& n:notices)(void)n.release();
    }
    CudaTimeline timeline;size_t trace_limit{};uint64_t frame_trace_task{};
    static uint64_t monotonic_ns(){
        timespec t{};need(clock_gettime(CLOCK_MONOTONIC,&t)==0,"trace clock");
        return uint64_t(t.tv_sec)*1000000000ULL+t.tv_nsec;
    }
    void mark(Slot& x,size_t i){if(trace_limit)check(a.record(x.trace.at(i),x.stream),"trace record");}
    void interval(uint64_t task,unsigned stream,CudaTraceKind kind,V begin,V end,uint64_t bytes){
        if(!trace_limit)return;
        if(timeline.intervals.size()==trace_limit){++timeline.dropped;return;}
        auto b=time_ms(begin),e=time_ms(end);
        need(task&&std::isfinite(b)&&std::isfinite(e)&&b>=0&&e>=b,"trace interval");
        timeline.intervals.push_back({task,uint64_t(b*1000000+0.5),uint64_t(e*1000000+0.5),bytes,stream,kind});
    }
    void slot_interval(size_t slot,uint64_t task,CudaTraceKind kind,size_t b,size_t e,uint64_t bytes){
        if(trace_limit)interval(task,unsigned(slot),kind,slots[slot].trace[b],slots[slot].trace[e],bytes);
    }
    CudaFrontierStats s{};size_t reserved{};std::thread::id owner=std::this_thread::get_id();
    void owned()const{need(owner==std::this_thread::get_id(),"CUDA owner thread");}
    State(const char* path,U w=0,U h=0,std::span<const uint8_t> src={},std::span<const uint8_t> ref={},CudaFrontierLimits limits={}):width(w),height(h){
        try{
            need(limits.max_slots&&limits.max_slots<=8&&limits.max_groups&&limits.max_groups<=32&&
                 limits.device_bytes&&limits.pinned_bytes&&limits.scratch_bytes&&
                 limits.scratch_bytes<=limits.device_bytes,"CUDA budget shape");
            need(path&&*path,"cubin path");std::ifstream f(path,std::ios::binary|std::ios::ate);
            need(bool(f),"cubin open");auto len=f.tellg();need(len>0&&len<=32*1024*1024,"cubin bound");
            std::vector<char> cubin(size_t(len),0);f.seekg(0);f.read(cubin.data(),len);need(bool(f),"cubin read");
            check(a.init(0),"cuInit");I dev=0,major=0,minor=0,threads=0,warp=0;
            check(a.dev(&dev,0),"cuDeviceGet");check(a.attr(&major,75,dev),"SM major");check(a.attr(&minor,76,dev),"SM minor");
            check(a.attr(&threads,1,dev),"block limit");check(a.attr(&warp,10,dev),"warp");
            need(major==7&&minor==0&&threads>=64&&warp==32,"SM70 required");
            check(a.ctx_create(&ctx,0,dev),"cuCtxCreate");check(a.load(&module,cubin.data()),"cuModuleLoadData");
            check(a.function(&fn,module,"adaptive_frontier"),"cuModuleGetFunction");
            I local=0,shared=0;check(a.fn_attr(&local,3,fn),"local bytes");check(a.fn_attr(&shared,1,fn),"shared bytes");
            need(local>=0&&shared>=0,"scratch attributes");
            uint64_t normal_cost=64ULL*U(local)+U(shared),resident_cost=0,select_cost=0;
            if(w||h){
                // Native portrait media diagnostic; codec session geometry is unchanged.
                need((w==640&&h==384)||(w==1920&&h==1080)||(w==608&&h==1080),"resident geometry");
                frame_bytes=Z(w)*h*3/2;need(src.size()==frame_bytes&&ref.size()==frame_bytes,"resident frame shape");
                check(a.function(&resident_fn,module,"adaptive_resident_pair"),"resident function");
                check(a.function(&select_fn,module,"adaptive_select_recon"),"selection function");
                check(a.fn_attr(&local,3,resident_fn),"resident local");check(a.fn_attr(&shared,1,resident_fn),"resident shared");
                need(local>=0&&shared>=0,"resident scratch");resident_cost=64ULL*U(local)+U(shared);
                check(a.fn_attr(&local,3,select_fn),"select local");check(a.fn_attr(&shared,1,select_fn),"select shared");
                need(local>=0&&shared>=0,"select scratch");select_cost=128ULL*U(local)+U(shared);
                // Optional new cubin symbol; old cubins retain the split path.
                I rc=a.function(&best_fn,module,"adaptive_select_best_pair");
                if(rc==500)best_fn=nullptr;
                else{check(rc,"best function");check(a.fn_attr(&local,3,best_fn),"best local");check(a.fn_attr(&shared,1,best_fn),"best shared");
                    need(local>=0&&shared>=0,"best scratch");select_cost=std::max<uint64_t>(select_cost,128ULL*U(local)+U(shared));}
            }
            need(!limits.prefetch||(resident_fn&&limits.pinned_bytes>frame_bytes),"prefetch admission");
            s.frame_storage_bytes=(limits.prefetch?3:2)*frame_bytes;s.frame_pinned_bytes=limits.prefetch?frame_bytes:0;
            auto chosen=hetero::choose_cuda_layout(
                hetero::CudaBudget{limits.device_bytes,limits.pinned_bytes-s.frame_pinned_bytes,limits.scratch_bytes,limits.max_slots,limits.max_groups},
                s.frame_storage_bytes,[&](unsigned g){
                    return hetero::CudaBatchCost{uint64_t(g)*(32+8+128+8192),
                        uint64_t(g)*2*(12+4096),resident_fn?uint64_t(g)*4096:0,
                        uint64_t(g)*std::max({2*normal_cost,2*resident_cost,select_cost})};
                });
            need(chosen.has_value(),"CUDA admitted budget cannot fit one slot");
            layout=*chosen;slots.resize(layout.slots);
            s.admitted_slots=layout.slots;s.admitted_groups=layout.groups;
            if(resident_fn){
                registry=std::make_unique<Residency>(limits.prefetch?3:2,std::array<Z,3>{0,0,s.frame_storage_bytes});
                check(a.alloc(&source,frame_bytes),"source allocation");check(a.alloc(&reference,frame_bytes),"reference allocation");
                source_rep=registry->reserve({1,1,1,1},Location::device,frame_bytes,source);
                reference_rep=registry->reserve({1,0,2,1},Location::device,frame_bytes,reference);
                check(a.upload(source,src.data(),frame_bytes),"source upload");s.frame_h2d+=frame_bytes;
                check(a.upload(reference,ref.data(),frame_bytes),"reference upload");s.frame_h2d+=frame_bytes;
                // Synchronous driver upload is an explicit epoch boundary.
                check(a.ctx_sync(),"frame upload completion");
                registry->publish(source_rep,1);registry->publish(reference_rep,2);s.h2d+=s.frame_h2d;
                if(limits.prefetch){
                    check(a.alloc(&spare,frame_bytes),"prefetch allocation");
                    check(a.pin(&frame_pin,frame_bytes,0),"prefetch pinned input");
                    check(a.stream_create(&frame_stream,1),"prefetch stream");
                    check(a.event_create(&frame_begin,0),"prefetch begin event");
                    check(a.event_create(&frame_end,0),"prefetch end event");
                    check(a.event_create(&clock_origin,0),"prefetch clock");
                    check(a.record(clock_origin,frame_stream),"prefetch clock record");
                    check(a.ctx_sync(),"prefetch clock proof");
                }
            }
            s.scratch_bound=layout.scratch;
            for(auto& x:slots){
                check(a.alloc(&x.in,layout.per_slot.input),"cuMemAlloc input");check(a.alloc(&x.out,layout.per_slot.output),"cuMemAlloc output");
                if(resident_fn)check(a.alloc(&x.aux,layout.per_slot.aux),"resident aux");
                check(a.pin(&x.hi,layout.per_slot.input,0),"cuMemHostAlloc input");check(a.pin(&x.ho,layout.per_slot.output,0),"cuMemHostAlloc output");
                check(a.stream_create(&x.stream,1),"cuStreamCreate");check(a.event_create(&x.event,2),"cuEventCreate");
                if(spare){check(a.event_create(&x.score_begin,0),"score begin");check(a.event_create(&x.score_end,0),"score end");}
            }
            s.device_bytes=layout.device;s.pinned_bytes=layout.pinned+s.frame_pinned_bytes;
        }catch(...){s.poisoned=true;cleanup();throw;}
    }
    ~State(){cleanup();}
    double time_ms(V e){float ms=0;check(a.elapsed(&ms,clock_origin,e),"event elapsed");return ms;}
    void poison() noexcept{s.poisoned=true;if(registry)registry->poison();}

    void cleanup() noexcept{
        if(s.closed)return;
        s.closed=true;
        if(!ctx)return;
        auto attempt=[&](I rc){if(rc){++s.cleanup_errors;return false;}return true;};
        if(owner!=std::this_thread::get_id()){s.quarantined=true;++s.cleanup_errors;quarantine_notices();return;}
        bool safe=attempt(a.ctx_sync());
        if(safe){
            for(auto& x:slots){
                for(auto ev:x.trace)if(ev)attempt(a.event_destroy(ev));
                if(x.event)attempt(a.event_destroy(x.event));
                if(x.score_begin)attempt(a.event_destroy(x.score_begin));
                if(x.score_end)attempt(a.event_destroy(x.score_end));
                if(x.stream)attempt(a.stream_destroy(x.stream));
                if(x.in)attempt(a.free(x.in));
                if(x.out)attempt(a.free(x.out));
                if(x.aux)attempt(a.free(x.aux));
                if(x.hi)attempt(a.unpin(x.hi));
                if(x.ho)attempt(a.unpin(x.ho));
            }
            if(clock_origin)attempt(a.event_destroy(clock_origin));
            if(frame_begin)attempt(a.event_destroy(frame_begin));
            if(frame_end)attempt(a.event_destroy(frame_end));
            if(frame_stream)attempt(a.stream_destroy(frame_stream));
            if(frame_pin)attempt(a.unpin(frame_pin));
            if(spare)attempt(a.free(spare));
            if(source)attempt(a.free(source));
            if(reference)attempt(a.free(reference));
            if(module)attempt(a.unload(module));
        }else{s.quarantined=true;quarantine_notices();} // do not individually free uncertain DMA targets
        s.context_destroyed=attempt(a.ctx_destroy(ctx));ctx=nullptr;
        if(!s.context_destroyed)s.quarantined=true;
    }
    struct ResidentOp final:ResidentBatch,std::enable_shared_from_this<ResidentOp> {
        struct Record {U n,offset,group;};
        std::shared_ptr<State> p;size_t slot;uint64_t reader{},trace_task{};D src{},ref{};Replica src_rep{},ref_rep{};
        std::vector<uint8_t> wire;std::vector<Record> records;std::vector<ResidentSummary> values;
        std::vector<std::pair<U,U>> ranges;
        bool started{},done{},retired{},released{},selected{},leased{},auto_best{};
        std::shared_ptr<std::vector<gav1_score_result>> best_results;
        Z best_bytes{};
        ResidentOp(std::shared_ptr<State> v,size_t i,bool next):p(std::move(v)),slot(i),
            src(next?p->spare:p->source),ref(next?p->source:p->reference),
            src_rep(next?p->pending_rep:p->source_rep),ref_rep(next?p->source_rep:p->reference_rep){}
        ~ResidentOp(){release();}
        void release()noexcept{
            if(released)return;
            released=true;
            if(started&&!done)p->s.poisoned=true;
            if(leased){
                if(!done)p->s.poisoned=true;
                else try{p->registry->end_read(src_rep,reader);p->registry->end_read(ref_rep,reader);}catch(...){p->s.poisoned=true;}
                leased=false;
            }
            if(p->slots[slot].reserved){p->slots[slot].reserved=false;--p->reserved;}
        }
        void build(std::span<const ResidentGroup> g){
            need(!g.empty()&&g.size()<=p->layout.groups,"resident groups");
            U count=0;for(auto& x:g){need(x.count>=1&&x.count<=2,"resident count");count+=x.count;}
            std::vector<uint8_t> payload;U recon_offset=0;
            for(U i=0;i<g.size();i++){
                auto& x=g[i];U n=x.coeff[0].tx_size;
                need(x.plane<3&&x.qindex==208&&(n==16||n==32||n==64),"resident group shape");
                U pw=p->width/(x.plane?2:1),ph=p->height/(x.plane?2:1);
                need(n<=pw&&n<=ph&&x.src_x<=pw-n&&x.ref_x<=pw-n&&x.src_y<=ph-n&&x.ref_y<=ph-n,"resident crop");
                U base=x.plane==0?0:x.plane==1?p->width*p->height:p->width*p->height*5/4;
                U off=32*count+payload.size(),first=records.size();
                put(payload,n);put(payload,x.qindex);
                for(U j=0;j<x.count;j++){
                    auto& c=x.coeff[j];std::array<int32_t,1024> dense{};U t=std::min(n,32u);
                    need(c.tx_size==n&&c.eob>=2&&gav1_coeff_unpack(&c,dense.data(),t*t)==GAV1_OK,"resident coeff");
                    for(auto v:c.scan)put(payload,U(int32_t(v)));
                    for(U v:{off,j,x.count,recon_offset,base+x.src_y*pw+x.src_x,pw,base+x.ref_y*pw+x.ref_x,pw})put(wire,v);
                    records.push_back({n,recon_offset,i});recon_offset+=n*n;
                }
                ranges.emplace_back(first,x.count);
            }
            wire.insert(wire.end(),payload.begin(),payload.end());need(wire.size()<=p->layout.per_slot.input&&recon_offset<=p->layout.per_slot.output,"resident wire cap");
        }
        void start()override{
            p->owned();need(!started&&!released&&!p->s.poisoned&&!p->s.closed,"resident start");started=true;
            auto& x=p->slots[slot];auto& a=p->a;
            try{
                reader=p->next_reader++;p->registry->begin_read(src_rep,reader);
                p->registry->begin_read(ref_rep,reader);leased=true;
                std::memcpy(x.hi,wire.data(),wire.size());
                p->mark(x,0);check(a.h2d(x.in,x.hi,wire.size(),x.stream),"resident H2D");p->s.h2d+=wire.size();p->mark(x,1);
                U count=records.size();Z bytes=12*count;
                // Summary tail of existing recon allocation is disjoint
                // from all candidate pixel spans. No additional pool.
                D summary=auto_best?x.out+p->layout.per_slot.output-bytes:x.aux;
                if(auto_best){need(p->best_fn&&!p->trace_limit&&count==2*ranges.size()&&best_bytes<=p->layout.per_slot.aux&&2*best_bytes+bytes<=p->layout.per_slot.output,"best layout");}
                check(a.memset(summary,255,bytes,x.stream),"resident sentinel");p->s.sentinel_bytes+=bytes;p->mark(x,2);
                V args[]={&x.in,&summary,&count,&src,&ref,&x.out};
                if(x.score_begin)check(a.record(x.score_begin,x.stream),"score clock begin");
                check(a.launch(p->resident_fn,count,1,1,64,1,1,0,x.stream,args,nullptr),"resident kernel");
                if(x.score_end)check(a.record(x.score_end,x.stream),"score clock end");
                p->mark(x,3);++p->s.batches;p->s.candidates+=count;
                if(auto_best){
                    U groups=ranges.size();V choose[]={&x.in,&summary,&x.out,&x.aux,&groups};
                    check(a.launch(p->best_fn,groups,1,1,128,1,1,0,x.stream,choose,nullptr),"device best selection");
                    check(a.d2h(static_cast<uint8_t*>(x.ho)+bytes,x.aux,best_bytes,x.stream),"best pixels D2H");
                    p->s.d2h+=best_bytes;p->s.selected_d2h+=best_bytes;p->s.selected_candidates+=groups;++p->s.device_chains;
                }
                check(a.d2h(x.ho,summary,bytes,x.stream),"summary D2H");p->s.d2h+=bytes;p->s.summary_d2h+=bytes;p->mark(x,4);
                check(a.record(x.event,x.stream),"resident record");p->notify_on(x.stream,0);
            }catch(...){p->s.poisoned=true;throw;}
        }
        bool ready()override{
            p->owned();need(started&&!released&&!p->s.poisoned,"resident query");if(done)return true;
            auto& x=p->slots[slot];
            try{
                I rc=p->a.query(x.event);if(rc==600)return false;check(rc,"resident query");
                p->slot_interval(slot,trace_task,CudaTraceKind::score_h2d,0,1,wire.size());
                p->slot_interval(slot,trace_task,CudaTraceKind::score_clear,1,2,12*records.size());
                if(p->trace_limit)p->interval(trace_task,unsigned(slot),CudaTraceKind::score_kernel,x.score_begin,x.score_end,0);
                p->slot_interval(slot,trace_task,CudaTraceKind::score_d2h,3,4,12*records.size());
                auto* b=static_cast<const uint8_t*>(x.ho);
                std::vector<ResidentSummary> tmp(records.size());
                for(U i=0;i<records.size();i++){
                    U e=get(b+12*i+4),sse=get(b+12*i+8),n=records[i].n;
                    need(get(b+12*i)==i&&e<=INT32_MAX,"resident identity");
                    tmp[i].error=I(e);
                    if(e){U v=e-1,axis=v/(64*4096),vec=(v%(64*4096))/4096,rem=v%4096;
                        need(axis<=1&&vec<n&&rem>=1&&(rem-1)/128>=2&&(rem-1)/128<=31&&sse==UINT32_MAX,"resident error");}
                    else{need(sse<=n*n*65025,"resident SSE");tmp[i].pixels=n*n;tmp[i].sse=sse;}
                }
                if(p->pending&&!p->prefetch_ready&&x.score_begin){
                    need(p->interval_count<p->score_intervals.size(),"bounded score interval trace");
                    p->score_intervals[p->interval_count++]={p->time_ms(x.score_begin),p->time_ms(x.score_end)};
                }
                if(auto_best){
                    std::vector<gav1_score_result> out(ranges.size());Z off=0;
                    for(U i=0;i<ranges.size();++i){
                        auto [first,count]=ranges[i];need(count==2&&!tmp[first].error&&!tmp[first+1].error,"best candidate error");
                        auto v=tmp[first+(tmp[first+1].sse<tmp[first].sse?1:0)];
                        auto& z=out[i];z.pixels=v.pixels;z.sse=v.sse;
                        std::copy_n(b+12*records.size()+off,z.pixels,z.recon);off+=z.pixels;
                    }
                    need(off==best_bytes,"best result extent");*best_results=std::move(out);
                }
                values=std::move(tmp);done=true;++p->s.completed;return true;
            }catch(...){p->s.poisoned=true;throw;}
        }
        void retire()noexcept override{
            if(retired)return;
            retired=true;
            if(!done){release();return;}
            if(leased){try{p->registry->end_read(src_rep,reader);p->registry->end_read(ref_rep,reader);}catch(...){p->s.poisoned=true;}leased=false;}
            if(auto_best)release();
            // Split path retains device reconstruction slot beyond summary event.
        }
        std::span<const ResidentSummary> summaries()const override{p->owned();need(done&&retired&&!released,"summary availability");return values;}
        struct Select final:ExternalEvent{
            std::shared_ptr<ResidentOp> op;std::vector<U> ids,desc;
            std::shared_ptr<std::vector<gav1_score_result>> results;
            Z bytes{};bool started{},done{},retired{};
            Select(std::shared_ptr<ResidentOp> o,std::vector<U> i):op(std::move(o)),ids(std::move(i)),results(std::make_shared<std::vector<gav1_score_result>>()){
                for(U k:ids){U n=op->records[k].n;desc.insert(desc.end(),{op->records[k].offset,U(bytes),n*n});bytes+=n*n;}
            }
            ~Select(){retire();}
            void start()override{
                auto& p=*op->p;p.owned();need(!p.s.poisoned&&!started&&!retired&&!op->released,"selection start");started=true;
                auto& x=p.slots[op->slot];auto& a=p.a;
                try{
                    Z len=desc.size()*sizeof(U);std::memcpy(x.hi,desc.data(),len);
                    p.mark(x,0);check(a.h2d(x.in,x.hi,len,x.stream),"selection H2D");p.s.h2d+=len;p.mark(x,1);
                    U count=ids.size();V args[]={&x.in,&x.out,&x.aux,&count};
                    check(a.launch(p.select_fn,count,1,1,128,1,1,0,x.stream,args,nullptr),"selection kernel");p.mark(x,2);
                    check(a.d2h(x.ho,x.aux,bytes,x.stream),"selected D2H");p.s.d2h+=bytes;p.s.selected_d2h+=bytes;p.s.selected_candidates+=count;p.mark(x,3);
                    check(a.record(x.event,x.stream),"selection record");p.notify_on(x.stream,1);
                }catch(...){p.s.poisoned=true;throw;}
            }
            bool ready()override{
                auto& p=*op->p;p.owned();need(started&&!retired&&!p.s.poisoned,"selection query");if(done)return true;
                auto& x=p.slots[op->slot];
                try{
                    I rc=p.a.query(x.event);if(rc==600)return false;check(rc,"selection query");
                    p.slot_interval(op->slot,op->trace_task,CudaTraceKind::gather_h2d,0,1,desc.size()*sizeof(U));
                    p.slot_interval(op->slot,op->trace_task,CudaTraceKind::gather_kernel,1,2,0);
                    p.slot_interval(op->slot,op->trace_task,CudaTraceKind::gather_d2h,2,3,bytes);
                    std::vector<gav1_score_result> tmp(ids.size());auto* b=static_cast<const uint8_t*>(x.ho);
                    for(U i=0;i<ids.size();i++){auto v=op->values[ids[i]];auto& z=tmp[i];z.pixels=v.pixels;z.sse=v.sse;std::copy_n(b+desc[3*i+1],z.pixels,z.recon);}
                    *results=std::move(tmp);done=true;return true;
                }catch(...){p.s.poisoned=true;throw;}
            }
            void retire()noexcept override{if(retired)return;
            retired=true;if(started&&!done)op->p->s.poisoned=true;op->release();}
        };
        SelectionBatch select(std::span<const uint32_t> choices)override{
            p->owned();need(done&&retired&&!released&&!selected&&!p->s.poisoned&&choices.size()==ranges.size(),"selection state");
            std::vector<U> ids;
            for(U i=0;i<choices.size();i++){if(choices[i]==UINT32_MAX)continue;auto [first,count]=ranges[i];
                need(choices[i]<count&&!values[first+choices[i]].error,"invalid selection");ids.push_back(first+choices[i]);}
            need(!ids.empty(),"empty selection; discard batch instead");
            auto ev=std::make_shared<Select>(shared_from_this(),std::move(ids));selected=true;return {ev,ev->results};
        }
    };
    struct Operation final:ExternalEvent {
        std::shared_ptr<State> p;size_t slot;Packed wire;
        std::shared_ptr<std::vector<gav1_score_result>> results;
        bool started{},done{},retired{};
        Operation(std::shared_ptr<State> v,size_t i,Packed w,std::shared_ptr<std::vector<gav1_score_result>> r):
            p(std::move(v)),slot(i),wire(std::move(w)),results(std::move(r)){}
        ~Operation(){retire();}
        void start()override{
            p->owned();need(!p->s.poisoned&&!p->s.closed&&!started&&!retired,"CUDA event state");
            started=true;auto& x=p->slots[slot];auto& a=p->a;
            try{
                std::memcpy(x.hi,wire.input.data(),wire.input.size());
                check(a.h2d(x.in,x.hi,wire.input.size(),x.stream),"H2D");p->s.h2d+=wire.input.size();
                check(a.memset(x.out,255,wire.output,x.stream),"sentinel");p->s.sentinel_bytes+=wire.output;
                U count=wire.tickets.size();V args[]={&x.in,&x.out,&count};
                check(a.launch(p->fn,count,1,1,64,1,1,0,x.stream,args,nullptr),"kernel");++p->s.batches;p->s.candidates+=count;
                check(a.d2h(x.ho,x.out,wire.output,x.stream),"D2H");p->s.d2h+=wire.output;
                check(a.record(x.event,x.stream),"record");
            }catch(...){p->s.poisoned=true;throw;}
        }
        bool ready()override{
            p->owned();need(started&&!retired&&!p->s.poisoned,"CUDA query state");if(done)return true;
            auto& x=p->slots[slot];
            try{
                I rc=p->a.query(x.event);if(rc==600)return false;check(rc,"query");
                auto* b=static_cast<const uint8_t*>(x.ho);
                std::vector<gav1_score_result> tmp(wire.tickets.size());
                for(size_t i=0;i<wire.tickets.size();i++){
                    auto t=wire.tickets[i];const auto* q=b+t.offset;auto& z=tmp[i];
                    U e=get(q+4),sse=get(q+8);need(get(q)==i&&e<=INT32_MAX,"result identity/status");
                    z.error=I(e);
                    if(e){
                        U v=e-1,axis=v/(64*4096),vec=(v%(64*4096))/4096,rem=v%4096;
                        need(axis<=1&&vec<t.n&&rem>=1&&(rem-1)/128>=2&&(rem-1)/128<=31&&sse==UINT32_MAX,"arithmetic failure");
                    }else{
                        z.pixels=t.n*t.n;need(sse<=z.pixels*65025,"SSE range");z.sse=sse;
                        std::copy_n(q+12,z.pixels,z.recon);
                    }
                }
                *results=std::move(tmp);done=true;++p->s.completed;return true;
            }catch(...){p->s.poisoned=true;throw;}
        }
        void retire() noexcept override{
            if(retired)return;
            retired=true;
            if(started&&!done){p->s.poisoned=true;
                // Keep all allocations in the context until explicit
                // teardown proves DMA quiescence. No slot can be reused.
            }
            if(p->slots[slot].reserved){p->slots[slot].reserved=false;--p->reserved;}
        }
    };
};
CudaFrontier::CudaFrontier(const char* path):state_(std::make_shared<State>(path)){}
CudaFrontier::CudaFrontier(const char* path,U w,U h,std::span<const uint8_t> src,std::span<const uint8_t> ref):
    state_(std::make_shared<State>(path,w,h,src,ref)){}
CudaFrontier::CudaFrontier(const char* path,CudaFrontierLimits l):state_(std::make_shared<State>(path,0,0,std::span<const uint8_t>{},std::span<const uint8_t>{},l)){}
CudaFrontier::CudaFrontier(const char* path,U w,U h,std::span<const uint8_t> src,std::span<const uint8_t> ref,CudaFrontierLimits l):
    state_(std::make_shared<State>(path,w,h,src,ref,l)){}
CudaFrontier::~CudaFrontier()=default;
void CudaFrontier::enable_timeline(size_t capacity){
    auto& p=*state_;p.owned();
    need(p.clock_origin&&!p.s.closed&&!p.s.poisoned&&!p.reserved&&!p.pending&&!p.s.batches&&!p.s.prefetches&&!p.trace_limit&&capacity&&capacity<=262144,"timeline admission");
    try{
        p.timeline.intervals.reserve(capacity);
        for(auto& x:p.slots)for(auto& ev:x.trace)check(p.a.event_create(&ev,0),"timeline event");
        p.timeline.origin_lower_ns=State::monotonic_ns();
        check(p.a.record(p.clock_origin,p.frame_stream),"timeline origin");
        check(p.a.ctx_sync(),"timeline origin proof");
        p.timeline.origin_upper_ns=State::monotonic_ns();p.trace_limit=capacity;
    }catch(...){p.poison();throw;}
}
const CudaTimeline& CudaFrontier::timeline()const{state_->owned();return state_->timeline;}

std::shared_ptr<ResidentBatch> CudaFrontier::reserve_resident(std::span<const ResidentGroup> g,bool next_pair,uint64_t trace_task){
    auto& p=*state_;p.owned();need(!p.s.poisoned&&!p.s.closed&&p.resident_fn,"resident provider state");
    need(!next_pair||(p.pending&&p.prefetch_ready),"next pair requires completed upload");
    if(p.reserved==p.slots.size())return {};
    auto i=size_t(std::find_if(p.slots.begin(),p.slots.end(),[](auto& x){return !x.reserved;})-p.slots.begin());
    auto op=std::make_shared<State::ResidentOp>(state_,i,next_pair);op->trace_task=trace_task;op->build(g);
    p.slots[i].reserved=true;++p.reserved;p.s.peak_reserved=std::max(p.s.peak_reserved,p.reserved);return op;
}
SelectionBatch CudaFrontier::reserve_resident_best(std::span<const ResidentGroup> g,bool next_pair){
    auto& p=*state_;p.owned();need(p.best_fn&&!p.trace_limit,"device best capability unavailable");
    for(auto& x:g)need(x.count==2,"device best requires two candidates");
    auto base=reserve_resident(g,next_pair);
    need(bool(base),"best slot unavailable");
    auto op=std::static_pointer_cast<State::ResidentOp>(base);
    op->auto_best=true;
    for(auto& x:g)op->best_bytes+=Z(x.coeff[0].tx_size)*x.coeff[0].tx_size;
    op->best_results=std::make_shared<std::vector<gav1_score_result>>();
    return {op,op->best_results};
}
FrontierBatch CudaFrontier::reserve(std::span<const gav1_score_group> g){
    auto& p=*state_;p.owned();need(!p.s.poisoned&&!p.s.closed,"provider state");
    if(p.reserved==p.slots.size())return {};
    need(g.size()<=p.layout.groups,"admitted batch groups");
    auto wire=pack(g);
    need(wire.input.size()<=p.layout.per_slot.input&&wire.output<=p.layout.per_slot.output,"admitted wire capacity");
    auto i=size_t(std::find_if(p.slots.begin(),p.slots.end(),[](auto& x){return !x.reserved;})-p.slots.begin());
    auto r=std::make_shared<std::vector<gav1_score_result>>();
    FrontierBatch b{{},r,wire.input.size(),wire.output};
    b.event=std::make_shared<State::Operation>(state_,i,std::move(wire),r);
    p.slots[i].reserved=true;++p.reserved;p.s.peak_reserved=std::max(p.s.peak_reserved,p.reserved);return b;
}
void CudaFrontier::prefetch_resident(std::span<const uint8_t> src,uint64_t trace_task){
    auto& p=*state_;p.owned();
    need(!p.s.poisoned&&!p.s.closed&&p.spare&&!p.pending&&src.size()==p.frame_bytes&&p.next_frame<UINT64_MAX,"prefetch admission");
    try{
        p.pending_rep=p.registry->reserve({1,p.next_frame,p.next_frame,1},Location::device,p.frame_bytes,p.spare);
        p.pending=true;p.prefetch_ready=false;p.interval_count=0;p.frame_trace_task=trace_task;
        std::memcpy(p.frame_pin,src.data(),src.size());
        check(p.a.record(p.frame_begin,p.frame_stream),"prefetch begin");
        check(p.a.h2d(p.spare,p.frame_pin,p.frame_bytes,p.frame_stream),"prefetch H2D");
        check(p.a.record(p.frame_end,p.frame_stream),"prefetch end");p.notify_on(p.frame_stream,2);
        ++p.s.prefetches;p.s.frame_h2d+=p.frame_bytes;p.s.h2d+=p.frame_bytes;
    }catch(...){p.poison();throw;}
}
void CudaFrontier::enable_completion_signal(std::shared_ptr<hetero::CompletionSignal> signal){
    auto& p=*state_;p.owned();
    need(signal&&!p.s.closed&&!p.s.poisoned&&!p.host_func&&!p.reserved&&!p.pending&&!p.s.batches&&!p.s.prefetches,"completion signal admission");
    p.a.bind(p.host_func,"cuLaunchHostFunc");
    for(size_t i=0;i<p.notices.size();++i)p.notices[i]=std::make_unique<State::Notice>(State::Notice{signal,static_cast<hetero::CompletionKind>(i+1)});
}
void CudaFrontier::finish_prefetch(){
    auto& p=*state_;p.owned();
    need(!p.s.poisoned&&!p.s.closed&&p.pending&&!p.reserved,"prefetch proof admission");
    if(p.prefetch_ready)return;
    try{
        int(*sync)(V){};p.a.bind(sync,"cuEventSynchronize");check(sync(p.frame_end),"prefetch event proof");
        need(poll_prefetch(),"synchronized prefetch must complete");
    }catch(...){p.poison();throw;}
}
bool CudaFrontier::poll_prefetch(){
    auto& p=*state_;p.owned();
    need(!p.s.poisoned&&!p.s.closed&&p.pending,"prefetch poll admission");
    if(p.prefetch_ready)return true;
    try{
        auto rc=p.a.query(p.frame_end);if(rc==600)return false;check(rc,"prefetch query");
        double a=p.time_ms(p.frame_begin),b=p.time_ms(p.frame_end);
        need(b>=a,"prefetch time");
        auto first=p.score_intervals.begin(),last=first+p.interval_count;
        std::sort(first,last);double union_ms=0,edge=a;
        for(auto [x,y]:std::span(first,last)){
            x=std::max(x,a);y=std::min(y,b);
            if(y>x&&y>edge){union_ms+=y-std::max(x,edge);edge=y;}
        }
        p.interval(p.frame_trace_task,unsigned(p.slots.size()),CudaTraceKind::frame_h2d,p.frame_begin,p.frame_end,p.frame_bytes);
        p.s.prefetch_ns+=uint64_t((b-a)*1000000+0.5);
        p.s.prefetch_score_overlap_ns+=uint64_t(union_ms*1000000+0.5);
        p.registry->publish(p.pending_rep,p.next_frame);++p.next_frame;p.prefetch_ready=true;return true;
    }catch(...){p.poison();throw;}
}
void CudaFrontier::rotate_after_readers(std::span<const uint8_t> src){
    auto& p=*state_;p.owned();
    need(!p.s.poisoned&&!p.s.closed&&p.spare&&p.pending&&p.prefetch_ready&&src.size()==p.frame_bytes,"last-reader rotate admission");
    need(std::memcmp(p.frame_pin,src.data(),src.size())==0,"prefetch content mismatch");
    // Registry denial is nonmutating. Outstanding gather reads its own slot.
    p.registry->retire(p.reference_rep);
    auto old=p.reference;p.reference=p.source;p.source=p.spare;p.spare=old;
    p.reference_rep=p.source_rep;p.source_rep=p.pending_rep;
    p.pending=false;p.prefetch_ready=false;
}
void CudaFrontier::advance_resident(std::span<const uint8_t> src){
    auto& p=*state_;p.owned();
    need(!p.s.poisoned&&!p.s.closed&&p.resident_fn&&p.registry&&!p.reserved&&
         src.size()==p.frame_bytes&&p.next_frame<UINT64_MAX,"resident epoch admission");
    if(p.spare){
        need(p.pending,"prefetch required");
        finish_prefetch();
        need(std::memcmp(p.frame_pin,src.data(),src.size())==0,"prefetch content mismatch");
        try{
            p.registry->retire(p.reference_rep);
            auto old=p.reference;p.reference=p.source;p.source=p.spare;p.spare=old;
            p.reference_rep=p.source_rep;p.source_rep=p.pending_rep;
            p.pending=false;p.prefetch_ready=false;
        }catch(...){p.poison();throw;}
        return;
    }
    try {
        p.registry->retire(p.reference_rep);
        std::swap(p.source,p.reference);p.reference_rep=p.source_rep;
        auto generation=p.next_frame++;
        p.source_rep=p.registry->reserve({1,generation,generation,1},Location::device,p.frame_bytes,p.source);
        check(p.a.upload(p.source,src.data(),p.frame_bytes),"rolling source upload");
        check(p.a.ctx_sync(),"rolling frame completion");
        p.registry->publish(p.source_rep,generation);
        p.s.frame_h2d+=p.frame_bytes;p.s.h2d+=p.frame_bytes;
    } catch(...) {p.s.poisoned=true;p.registry->poison();throw;}
}
CudaFrontierStats CudaFrontier::stats()const{state_->owned();return state_->s;}
void CudaFrontier::close(){auto& p=*state_;p.owned();need(!p.reserved&&!p.pending,"live CUDA reservations or prefetch");if(p.registry&&!p.s.poisoned){p.registry->retire(p.source_rep);p.registry->retire(p.reference_rep);need(!p.registry->live(),"resident registry retirement");}p.cleanup();need(p.s.context_destroyed&&!p.s.cleanup_errors&&!p.s.quarantined&&!p.s.poisoned,"CUDA cleanup/poison");}
bool CudaFrontier::abort()noexcept{
    auto& p=*state_;
    try{p.owned();p.s.poisoned=true;p.cleanup();
        return p.s.context_destroyed&&!p.s.cleanup_errors&&!p.s.quarantined;
    }catch(...){return false;}
}

}
