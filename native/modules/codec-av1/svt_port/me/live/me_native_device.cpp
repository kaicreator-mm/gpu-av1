// Diagnostic live bridge. Single context owner; no speculative batching,
// Native segment-scoped cache; no host dereference outside a blocked call.
#include "me_native_mapping.hpp"
#include "resident_ready_me.hpp"
#include <array>
#include <chrono>
#include <condition_variable>
#include <cstdlib>
#include <cstdio>
#include <fstream>
#include <mutex>
#include <thread>
#include <sys/file.h>
#include <sys/stat.h>
#include <fcntl.h>
#include <unistd.h>
#include <cerrno>
namespace {
using namespace r9svt;using namespace hetero;
constexpr uint64_t cap=4*1024*1024;constexpr size_t slots_n=8;
void need(bool b,const char*m){if(!b)throw std::logic_error(m);}
// Inherited launcher leases are required for the explicit physical arm.
void held_lease(const char*name,const char*path){
 const char*s=std::getenv(name);need(s&&*s,"missing lease fd");char*end=nullptr;long fd=std::strtol(s,&end,10);
 need(end&&!*end&&fd>=3&&fd<1024,"lease fd");struct stat a{},b{};
 need(fstat(int(fd),&a)==0&&stat(path,&b)==0&&S_ISREG(a.st_mode)&&a.st_dev==b.st_dev&&a.st_ino==b.st_ino,"lease identity");
 need(flock(int(fd),LOCK_EX|LOCK_NB)==0,"lease exclusive");
 int check=open(path,O_RDONLY|O_CLOEXEC);need(check>=0,"lease open");
 int rc=flock(check,LOCK_EX|LOCK_NB),e=errno;close(check);need(rc!=0&&(e==EWOULDBLOCK||e==EAGAIN),"lease not held");
}
struct Request{uint64_t scope;const R9HmeArenaGroupV1*g;const R9HmeV1*j;unsigned n;R9HmeOutV1*out;int32_t*status;int rc=-1;bool done=false;const R9FullpelV1*full{};const R9BestV1*prior{};R9BestV1*best{};};
struct Service{
 std::mutex mu;std::condition_variable cv;std::thread worker;Request* current=nullptr;
 bool stop=false,ready=false,failed=false,physical=false;unsigned limit=0,selected=0,busy=0,bypass=0,ending=0,full_limit=0,full_selected=0,full_busy=0,full_bypass=0;
 uint64_t jobs=0,uploads=0,bytes=0,launches=0,terminal=0,hits=0,evictions=0,retired=0,ends=0,full_jobs=0;
 Service(){
  const char*s=std::getenv("R9_ME_DEVICE_TEST_LIMIT");
  const char*p=std::getenv("R9_ME_DEVICE_PHYSICAL_LIMIT");need(!(s&&p),"ambiguous device mode");if(p){s=p;physical=true;}
  if(!s)return;
  char*end=nullptr;auto n=std::strtoul(s,&end,10);if(!end||*end||!n||n>256)throw std::logic_error("test limit");
  limit=unsigned(n);
  if(const char*f=std::getenv("R9_ME_FULLPEL_LIMIT")){char*e=nullptr;auto k=std::strtoul(f,&e,10);need(physical&&e&&!*e&&k>0&&k<=256,"physical fullpel limit");full_limit=unsigned(k);}
  worker=std::thread([this]{loop();});
  std::unique_lock l(mu);cv.wait(l,[&]{return ready||failed;});
 }
 ~Service(){
  {std::lock_guard l(mu);stop=true;cv.notify_all();}
  if(worker.joinable())worker.join();
  if(limit)std::fprintf(stderr,"R9_HME_DEVICE mode=%s selected=%u busy=%u bypass=%u jobs=%llu uploads=%llu bytes=%llu launches=%llu terminal=%llu hits=%llu evictions=%llu retired=%llu ends=%llu full_selected=%u full_busy=%u full_bypass=%u full_jobs=%llu failed=%d\n",physical?"physical":"isolated_test",selected,busy,bypass,(unsigned long long)jobs,(unsigned long long)uploads,(unsigned long long)bytes,(unsigned long long)launches,(unsigned long long)terminal,(unsigned long long)hits,(unsigned long long)evictions,(unsigned long long)retired,(unsigned long long)ends,full_selected,full_busy,full_bypass,(unsigned long long)full_jobs,failed);
 }
 void loop()noexcept{
  try{
   if(physical){
    held_lease("R9_ME_SHARED_FD","/home/cc/.cache/v100-shared-lease/lease.lock");
    held_lease("R9_ME_PROJECT_FD","/home/cc/build/gpu-av1-physical.lock");
   }
   CudaDriver api;auto fake=reinterpret_cast<void(*)(int)>(dlsym(api.lib,"r9_fake_transfer"));
   auto live=reinterpret_cast<int(*)()>(dlsym(api.lib,"r9_fake_live"));
   need(physical?(!fake&&!live):(fake&&live),"physical/test driver separation");if(!physical)fake(1);
   std::vector<char> image;
   if(physical){
    const char*path=std::getenv("R9_ME_DEVICE_PTX");need(path&&*path,"missing pinned PTX");
    std::ifstream f(path,std::ios::binary|std::ios::ate);need(bool(f),"PTX open");auto n=f.tellg();need(n>0&&n<16*1024*1024,"PTX size");image.resize(size_t(n)+1);f.seekg(0);need(bool(f.read(image.data(),n)),"PTX read");
   }else{const char t[]="isolated HME test";image.assign(t,t+sizeof(t));}
   std::vector<char> full_image;
   if(full_limit){
    const char*path=std::getenv("R9_ME_FULLPEL_PTX");need(path&&*path,"fullpel PTX path");
    std::ifstream f(path,std::ios::binary|std::ios::ate);need(bool(f),"fullpel PTX open");auto n=f.tellg();need(n>0&&n<16*1024*1024,"fullpel PTX size");full_image.resize(size_t(n)+1);f.seekg(0);need(bool(f.read(full_image.data(),n)),"fullpel PTX read");
   }
   ResourceProfile p{};p.snapshot=1;p.gpu_admitted=true;p.admitted[Resource::device_bytes]=slots_n*cap+65536;p.admitted[Resource::pinned_bytes]=cap+65536;p.admitted[Resource::host_bytes]=cap+262144;p.admitted[Resource::task_slots]=p.admitted[Resource::event_slots]=full_limit?3:2;
   std::vector<LaneRequest> req{{LaneKind::upload,cap},{LaneKind::hme,16}};if(full_limit)req.push_back({LaneKind::fullpel,1});std::array<uint64_t,slots_n> slots{};slots.fill(cap);
   std::vector<ModuleSpec> mods{{image,{"r9_me_small","r9_me_large"}}};if(full_limit)mods.push_back({full_image,{"r9_fullpel"}});
   auto session=TypedDeviceSession::open(api,1,p,req,slots,65536,0,mods);auto resident=session->upload(0);auto provider=session->hme(1);std::shared_ptr<FullpelProvider<>> full;if(full_limit)full=session->fullpel(2);
   CreditLedger ledger(p.admitted);Credits c{};c[Resource::task_slots]=c[Resource::event_slots]=1;Id seq=100,epoch=0;
   {std::lock_guard l(mu);ready=true;cv.notify_all();}
   auto upload=[&](size_t i,const R9ArenaV1&a,const std::shared_ptr<void>&borrow){
    ++epoch;
    auto op=ledger.operation(++seq);resident->prepare(i,epoch,{a.base,size_t(a.bytes)},borrow,op);
    auto t=ledger.admit(c,op);need(bool(t),"upload admit");auto ev=resident->submit(op);
    auto until=std::chrono::steady_clock::now()+std::chrono::seconds(5);
    while(ev->poll()==EventStatus::pending){if(std::chrono::steady_clock::now()>until)throw std::runtime_error("upload timeout");std::this_thread::yield();}
    auto proof=ev->proof();need(bool(proof),"upload proof");resident->publish(*proof);ledger.complete(*t,*proof);++uploads;bytes+=a.bytes;
   };
   struct Entry{uint64_t scope{};R9ArenaV1 arena{};Id epoch{};uint64_t used{};};
   std::array<Entry,slots_n> cache{};uint64_t clock=0;
   auto retire=[&](size_t i){
    auto&e=cache[i];if(!e.scope)return;
    resident->seal(i,e.epoch);resident->commit(i,e.epoch);resident->retire(i,e.epoch);e={};++retired;
   };
   auto same=[](const R9ArenaV1&a,const R9ArenaV1&b){
    return a.base==b.base&&a.bytes==b.bytes&&a.picture==b.picture&&a.descriptor==b.descriptor&&a.stride==b.stride&&a.width==b.width&&a.height==b.height&&a.scale==b.scale&&a.bit_depth==b.bit_depth&&a.packed==b.packed;
   };
   auto resolve=[&](uint64_t scope,const R9ArenaV1&a,size_t exclude)->FrameRead{
    for(size_t i=0;i<cache.size();++i)if(cache[i].scope==scope&&same(cache[i].arena,a)){
     cache[i].used=++clock;++hits;return {i,cache[i].epoch};
    }
    size_t i=cache.size();
    for(size_t k=0;k<cache.size();++k)if(k!=exclude&&(!cache[k].scope||(i==cache.size()||cache[k].used<cache[i].used))){
     i=k;if(!cache[k].scope)break;
    }
    need(i<cache.size(),"cache slot");if(cache[i].scope){retire(i);++evictions;}
    // Token represents the existing native segment hold, NOT an extra
    // SVT wrapper ref. Never dereference its arena outside a blocked call.
    auto borrow=std::make_shared<uint64_t>(scope);
    upload(i,a,borrow);cache[i]={scope,a,epoch,++clock};return {i,epoch};
   };
   bool aborting=false;
   for(;;){
    Request*r;{std::unique_lock l(mu);cv.wait(l,[&]{return stop||current;});if(stop&&!current)break;r=current;}
    try{
     if(!r->g){for(size_t i=0;i<cache.size();++i)if(cache[i].scope==r->scope)retire(i);++ends;r->rc=0;}
     else if(r->full){
      r9full::Search q{};need(native_fullpel_descriptor(*r->g,*r->full,q),"fullpel descriptor changed");
      auto src=resolve(r->scope,r->g->src,cache.size());auto ref=resolve(r->scope,r->g->ref,src.slot);
      std::vector<r9full::Best> prior;prior.reserve(85);for(unsigned i=0;i<85;++i)prior.push_back({r->prior[i].sad,r->prior[i].mv});
      ReadyMeBatch b=ReadyFullpelBatch{++seq,src,ref,full,{q},std::move(prior),[&](std::span<const r9full::Best>v){
       need(v.size()==85,"fullpel result extent");for(unsigned i=0;i<85;++i)r->best[i]={v[i].sad,v[i].mv};
      }};
      auto stats=run_ready_me(resident,ledger,std::span(&b,1));need(stats.completed==1&&stats.terminal==Credits{},"fullpel terminal");++full_jobs;++launches;r->rc=0;
     }
     else {
     auto&g=*r->g;std::array<std::vector<r9me::Search>,2> desc;std::array<std::vector<unsigned>,2> ix;
     for(unsigned i=0;i<r->n;++i){r9me::Search q{};r->status[i]=1;if(native_hme_descriptor(g,r->j[i],q))continue;unsigned k=uint64_t(q.sw)*q.sh>64;desc[k].push_back(q);ix[k].push_back(i);}
     if(!ix[0].empty()||!ix[1].empty()){
      auto src=resolve(r->scope,g.src,cache.size());
      auto ref=resolve(r->scope,g.ref,src.slot);
      for(unsigned k=0;k<2;++k)if(!desc[k].empty()){
       ReadyHmeBatch b{++seq,src,ref,k?HmeRoute::large_gpu:HmeRoute::small_gpu,provider,std::move(desc[k]),
        [&,k](std::span<const r9me::Result>v){need(v.size()==ix[k].size(),"result extent");for(size_t i=0;i<v.size();++i){unsigned j=ix[k][i];r->out[j]={v[i].sad,v[i].x,v[i].y};r->status[j]=0;}}};
       auto stats=run_ready_hme(resident,ledger,std::span(&b,1));need(stats.completed==1&&stats.terminal==Credits{},"HME terminal");jobs+=ix[k].size();++launches;
      }
     }
     r->rc=0;
     }
    }catch(const std::exception&e){std::fprintf(stderr,"R9 HME device test: %s\n",e.what());aborting=true;r->rc=-1;}
    // If failure occurs, drain BEFORE returning borrowed native lifetime.
    if(aborting){
     resident.reset();provider.reset();full.reset();if(!session->close(true))std::abort();
    }
    {std::lock_guard l(mu);r->done=true;current=nullptr;if(aborting)failed=true;cv.notify_all();}
    if(aborting)break;
   }
   if(!aborting){for(size_t i=0;i<cache.size();++i)need(!cache[i].scope,"unclosed native scope");}
   resident.reset();provider.reset();full.reset();need(session->close(aborting),"session cleanup");
   auto st=session->backing_stats();terminal=st.allocated_device+st.allocated_pinned;need(!terminal&&(physical||live()==0),"terminal resource release");
  }catch(const std::exception&e){std::fprintf(stderr,"R9 HME device owner: %s\n",e.what());std::lock_guard l(mu);failed=true;if(current){current->rc=-1;current->done=true;current=nullptr;}cv.notify_all();}
 }
 int run(Request&r){
  if(!limit)return 1;
  if(r.full){
   r9full::Search q{};bool ok=full_limit&&r.g->src.bytes<=cap&&r.g->ref.bytes<=cap&&uint64_t(r.full->sw)*r.full->sh>1&&native_fullpel_descriptor(*r.g,*r.full,q);
   std::unique_lock l(mu);if(failed)return -1;
   if(!ok||full_selected>=full_limit){++full_bypass;return 1;}
   if(current||ending){++full_busy;return 1;}
   ++full_selected;current=&r;cv.notify_all();cv.wait(l,[&]{return r.done;});return r.rc;
  }
  bool any=false;if(native_group_valid(*r.g)&&r.g->src.bytes<=cap&&r.g->ref.bytes<=cap)
   for(unsigned i=0;i<r.n;++i){r9me::Search q{};if(!native_hme_descriptor(*r.g,r.j[i],q)){any=true;break;}}
  std::unique_lock l(mu);if(failed)return -1;
  if(!any||selected>=limit){++bypass;return 1;}
  if(current||ending){++busy;return 1;}
  ++selected;current=&r;cv.notify_all();cv.wait(l,[&]{return r.done;});return r.rc;
 }
 int end_scope(uint64_t scope){
  if(!limit)return 0;
  Request r{scope,nullptr,nullptr,0,nullptr,nullptr};std::unique_lock l(mu);
  ++ending;cv.wait(l,[&]{return !current||failed;});if(failed){--ending;return -1;}
  current=&r;cv.notify_all();cv.wait(l,[&]{return r.done;});--ending;cv.notify_all();return r.rc;
 }
};
Service& service(){static Service s;return s;}
}
extern "C" int r9_me_hme_device_scoped_v1(uint64_t scope,const R9HmeArenaGroupV1*g,const R9HmeV1*j,uint32_t n,R9HmeOutV1*out,int32_t*status){
 if(!scope||!g||!j||!out||!status||!n||n>16)return -1;
 try{Request r{scope,g,j,n,out,status};return service().run(r);}catch(const std::exception&e){std::fprintf(stderr,"R9 HME device ABI: %s\n",e.what());return -1;}
}

extern "C" int r9_me_device_end_scope_v1(uint64_t scope){
 try{return scope?service().end_scope(scope):-1;}catch(...){return -1;}
}

extern "C" int r9_me_fullpel_device_scoped_v1(uint64_t scope,const R9HmeArenaGroupV1*g,const R9FullpelV1*j,const R9BestV1*prior,R9BestV1*out){
 if(!scope||!g||!j||!prior||!out)return -1;
 try{Request r{scope,g,nullptr,0,nullptr,nullptr};r.full=j;r.prior=prior;r.best=out;return service().run(r);}catch(const std::exception&e){std::fprintf(stderr,"R9 Fullpel device ABI: %s\n",e.what());return -1;}
}
