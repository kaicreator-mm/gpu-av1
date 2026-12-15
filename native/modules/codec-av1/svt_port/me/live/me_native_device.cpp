// Diagnostic live bridge. Single context owner; no speculative batching,
// no persistent native pointers; each accepted request returns after retire.
#include "me_native_mapping.hpp"
#include "resident_ready_hme.hpp"
#include <array>
#include <chrono>
#include <condition_variable>
#include <cstdlib>
#include <cstdio>
#include <fstream>
#include <mutex>
#include <thread>
namespace {
using namespace r9svt;using namespace hetero;
constexpr uint64_t cap=4*1024*1024;
void need(bool b,const char*m){if(!b)throw std::logic_error(m);}
struct Request{const R9HmeArenaGroupV1*g;const R9HmeV1*j;unsigned n;R9HmeOutV1*out;int32_t*status;int rc=-1;bool done=false;};
struct Service{
 std::mutex mu;std::condition_variable cv;std::thread worker;Request* current=nullptr;
 bool stop=false,ready=false,failed=false;unsigned limit=0,selected=0,busy=0,bypass=0;
 uint64_t jobs=0,uploads=0,bytes=0,launches=0,terminal=0;
 Service(){
  const char*s=std::getenv("R9_ME_DEVICE_TEST_LIMIT");
  if(!s)return;
  char*end=nullptr;auto n=std::strtoul(s,&end,10);if(!end||*end||!n||n>256)throw std::logic_error("test limit");
  limit=unsigned(n);worker=std::thread([this]{loop();});
  std::unique_lock l(mu);cv.wait(l,[&]{return ready||failed;});
 }
 ~Service(){
  {std::lock_guard l(mu);stop=true;cv.notify_all();}
  if(worker.joinable())worker.join();
  if(limit)std::fprintf(stderr,"R9_HME_DEVICE_TEST selected=%u busy=%u bypass=%u jobs=%llu uploads=%llu bytes=%llu launches=%llu terminal=%llu failed=%d\n",selected,busy,bypass,(unsigned long long)jobs,(unsigned long long)uploads,(unsigned long long)bytes,(unsigned long long)launches,(unsigned long long)terminal,failed);
 }
 void loop()noexcept{
  try{
   // This live diagnostic cannot create a physical GPU context. Actual
   // CudaDriver/Provider path is linked, but explicit isolated test DSO
   // must be present before ANY context creation. Future physical
   // admission must be an explicit machine-lease-aware entry point.
   CudaDriver api;auto fake=reinterpret_cast<void(*)(int)>(dlsym(api.lib,"r9_fake_transfer"));
   auto live=reinterpret_cast<int(*)()>(dlsym(api.lib,"r9_fake_live"));
   need(fake&&live,"isolated test driver required");fake(1);
   ResourceProfile p{};p.snapshot=1;p.gpu_admitted=true;p.admitted[Resource::device_bytes]=2*cap+65536;p.admitted[Resource::pinned_bytes]=cap+65536;p.admitted[Resource::host_bytes]=cap+262144;p.admitted[Resource::task_slots]=p.admitted[Resource::event_slots]=2;
   std::array<LaneRequest,2> req{{{LaneKind::upload,cap},{LaneKind::hme,16}}};std::array<uint64_t,2> slots{cap,cap};
   const char image[]="isolated HME test";std::array<ModuleSpec,1> mods{{{{image,sizeof(image)},{"r9_me_small","r9_me_large"}}}};
   auto session=TypedDeviceSession::open(api,1,p,req,slots,65536,0,mods);auto resident=session->upload(0);auto provider=session->hme(1);
   CreditLedger ledger(p.admitted);Credits c{};c[Resource::task_slots]=c[Resource::event_slots]=1;Id seq=100,epoch=0;
   {std::lock_guard l(mu);ready=true;cv.notify_all();}
   auto upload=[&](size_t i,const R9ArenaV1&a,const std::shared_ptr<void>&borrow){
    auto op=ledger.operation(++seq);resident->prepare(i,epoch,{a.base,size_t(a.bytes)},borrow,op);
    auto t=ledger.admit(c,op);need(bool(t),"upload admit");auto ev=resident->submit(op);
    auto until=std::chrono::steady_clock::now()+std::chrono::seconds(5);
    while(ev->poll()==EventStatus::pending){if(std::chrono::steady_clock::now()>until)throw std::runtime_error("upload timeout");std::this_thread::yield();}
    auto proof=ev->proof();need(bool(proof),"upload proof");resident->publish(*proof);ledger.complete(*t,*proof);++uploads;bytes+=a.bytes;
   };
   bool aborting=false;
   for(;;){
    Request*r;{std::unique_lock l(mu);cv.wait(l,[&]{return stop||current;});if(stop&&!current)break;r=current;}
    try{
     auto&g=*r->g;std::array<std::vector<r9me::Search>,2> desc;std::array<std::vector<unsigned>,2> ix;
     for(unsigned i=0;i<r->n;++i){r9me::Search q{};r->status[i]=1;if(native_hme_descriptor(g,r->j[i],q))continue;unsigned k=uint64_t(q.sw)*q.sh>64;desc[k].push_back(q);ix[k].push_back(i);}
     if(!ix[0].empty()||!ix[1].empty()){
      ++epoch;
      // Token denotes blocked native call, not an independent native ref.
      // All host copies occur while the original native owner is blocked.
      auto borrow=std::shared_ptr<void>(r,[](void*){});
      upload(0,g.src,borrow);upload(1,g.ref,borrow);
      for(unsigned k=0;k<2;++k)if(!desc[k].empty()){
       ReadyHmeBatch b{++seq,{0,epoch},{1,epoch},k?HmeRoute::large_gpu:HmeRoute::small_gpu,provider,std::move(desc[k]),
        [&,k](std::span<const r9me::Result>v){need(v.size()==ix[k].size(),"result extent");for(size_t i=0;i<v.size();++i){unsigned j=ix[k][i];r->out[j]={v[i].sad,v[i].x,v[i].y};r->status[j]=0;}}};
       auto stats=run_ready_hme(resident,ledger,std::span(&b,1));need(stats.completed==1&&stats.terminal==Credits{},"HME terminal");jobs+=ix[k].size();++launches;
      }
      for(unsigned i=0;i<2;++i){resident->seal(i,epoch);resident->commit(i,epoch);resident->retire(i,epoch);}
     }
     r->rc=0;
    }catch(const std::exception&e){std::fprintf(stderr,"R9 HME device test: %s\n",e.what());aborting=true;r->rc=-1;}
    // If failure occurs, drain BEFORE returning borrowed native lifetime.
    if(aborting){
     resident.reset();provider.reset();if(!session->close(true))std::abort();
    }
    {std::lock_guard l(mu);r->done=true;current=nullptr;if(aborting)failed=true;cv.notify_all();}
    if(aborting)break;
   }
   resident.reset();provider.reset();need(session->close(aborting),"session cleanup");
   auto st=session->backing_stats();terminal=st.allocated_device+st.allocated_pinned;need(!terminal&&live()==0,"terminal resource release");
  }catch(const std::exception&e){std::fprintf(stderr,"R9 HME device owner: %s\n",e.what());std::lock_guard l(mu);failed=true;if(current){current->rc=-1;current->done=true;current=nullptr;}cv.notify_all();}
 }
 int run(Request&r){
  if(!limit)return 1;
  bool any=false;if(native_group_valid(*r.g)&&r.g->src.bytes<=cap&&r.g->ref.bytes<=cap)
   for(unsigned i=0;i<r.n;++i){r9me::Search q{};if(!native_hme_descriptor(*r.g,r.j[i],q)){any=true;break;}}
  std::unique_lock l(mu);if(failed)return -1;
  if(!any||selected>=limit){++bypass;return 1;}
  if(current){++busy;return 1;}
  ++selected;current=&r;cv.notify_all();cv.wait(l,[&]{return r.done;});return r.rc;
 }
};
Service& service(){static Service s;return s;}
}
extern "C" int r9_me_hme_device_v1(const R9HmeArenaGroupV1*g,const R9HmeV1*j,uint32_t n,R9HmeOutV1*out,int32_t*status){
 if(!g||!j||!out||!status||!n||n>16)return -1;
 try{Request r{g,j,n,out,status};return service().run(r);}catch(const std::exception&e){std::fprintf(stderr,"R9 HME device ABI: %s\n",e.what());return -1;}
}
