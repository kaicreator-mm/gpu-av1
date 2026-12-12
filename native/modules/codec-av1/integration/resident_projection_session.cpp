// D01 opt-in session extension. Compile with the accepted B05 provider
// source directory on the include path; reuse its exact kernels, allocation,
// checked wave executor and teardown rather than forking implementation.
#include "resident_projection.cpp"
#include "resident_frame_window.hpp"

namespace {
struct Window {
    explicit Window(unsigned limit):frames(limit){}
    State state;
    gav1::d01::ResidentFrameWindow frames;
    std::array<uint64_t,6> before{};
    unsigned prior_reuses{};
    bool owner() const noexcept {return state.owner==std::this_thread::get_id();}
    void fail() noexcept {frames.fail();state.failed=true;}
    std::array<uint64_t,6> counters() const noexcept {
        return {state.waves,state.items,state.h2d,state.d2h,state.launches,state.proofs};
    }
};
}
extern "C" int r5_d01_resident_window_open(const char* cubin,const uint8_t* source,
        const uint8_t* reference,size_t n,unsigned limit,void** handle) noexcept {
    try{
        need(handle&&!*handle&&source&&reference&&n==frame,"window open extent");
        auto w=std::make_unique<Window>(limit);
        need(!w->frames.begin({reference,n}),"first reference reuse");
        w->state.start(cubin,source,reference);*handle=w.release();return 0;
    }catch(const std::exception& e){std::cerr<<"resident window open "<<e.what()<<'\n';return 1;}
}
extern "C" int r5_d01_resident_window_begin(void* handle,const uint8_t* source,
        const uint8_t* reference,size_t n) noexcept {
    auto* w=static_cast<Window*>(handle);if(!w||!w->owner())return 1;
    try{
        auto& s=w->state;s.usable();need(source&&reference&&n==frame&&s.ledger&&!s.ledger->live(),"window rebind extent");
        w->before=w->counters();w->prior_reuses=w->frames.reuses();
        const bool same=w->frames.begin({reference,n});
        // All previous wave completions have retired. Upload synchronously
        // before admitting any new descriptor. No other context is current
        // on this dedicated owner; no partially uploaded frame can execute.
        ck(s.a.upload(s.src,source,frame),"window source H2D");s.h2d+=frame;
        if(!same){ck(s.a.upload(s.ref,reference,frame),"window reference H2D");s.h2d+=frame;}
        return 0;
    }catch(const std::exception& e){w->fail();std::cerr<<"resident window begin "<<e.what()<<'\n';return 2;}
}
extern "C" int r5_d01_resident_window_run(void* handle,const Request* req,const Desc* d,
        Response* result,size_t count) noexcept {
    auto* w=static_cast<Window*>(handle);if(!w||!w->owner())return 1;
    try{
        w->state.usable();w->frames.wave();
        need(r5_resident_run(&w->state,req,d,result,count)==0,"window provider wave");return 0;
    }catch(const std::exception& e){w->fail();std::cerr<<"resident window run "<<e.what()<<'\n';return 2;}
}
// Per-picture receipt: actual deltas, frame completion, reference reuse,
// completed pictures. This is deliberately NOT context destruction proof.
extern "C" int r5_d01_resident_window_end(void* handle,uint64_t* stats,size_t count) noexcept {
    auto* w=static_cast<Window*>(handle);if(!w||!w->owner())return 1;
    try{
        auto& s=w->state;s.usable();need(stats&&count==12&&s.ledger&&!s.ledger->live(),"window end extent");
        auto v=w->counters();for(size_t i=0;i<v.size();++i){need(v[i]>=w->before[i],"window counter regression");v[i]-=w->before[i];}
        const auto reused=w->frames.reuses()-w->prior_reuses;
        need(v[0]==300&&v[1]>=300&&v[1]<=300*cap&&v[2]==(2-reused)*frame+40*v[1]&&v[4]==3*v[0]&&v[5]==v[0],"window frame evidence");
        w->frames.end();
        const std::array<uint64_t,12> out{v[0],v[1],v[2],v[3],v[4],v[5],s.device,pinned,s.scratch,1,reused,w->frames.frames()};
        std::copy(out.begin(),out.end(),stats);return 0;
    }catch(const std::exception& e){w->fail();std::cerr<<"resident window end "<<e.what()<<'\n';return 2;}
}
// Final receipt: only here can a window claim real context destruction.
// Always attempt teardown on its owner, including after a failed frame.
extern "C" int r5_d01_resident_window_close(void* handle,uint64_t* stats,size_t count) noexcept {
    auto* w=static_cast<Window*>(handle);if(!w||!w->owner()||!stats||count!=12)return 1;
    auto owned=std::unique_ptr<Window>(w);auto& s=w->state;
    bool complete=w->frames.ready_to_close()&&!s.failed&&s.ledger&&!s.ledger->live();
    auto v=w->counters();bool closed=s.close();
    const std::array<uint64_t,12> out{v[0],v[1],v[2],v[3],v[4],v[5],s.device,pinned,s.scratch,uint64_t(closed),w->frames.reuses(),w->frames.frames()};
    std::copy(out.begin(),out.end(),stats);return closed&&complete?0:2;
}
