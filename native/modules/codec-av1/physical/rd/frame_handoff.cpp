// B05 host-mediated B01 original / committed LAST handoff.
// No raw device pointer escape; close B01 context before B04 opens.
#include "frame_dma_pool.hpp"
#include <array>
#include <chrono>
#include <iostream>
using namespace hetero;
using namespace gav1::r5;
namespace {
void need(bool b,const char* m){if(!b)throw std::runtime_error(m);}
CompletionProof wait(CompletionEvent& e){
    const auto end=std::chrono::steady_clock::now()+std::chrono::seconds(10);
    while(std::chrono::steady_clock::now()<end){
        if(auto p=e.proof())return *p;
        if(e.poll()==EventStatus::failed)throw std::runtime_error("B01 event failure");
        std::this_thread::yield();
    }
    throw std::runtime_error("B01 completion timeout");
}
Credits charge(){Credits c{};c[Resource::task_slots]=c[Resource::event_slots]=1;return c;}
}
extern "C" int r5_reference_handoff(const uint8_t* source,const uint8_t* ref,size_t n,
 uint8_t* out_source,uint8_t* out_ref,uint64_t* result,size_t count)noexcept{
 try{
    need(source&&ref&&out_source&&out_ref&&result&&count==8&&n==368640,"frame extent");
    ResourceProfile p{};p.snapshot=1;p.gpu_admitted=true;
    p.admitted[Resource::device_bytes]=64*1024*1024;
    p.admitted[Resource::host_bytes]=32*1024*1024;p.admitted[Resource::pinned_bytes]=16*1024*1024;
    p.admitted[Resource::task_slots]=p.admitted[Resource::event_slots]=2;
    FrameDmaPool pool(p,640,384,1,1,2);
    auto caps=pool.work_credits();CreditLedger ledger(caps);
    unsigned task=1;
    auto upload=[&](DataVersion id,FrameKind k,const uint8_t* b){
        auto op=ledger.operation(task++);auto v=std::make_shared<ResidentFrame>(id,op);
        auto t=ledger.admit(charge(),op);need(bool(t),"upload admission");
        auto e=pool.upload(op,v,k,{b,n});auto proof=wait(*e);
        v->publish(proof);ledger.complete(*t,proof);v->commit();return v;
    };
    auto prior=upload({85,2,1},FrameKind::filtered,ref);
    auto original=upload({85,1,2},FrameKind::original,source);
    auto op1=ledger.operation(task++),op2=ledger.operation(task++);
    auto t1=ledger.admit(charge(),op1),t2=ledger.admit(charge(),op2);
    need(t1&&t2&&ledger.live()==2,"two reader admission");
    // Device readbacks are internal until both terminal reader proofs.
    std::vector<uint8_t> s(n),r(n);
    auto e1=pool.download(op1,original,FrameKind::original,s);
    auto e2=pool.download(op2,prior,FrameKind::filtered,r);
    original->seal();prior->seal();
    need(!original->can_retire()&&!prior->can_retire(),"no premature reuse");
    auto p1=wait(*e1);original->release(op1,p1);ledger.complete(*t1,p1);
    auto p2=wait(*e2);prior->release(op2,p2);ledger.complete(*t2,p2);
    pool.retire(original,FrameKind::original);pool.retire(prior,FrameKind::filtered);
    need(std::equal(s.begin(),s.end(),source)&&std::equal(r.begin(),r.end(),ref),"actual handoff bytes");
    need(ledger.live()==0&&ledger.used()==Credits{}&&pool.close(),"terminal B01 ownership");
    auto stats=pool.stats();need(stats.destroyed&&!stats.quarantined&&stats.recycles==2&&stats.uploads==2&&stats.downloads==2,"actual DMA retirement");
    std::copy(s.begin(),s.end(),out_source);std::copy(r.begin(),r.end(),out_ref);
    std::array<uint64_t,8> v{stats.uploads,stats.downloads,stats.h2d,stats.d2h,stats.recycles,stats.device_bytes,stats.pinned_bytes,uint64_t(stats.destroyed)};
    std::copy(v.begin(),v.end(),result);return 0;
 }catch(const std::exception& e){std::cerr<<"B05_FRAME_HANDOFF "<<e.what()<<"\n";return 1;}catch(...){return 2;}
}
