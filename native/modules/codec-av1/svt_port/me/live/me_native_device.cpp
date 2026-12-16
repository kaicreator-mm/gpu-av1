// Diagnostic live bridge. Single context owner; no speculative batching,
// Native segment-scoped cache; no host dereference outside a blocked call.
#include "me_native_mapping.hpp"
#include "resident_ready_me.hpp"
#include "../../rdoq/live/rdoq_native_abi.h"
#include "../../rdoq/live/fused_native_abi.h"
#include <bit>
#include <bitset>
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
constexpr uint64_t cap=4*1024*1024;constexpr size_t slots_n=8,rd_batch_cap=16;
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
struct Request{uint64_t scope;const R9HmeArenaGroupV1*g;const R9HmeV1*j;unsigned n;R9HmeOutV1*out;int32_t*status;int rc=-1;bool done=false;const R9FullpelV1*full{};const R9BestV1*prior{};R9BestV1*best{};const CoeffInput*txb{};int32_t*qout{},*dout{};uint16_t*eout{};bool veto{};R9FuseOutV1*fout{};const ResidualInput*residual{};int32_t*cout{};uint64_t queued_ns{};};
struct Service{
 std::mutex mu;std::condition_variable cv;std::thread worker;Request* current=nullptr;std::array<Request*,rd_batch_cap> rd_pending{};size_t rd_count=0;bool rd_active=false;
 bool stop=false,ready=false,failed=false,physical=false;unsigned limit=0,selected=0,busy=0,bypass=0,ending=0,full_limit=0,full_selected=0,full_busy=0,full_bypass=0,rd_limit=0,rd_selected=0,rd_busy=0,rd_bypass=0;
 uint64_t jobs=0,uploads=0,bytes=0,launches=0,terminal=0,hits=0,evictions=0,retired=0,ends=0,full_jobs=0,rd_jobs=0,rd_coeffs=0,rd_h2d=0,rd_d2h=0,rd_us=0,rd_waves=0,rd_peak=0,rd_rates=0,rd_ecs=0,rd_quants=0,joint_waves=0,joint_peak=0,policy_veto=0,policy_cold_veto=0,policy_saved_bytes=0,policy_work=0,policy_admit=0;bool locality=false,fused_live=false,residual_live=false;unsigned residual_cta=0;
 // Diagnostic-only sampling of eligible arrivals over the entire encode.
 // No change to default early-cap mode and no timed batching.
 struct Arrival{
  uint64_t eligible{},sampled_out{},accepted{},first_us{},last_us{},first_accept_us{},last_accept_us{},overflow{};
  std::bitset<4096> bins,accepted_bins;
  bool observe(uint64_t us,unsigned every){
   if(!eligible){first_us=us;}last_us=us;++eligible;
   auto b=us/10000;if(b<bins.size())bins.set(b);else ++overflow;
   if((eligible-1)%every){++sampled_out;return false;}return true;
  }
  void accept(uint64_t us){
   if(!accepted){first_accept_us=us;}last_accept_us=us;++accepted;auto b=us/10000;if(b<accepted_bins.size())accepted_bins.set(b);
  }
 };
 // Optional wall-clock diagnostics; counters belong to the owner or are
 // updated under mu by blocked callers. No timing-based route changes.
 struct Cost{uint64_t calls{},ns{},max_ns{};void add(uint64_t n){++calls;ns+=n;max_ns=std::max(max_ns,n);}};
 bool cost_trace=false;
 Cost upload_pack,upload_wait,me_prepare,coeff_pack,wave_wall,retire_wall;
 std::array<Cost,4> queue_wait,caller_wait;
 uint64_t now_ns()const{return cost_trace?uint64_t(std::chrono::duration_cast<std::chrono::nanoseconds>(std::chrono::steady_clock::now()-origin).count()):0;}
 unsigned kind(const Request&r)const{return r.txb?2:r.full?1:r.g?0:3;}
 void enqueue(Request&r){if(cost_trace)r.queued_ns=now_ns();}
 void dequeued(Request*r){if(cost_trace&&r)queue_wait[kind(*r)].add(now_ns()-r->queued_ns);}
 void wait_done(std::unique_lock<std::mutex>&l,Request&r){
  cv.wait(l,[&]{return r.done;});if(cost_trace)caller_wait[kind(r)].add(now_ns()-r.queued_ns);
 }
 void cost_report(const char*name,const Cost&c){std::fprintf(stderr,"R9_COST kind=%s calls=%llu ns=%llu max_ns=%llu\n",name,(unsigned long long)c.calls,(unsigned long long)c.ns,(unsigned long long)c.max_ns);}
 Arrival me_arr,fp_arr,rd_arr;unsigned me_every=1,fp_every=1,rd_every=1;bool arrival_trace=false;
 std::chrono::steady_clock::time_point origin=std::chrono::steady_clock::now();
 uint64_t stamp()const{return std::chrono::duration_cast<std::chrono::microseconds>(std::chrono::steady_clock::now()-origin).count();}
 unsigned every(const char*name){
  const char*v=std::getenv(name);if(!v)return 1;
  char*end=nullptr;auto n=std::strtoul(v,&end,10);need(end&&!*end&&n>0&&n<=4096,"diagnostic sample stride");return unsigned(n);
 }
 bool eligible(Arrival&a,unsigned step){return !arrival_trace||a.observe(stamp(),step);}
 void accepted(Arrival&a){if(arrival_trace)a.accept(stamp());}
 void report_arrival(const char*kind,const Arrival&a){
  std::fprintf(stderr,"R9_READY_WINDOW kind=%s eligible=%llu sampled_out=%llu accepted=%llu first_us=%llu last_us=%llu first_accept_us=%llu last_accept_us=%llu bins=%zu accepted_bins=%zu overflow=%llu\n",
   kind,(unsigned long long)a.eligible,(unsigned long long)a.sampled_out,(unsigned long long)a.accepted,(unsigned long long)a.first_us,(unsigned long long)a.last_us,(unsigned long long)a.first_accept_us,(unsigned long long)a.last_accept_us,a.bins.count(),a.accepted_bins.count(),(unsigned long long)a.overflow);
 }
 Service(){
  const char*s=std::getenv("R9_ME_DEVICE_TEST_LIMIT");
  const char*p=std::getenv("R9_ME_DEVICE_PHYSICAL_LIMIT");need(!(s&&p),"ambiguous device mode");if(p){s=p;physical=true;}
  if(!s)return;
  char*end=nullptr;auto n=std::strtoul(s,&end,10);if(!end||*end||!n||n>256)throw std::logic_error("test limit");
  limit=unsigned(n);
  if(const char*f=std::getenv("R9_ME_FULLPEL_LIMIT")){char*e=nullptr;auto k=std::strtoul(f,&e,10);need(physical&&e&&!*e&&k>0&&k<=256,"physical fullpel limit");full_limit=unsigned(k);}
  if(const char*f=std::getenv("R9_RDOQ_DEVICE_LIMIT")){char*e=nullptr;auto k=std::strtoul(f,&e,10);need(e&&!*e&&k>0&&k<=4096,"RDOQ diagnostic limit");rd_limit=unsigned(k);}
  const char*fl=getenv("R9_FUSED_LIVE");fused_live=fl&&std::string(fl)=="1";need(!fused_live||rd_limit,"fused quota required");
  const char*rl=getenv("R9_RESIDUAL_LIVE");residual_live=rl&&std::string(rl)=="1";need(!residual_live||fused_live,"residual requires fused mode");
  const char*ct=getenv("R9_RESIDUAL_CTA");if(ct){std::string v(ct);need(v=="0"||v=="1"||v=="2","residual CTA mode");residual_cta=unsigned(v[0]-'0');}need(!residual_cta||residual_live,"CTA requires residual mode");
  me_every=every("R9_ME_SAMPLE_EVERY");fp_every=every("R9_FULLPEL_SAMPLE_EVERY");rd_every=every("R9_RDOQ_SAMPLE_EVERY");
  arrival_trace=std::getenv("R9_READY_WINDOW")||me_every>1||fp_every>1||rd_every>1;
  const char*local=getenv("R9_ME_LOCALITY");locality=local&&std::string(local)=="1";
  cost_trace=std::getenv("R9_COST_TRACE")!=nullptr;
  worker=std::thread([this]{loop();});
  std::unique_lock l(mu);cv.wait(l,[&]{return ready||failed;});
 }
 ~Service(){
  {std::lock_guard l(mu);stop=true;cv.notify_all();}
  if(worker.joinable())worker.join();
  if(cost_trace){
   cost_report("upload_pack",upload_pack);cost_report("upload_wait",upload_wait);
   cost_report("me_prepare",me_prepare);cost_report("coeff_pack",coeff_pack);
   cost_report("wave_wall",wave_wall);cost_report("retire_wall",retire_wall);
   const char*names[]={"hme","fullpel","coeff","retire"};
   for(unsigned i=0;i<4;++i){cost_report((std::string(names[i])+"_queue").c_str(),queue_wait[i]);cost_report((std::string(names[i])+"_caller").c_str(),caller_wait[i]);}
  }
  if(arrival_trace){
   report_arrival("hme",me_arr);report_arrival("fullpel",fp_arr);report_arrival("rdoq",rd_arr);
   std::fprintf(stderr,"R9_READY_OVERLAP bin_us=10000 hme_rdoq=%zu fullpel_rdoq=%zu accepted_hme_rdoq=%zu accepted_fullpel_rdoq=%zu\n",
    (me_arr.bins&rd_arr.bins).count(),(fp_arr.bins&rd_arr.bins).count(),(me_arr.accepted_bins&rd_arr.accepted_bins).count(),(fp_arr.accepted_bins&rd_arr.accepted_bins).count());
  }

  if(locality)std::fprintf(stderr,"R9_ME_LOCALITY admitted=%llu veto=%llu cold_veto=%llu avoided_upload_bytes=%llu admitted_pixel_work=%llu\n",(unsigned long long)policy_admit,(unsigned long long)policy_veto,(unsigned long long)policy_cold_veto,(unsigned long long)policy_saved_bytes,(unsigned long long)policy_work);
  if(residual_live)std::fprintf(stderr,"R9_RESIDUAL_DEVICE cta=%u jobs=%llu coeffs=%llu waves=%llu h2d=%llu d2h=%llu\n",residual_cta,(unsigned long long)rd_jobs,(unsigned long long)rd_coeffs,(unsigned long long)rd_waves,(unsigned long long)rd_h2d,(unsigned long long)rd_d2h);
  if(fused_live&&!residual_live)std::fprintf(stderr,"R9_FUSED_DEVICE jobs=%llu coeffs=%llu waves=%llu peak=%llu h2d=%llu d2h=%llu\n",(unsigned long long)rd_jobs,(unsigned long long)rd_coeffs,(unsigned long long)rd_waves,(unsigned long long)rd_peak,(unsigned long long)rd_h2d,(unsigned long long)rd_d2h);
  if(limit)std::fprintf(stderr,"R9_HME_DEVICE mode=%s selected=%u busy=%u bypass=%u jobs=%llu uploads=%llu bytes=%llu launches=%llu terminal=%llu hits=%llu evictions=%llu retired=%llu ends=%llu full_selected=%u full_busy=%u full_bypass=%u full_jobs=%llu rd_selected=%u rd_busy=%u rd_bypass=%u rd_jobs=%llu rd_coeffs=%llu rd_h2d=%llu rd_d2h=%llu rd_us=%llu rd_waves=%llu rd_peak=%llu rd_rates=%llu rd_ecs=%llu rd_quants=%llu joint_waves=%llu joint_peak=%llu failed=%d\n",physical?"physical":"isolated_test",selected,busy,bypass,(unsigned long long)jobs,(unsigned long long)uploads,(unsigned long long)bytes,(unsigned long long)launches,(unsigned long long)terminal,(unsigned long long)hits,(unsigned long long)evictions,(unsigned long long)retired,(unsigned long long)ends,full_selected,full_busy,full_bypass,(unsigned long long)full_jobs,rd_selected,rd_busy,rd_bypass,(unsigned long long)rd_jobs,(unsigned long long)rd_coeffs,(unsigned long long)rd_h2d,(unsigned long long)rd_d2h,(unsigned long long)rd_us,(unsigned long long)rd_waves,(unsigned long long)rd_peak,(unsigned long long)rd_rates,(unsigned long long)rd_ecs,(unsigned long long)rd_quants,(unsigned long long)joint_waves,(unsigned long long)joint_peak,failed);
 }
 void loop()noexcept{
  try{
   if(physical){
    held_lease("R9_ME_SHARED_FD","/home/cc/.cache/v100-shared-lease/lease.lock");
    held_lease("R9_ME_PROJECT_FD","/home/cc/build/gpu-av1-physical.lock");
   }
   CudaDriver api;auto fake=reinterpret_cast<void(*)(int)>(dlsym(api.lib,"r9_fake_transfer"));
   auto live=reinterpret_cast<int(*)()>(dlsym(api.lib,"r9_fake_live"));
   need(physical?(!fake&&!live):(fake&&live),"physical/test driver separation");if(!physical){need(!rd_limit||dlsym(api.lib,"r9_fake_coeff_capable"),"isolated coefficient test driver required");need(!residual_live||dlsym(api.lib,"r9_fake_residual_capable"),"isolated residual driver");fake(1);}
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
   auto load_ptx=[](const char*env){
    const char*path=std::getenv(env);need(path&&*path,"coefficient PTX path");
    std::ifstream f(path,std::ios::binary|std::ios::ate);need(bool(f),"coefficient PTX open");auto n=f.tellg();need(n>0&&n<16*1024*1024,"coefficient PTX size");std::vector<char>v(size_t(n)+1);f.seekg(0);need(bool(f.read(v.data(),n)),"coefficient PTX read");return v;
   };
   std::vector<char>rd_image,fu_image,res_image;if(residual_live)res_image=physical?load_ptx("R9_RESIDUAL_DEVICE_PTX"):image;else if(rd_limit){if(physical){rd_image=load_ptx("R9_RDOQ_DEVICE_PTX");fu_image=load_ptx("R9_FUSED_DEVICE_PTX");}else{rd_image=image;fu_image=image;}}
   ResourceProfile p{};p.snapshot=1;p.gpu_admitted=true;p.admitted[Resource::device_bytes]=slots_n*cap+131072;p.admitted[Resource::pinned_bytes]=cap+131072;p.admitted[Resource::host_bytes]=cap+524288;p.admitted[Resource::task_slots]=p.admitted[Resource::event_slots]=2+bool(full_limit)+bool(rd_limit);
   std::vector<LaneRequest> req{{LaneKind::upload,cap},{LaneKind::hme,16}};if(full_limit)req.push_back({LaneKind::fullpel,1});size_t rd_lane=req.size();if(rd_limit)req.push_back({residual_live?LaneKind::residual:LaneKind::coeff,rd_batch_cap});std::array<uint64_t,slots_n> slots{};slots.fill(cap);
   if(rd_limit){auto plan=plan_lane(req[rd_lane]);p.admitted[Resource::device_bytes]+=plan.bytes;p.admitted[Resource::pinned_bytes]+=plan.bytes;p.admitted[Resource::host_bytes]+=plan.bytes+plan.control+65536;}

   std::vector<ModuleSpec> mods{{image,{"r9_me_small","r9_me_large"}}};if(full_limit)mods.push_back({full_image,{"r9_fullpel"}});if(residual_live)mods.push_back({res_image,{residual_cta==2?"r9_fused_residual_cta_quant":residual_cta==1?"r9_fused_residual_cta":"r9_fused_residual"}});else if(rd_limit){mods.push_back({rd_image,{"r9_rdoq_batch"}});mods.push_back({fu_image,{"r9_fused_coeff"}});}
   auto session=TypedDeviceSession::open(api,1,p,req,slots,65536,0,mods);auto resident=session->upload(0);auto provider=session->hme(1);std::shared_ptr<FullpelProvider<>> full;if(full_limit)full=session->fullpel(2);std::shared_ptr<CoeffProvider<>> coeff;std::shared_ptr<ResidualProvider> residual;if(residual_live)residual=session->residual(rd_lane,residual_cta);else if(rd_limit)coeff=session->coeff(rd_lane);
   CreditLedger ledger(p.admitted);Credits c{};c[Resource::task_slots]=c[Resource::event_slots]=1;Id seq=100,epoch=0;
   {std::lock_guard l(mu);ready=true;cv.notify_all();}
   auto upload=[&](size_t i,const R9ArenaV1&a,const std::shared_ptr<void>&borrow){
    auto pack_start=now_ns();++epoch;
    auto op=ledger.operation(++seq);resident->prepare(i,epoch,{a.base,size_t(a.bytes)},borrow,op);
    auto t=ledger.admit(c,op);need(bool(t),"upload admit");if(cost_trace)upload_pack.add(now_ns()-pack_start);auto wait_start=now_ns();auto ev=resident->submit(op);
    auto until=std::chrono::steady_clock::now()+std::chrono::seconds(5);
    while(ev->poll()==EventStatus::pending){if(std::chrono::steady_clock::now()>until)throw std::runtime_error("upload timeout");std::this_thread::yield();}
    auto proof=ev->proof();need(bool(proof),"upload proof");resident->publish(*proof);ledger.complete(*t,*proof);++uploads;bytes+=a.bytes;if(cost_trace)upload_wait.add(now_ns()-wait_start);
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
   auto allow=[&](Request&r,uint64_t work){
    if(!locality)return true;
    auto missing=[&](const R9ArenaV1&a){for(auto&e:cache)if(e.scope==r.scope&&same(e.arena,a))return uint64_t(0);return a.bytes;};
    uint64_t cold=missing(r.g->src)+(same(r.g->src,r.g->ref)?0:missing(r.g->ref));
    // Conservative diagnostic heuristic: minimum pixel comparisons, then
    // at least one estimated comparison per eight cold upload bytes.
    // Neither unit is a measured latency or a calibrated speed model.
    if(work<8192||work*8<cold){r.veto=true;++policy_veto;if(cold)++policy_cold_veto;policy_saved_bytes+=cold;return false;}
    ++policy_admit;policy_work+=work;return true;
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
    Request*r=nullptr;std::array<Request*,rd_batch_cap> wave{};size_t count=0;
    {
     std::unique_lock l(mu);cv.wait(l,[&]{return stop||current||rd_count;});
     if(stop&&!current&&!rd_count)break;
     r=current;dequeued(r);
     // Retirement has priority and cannot be admitted with queued work.
     if(!r||r->g){
      count=rd_count;std::copy_n(rd_pending.begin(),count,wave.begin());rd_count=0;rd_active=count!=0;for(size_t i=0;i<count;++i)dequeued(wave[i]);
     }
    }
    try{
     // Resolve native frame versions before admitting independent compute.
     // Upload itself is still synchronous; only compute waves overlap.
     std::vector<ReadyMeBatch> me;
     std::array<std::vector<unsigned>,2> ix;
     unsigned me_jobs=0;
     auto me_start=now_ns();
     if(r&&!r->g){for(size_t i=0;i<cache.size();++i)if(cache[i].scope==r->scope)retire(i);++ends;if(cost_trace)retire_wall.add(now_ns()-me_start);}
     else if(r&&r->full){
      r9full::Search q{};need(native_fullpel_descriptor(*r->g,*r->full,q),"fullpel descriptor changed");
      if(allow(*r,uint64_t(q.sw)*q.sh*4096/(q.sub?2:1))){
      auto src=resolve(r->scope,r->g->src,cache.size());auto ref=resolve(r->scope,r->g->ref,src.slot);
      std::vector<r9full::Best> prior;prior.reserve(85);for(unsigned i=0;i<85;++i)prior.push_back({r->prior[i].sad,r->prior[i].mv});
      me.emplace_back(ReadyFullpelBatch{++seq,src,ref,full,{q},std::move(prior),[&](std::span<const r9full::Best>v){
       need(v.size()==85,"fullpel result extent");for(unsigned i=0;i<85;++i)r->best[i]={v[i].sad,v[i].mv};
      }});
      }
     }else if(r){
      auto&g=*r->g;std::array<std::vector<r9me::Search>,2> desc;
      for(unsigned i=0;i<r->n;++i){r9me::Search q{};r->status[i]=1;if(native_hme_descriptor(g,r->j[i],q))continue;unsigned k=uint64_t(q.sw)*q.sh>64;desc[k].push_back(q);ix[k].push_back(i);}
      uint64_t work=0;for(auto&list:desc)for(auto&q:list)work+=uint64_t(q.sw)*q.sh*q.bw*q.bh;
      if((!ix[0].empty()||!ix[1].empty())&&allow(*r,work)){
       auto src=resolve(r->scope,g.src,cache.size());auto ref=resolve(r->scope,g.ref,src.slot);
       for(unsigned k=0;k<2;++k)if(!desc[k].empty()){
        me_jobs+=ix[k].size();
        me.emplace_back(ReadyHmeBatch{++seq,src,ref,k?HmeRoute::large_gpu:HmeRoute::small_gpu,provider,std::move(desc[k]),
         [&,k](std::span<const r9me::Result>v){need(v.size()==ix[k].size(),"result extent");for(size_t i=0;i<v.size();++i){unsigned j=ix[k][i];r->out[j]={v[i].sad,v[i].x,v[i].y};r->status[j]=0;}}});
       }
      }
     }
     // ME preparation includes synchronous reference upload subintervals;
     // do not sum these overlapping wall clocks as disjoint phases.
     if(cost_trace&&r&&r->g)me_prepare.add(now_ns()-me_start);
     // Pack a single independent coefficient lane. Borrowed caller outputs
     // remain live until the whole mixed frontier has completed.
     auto start=std::chrono::steady_clock::now();auto coeff_start=now_ns();
     std::optional<MixedWork> rd;CoeffPackStats packed{};ResidualLayout res_layout{};unsigned n=0;
     if(count&&residual_live){
      std::vector<ResidualInput> in;in.reserve(count);for(size_t i=0;i<count;++i){in.push_back(*wave[i]->residual);n+=in.back().coeff.job.txb.n;}
      rd.emplace(residual->prepare(++seq,in,[&](ResidualOutput out){
       need(out.c.size()==n&&out.q.size()==n&&out.d.size()==n&&out.result.size()==count,"residual result extent");
       size_t off=0;for(size_t i=0;i<count;++i){auto*rq=wave[i];auto k=rq->txb->job.txb.n;std::copy_n(out.c.begin()+off,k,rq->cout);std::copy_n(out.q.begin()+off,k,rq->qout);std::copy_n(out.d.begin()+off,k,rq->dout);*rq->fout=std::bit_cast<R9FuseOutV1>(out.result[i]);off+=k;}
      },&res_layout));
     }else if(count){
      std::vector<CoeffInput> in;in.reserve(count);for(size_t i=0;i<count;++i){auto&v=*wave[i]->txb;in.push_back(v);n+=v.job.txb.n;}
      rd.emplace(coeff->prepare(++seq,fused_live?CoeffKind::fused:CoeffKind::rdoq,in,[&](CoeffOutput out){
       need(out.q.size()==n&&out.dq.size()==n&&(fused_live?out.fused.size():out.eobs.size())==count,"coefficient output extent");
       size_t off=0;for(size_t i=0;i<count;++i){auto*rq=wave[i];auto k=rq->txb->job.txb.n;std::copy_n(out.q.begin()+off,k,rq->qout);std::copy_n(out.dq.begin()+off,k,rq->dout);if(fused_live){need(rq->fout!=nullptr,"fused output");*rq->fout=std::bit_cast<R9FuseOutV1>(out.fused[i]);}else *rq->eout=out.eobs[i];off+=k;}
      },&packed));
     }
     if(cost_trace&&count)coeff_pack.add(now_ns()-coeff_start);
     auto wave_start=now_ns();
     // HME small/large share one lane, hence at most one ME batch per
     // frontier; coefficient lane is independent. No collection wait.
     if(!me.empty()||rd){
      auto ms=std::span<const ReadyMeBatch>(me).first(std::min<size_t>(me.size(),1));
      auto cs=rd?std::span<const MixedWork>(&*rd,1):std::span<const MixedWork>{};
      auto st=run_ready_me(resident,ledger,ms,false,cs);
      need(st.completed==ms.size()+cs.size()&&st.terminal==Credits{},"mixed wave terminal");
      if(!ms.empty()&&rd){++joint_waves;joint_peak=std::max(joint_peak,st.peak_active);}
     }
     if(count){
      need(residual_live?residual->idle():coeff->idle(),"coefficient terminal");auto l=packed.layout;
      rd_h2d+=residual_live?res_layout.c:(fused_live?l.input_end:l.out);rd_d2h+=residual_live?res_layout.scratch-res_layout.c:l.end-l.q;rd_coeffs+=n;rd_jobs+=count;++rd_waves;++launches;rd_peak=std::max<uint64_t>(rd_peak,count);rd_rates+=packed.rates;rd_ecs+=packed.ecs;rd_quants+=packed.quants;
      rd_us+=std::chrono::duration_cast<std::chrono::microseconds>(std::chrono::steady_clock::now()-start).count();
     }
     for(size_t i=1;i<me.size();++i){auto st=run_ready_me(resident,ledger,std::span<const ReadyMeBatch>(&me[i],1));need(st.completed==1&&st.terminal==Credits{},"ME terminal");}
     if(cost_trace&&(!me.empty()||rd))wave_wall.add(now_ns()-wave_start);
     launches+=me.size();jobs+=me_jobs;if(r&&r->full&&!r->veto)++full_jobs;
     if(r)r->rc=r->veto?1:0;
     for(size_t i=0;i<count;++i)wave[i]->rc=0;
    }catch(const std::exception&e){std::fprintf(stderr,"R9 mixed device: %s\n",e.what());aborting=true;if(r)r->rc=-1;}
    // If failure occurs, drain BEFORE returning borrowed native lifetime.
    if(aborting){
     resident.reset();provider.reset();full.reset();coeff.reset();residual.reset();if(!session->close(true))std::abort();
    }
    {
     std::lock_guard l(mu);
     if(count){for(size_t i=0;i<count;++i){if(aborting)wave[i]->rc=-1;wave[i]->done=true;}rd_active=false;}
     if(r){if(r->veto){if(r->full)--full_selected;else --selected;}r->done=true;current=nullptr;}
     if(aborting){failed=true;for(size_t i=0;i<rd_count;++i){rd_pending[i]->rc=-1;rd_pending[i]->done=true;}rd_count=0;if(current){current->rc=-1;current->done=true;current=nullptr;}}
     cv.notify_all();
    }
    if(aborting)break;
   }
   if(!aborting){for(size_t i=0;i<cache.size();++i)need(!cache[i].scope,"unclosed native scope");}
   resident.reset();provider.reset();full.reset();coeff.reset();residual.reset();need(session->close(aborting),"session cleanup");
   auto st=session->backing_stats();terminal=st.allocated_device+st.allocated_pinned;need(!terminal&&(physical||live()==0),"terminal resource release");
  }catch(const std::exception&e){std::fprintf(stderr,"R9 HME device owner: %s\n",e.what());std::lock_guard l(mu);failed=true;if(current){current->rc=-1;current->done=true;current=nullptr;}for(size_t i=0;i<rd_count;++i){rd_pending[i]->rc=-1;rd_pending[i]->done=true;}rd_count=0;cv.notify_all();}
 }
 int run(Request&r){
  if(!limit)return 1;
  if(r.txb){
   std::unique_lock l(mu);if(failed)return -1;
   if(!rd_limit||bool(r.fout)!=fused_live||bool(r.residual)!=residual_live||!eligible(rd_arr,rd_every)||rd_selected>=rd_limit){++rd_bypass;return 1;}
   if(ending||rd_count>=rd_batch_cap){++rd_busy;return 1;}
   ++rd_selected;accepted(rd_arr);enqueue(r);rd_pending[rd_count++]=&r;cv.notify_all();wait_done(l,r);return r.rc;
  }
  if(r.full){
   r9full::Search q{};bool ok=full_limit&&r.g->src.bytes<=cap&&r.g->ref.bytes<=cap&&uint64_t(r.full->sw)*r.full->sh>1&&native_fullpel_descriptor(*r.g,*r.full,q);
   std::unique_lock l(mu);if(failed)return -1;
   if(!ok||!eligible(fp_arr,fp_every)||full_selected>=full_limit){++full_bypass;return 1;}
   if(current||ending){++full_busy;return 1;}
   ++full_selected;accepted(fp_arr);enqueue(r);current=&r;cv.notify_all();wait_done(l,r);return r.rc;
  }
  bool any=false;if(native_group_valid(*r.g)&&r.g->src.bytes<=cap&&r.g->ref.bytes<=cap)
   for(unsigned i=0;i<r.n;++i){r9me::Search q{};if(!native_hme_descriptor(*r.g,r.j[i],q)){any=true;break;}}
  std::unique_lock l(mu);if(failed)return -1;
  if(!any||!eligible(me_arr,me_every)||selected>=limit){++bypass;return 1;}
  if(current||ending){++busy;return 1;}
  ++selected;accepted(me_arr);enqueue(r);current=&r;cv.notify_all();wait_done(l,r);return r.rc;
 }
 int end_scope(uint64_t scope){
  if(!limit)return 0;
  Request r{scope,nullptr,nullptr,0,nullptr,nullptr};std::unique_lock l(mu);
  ++ending;cv.wait(l,[&]{return (!current&&!rd_active&&!rd_count)||failed;});if(failed){--ending;return -1;}
  enqueue(r);current=&r;cv.notify_all();wait_done(l,r);--ending;cv.notify_all();return r.rc;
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

extern "C" int r9_rdoq_device_v1(const R9TxbV1*j,const int32_t*c,int32_t*q,int32_t*d,uint16_t*e,const int16_t*scan,const int16_t*dq,const void*rate,uint32_t rsize,const void*ec,uint32_t esize){
 if(!j||!c||!q||!d||!e||!scan||!dq||!rate||!ec||rsize!=sizeof(LvMapCoeffCost)||esize!=sizeof(LvMapEobCost))return -1;
 // Diagnostic selection only, not a measured profitability threshold.
 if(j->n<256||j->n>1024||j->eob<8||*e!=j->eob)return 1;
 try{
  static_assert(sizeof(Txb)==sizeof(R9TxbV1));LvMapCoeffCost cost;LvMapEobCost eobcost;
  std::memcpy(&cost,rate,sizeof(cost));std::memcpy(&eobcost,ec,sizeof(eobcost));
  FuseJob job{};job.txb=std::bit_cast<Txb>(*j);QuantParams quant{};quant.dequant[0]=dq[0];quant.dequant[1]=dq[1];
  CoeffInput input{job,quant,{c,j->n},{q,j->n},{d,j->n},{scan,j->n},&cost,&eobcost};
  try{check_coeff(CoeffKind::rdoq,input);}catch(const std::logic_error&){return 1;}
  Request r{0,nullptr,nullptr,0,nullptr,nullptr};r.txb=&input;r.qout=q;r.dout=d;r.eout=e;return service().run(r);
 }catch(const std::exception&ex){std::fprintf(stderr,"R9 RDOQ device ABI: %s\n",ex.what());return -1;}
}

extern "C" int r9_fused_device_v1(const R9FuseJobV1*j,const R9QuantV1*p,const int32_t*c,int32_t*q,int32_t*d,const int16_t*scan,const void*rate,uint32_t rsize,const void*ec,uint32_t esize,R9FuseOutV1*out){
 if(!j||!p||!c||!q||!d||!scan||!rate||!ec||!out||rsize!=sizeof(LvMapCoeffCost)||esize!=sizeof(LvMapEobCost))return -1;
 if(j->txb.n<256||j->txb.n>1024)return 1;
 try{
  static_assert(sizeof(FuseJob)==sizeof(R9FuseJobV1)&&sizeof(QuantParams)==sizeof(R9QuantV1)&&sizeof(FuseResult)==sizeof(R9FuseOutV1));
  LvMapCoeffCost cost;LvMapEobCost eobcost;std::memcpy(&cost,rate,sizeof(cost));std::memcpy(&eobcost,ec,sizeof(eobcost));
  CoeffInput in{std::bit_cast<FuseJob>(*j),std::bit_cast<QuantParams>(*p),{c,j->txb.n},{},{},{scan,j->txb.n},&cost,&eobcost};
  try{check_coeff(CoeffKind::fused,in);}catch(const std::logic_error&){return 1;}
  Request r{0,nullptr,nullptr,0,nullptr,nullptr};r.txb=&in;r.qout=q;r.dout=d;r.fout=out;return service().run(r);
 }catch(const std::exception&e){std::fprintf(stderr,"R9 fused device ABI: %s\n",e.what());return -1;}
}

extern "C" int r9_residual_device_v1(const R9FuseJobV1*j,const R9QuantV1*p,const int16_t*res,uint32_t stride,uint32_t size,uint32_t shape,int32_t*c,int32_t*q,int32_t*d,const int16_t*scan,const void*rate,uint32_t rsize,const void*ec,uint32_t esize,R9FuseOutV1*out){
 if(!j||!p||!res||!c||!q||!d||!scan||!rate||!ec||!out||rsize!=sizeof(LvMapCoeffCost)||esize!=sizeof(LvMapEobCost))return -1;
 if((size!=16&&size!=32)||shape!=0||stride<size||stride>65536||j->txb.n!=size*size||j->txb.tx_type||j->txb.tx_size!=(size==16?2u:3u))return 1;
 try{
  LvMapCoeffCost cost;LvMapEobCost eobcost;std::memcpy(&cost,rate,sizeof(cost));std::memcpy(&eobcost,ec,sizeof(eobcost));
  CoeffInput in{std::bit_cast<FuseJob>(*j),std::bit_cast<QuantParams>(*p),{c,j->txb.n},{},{},{scan,j->txb.n},&cost,&eobcost};
  try{check_coeff(CoeffKind::fused,in);}catch(const std::logic_error&){return 1;}
  std::array<int16_t,1024> compact;for(unsigned y=0;y<size;++y)std::copy_n(res+y*stride,size,compact.begin()+y*size);
  ResidualInput ri{in,{compact.data(),j->txb.n},size,shape};
  Request r{0,nullptr,nullptr,0,nullptr,nullptr};r.txb=&in;r.qout=q;r.dout=d;r.fout=out;r.residual=&ri;r.cout=c;return service().run(r);
 }catch(const std::exception&e){std::fprintf(stderr,"R9 residual device ABI: %s\n",e.what());return -1;}
}
