#include "gav1/resident_numeric.hpp"
#include "gav1/native_quantizer.hpp"
#include "compact_restore_simd.hpp"
#include "gav1/numeric_table_pack.hpp"
#include "gav1/resident_ingress.hpp"
#include "hetero/cuda_driver.hpp"
#include "hetero/cuda_backing_slots.hpp"
#include "hetero/bounded_backing_pool.hpp"
#include "hetero/cuda_completion.hpp"
#include "hetero/generated_execution.hpp"
#include "gav1/stage_gate.hpp"
#include "gav1/fused_numeric_launch.hpp"
#include <optional>
#include <bit>
#include "hetero/optimization.hpp"
#include <algorithm>
#include <chrono>
#include <cstring>
#include <fstream>
#include <map>
#include <mutex>
#include <sched.h>
#include <stdexcept>
namespace gav1 {
using namespace hetero;
namespace {
constexpr uint64_t mib=1024*1024,host_cap=256*mib,device_cap=64*mib,pinned_cap=16*mib,control=192*mib;
constexpr unsigned cap=280;
constexpr uint64_t plane_cap=1920ULL*1088*3/2,pool_cap=2*plane_cap+mib;
constexpr uint64_t input_cap=cap*20,output_cap=cap*(116+4*4096);
constexpr uint64_t scratch_cap=cap*(4172+2*4104+2*16+116);
constexpr Id sid=7320;
constexpr size_t intra_bytes=81*sizeof(int);
constexpr uint64_t asset_cap=mib,fused_reserve=mib;
void need(bool x,const char* s){if(!x)throw std::runtime_error(s);}
void check(int rc,const char* s){if(rc)throw std::runtime_error(std::string(s)+":"+std::to_string(rc));}
std::vector<char> load_cubin(const char* path){
 std::ifstream f(path,std::ios::binary|std::ios::ate);auto n=f.tellg();need(bool(f)&&n>0&&n<static_cast<std::streamoff>(32*mib),"numeric cubin");
 std::vector<char> bytes(static_cast<size_t>(n));f.seekg(0);f.read(bytes.data(),n);need(bool(f),"numeric cubin read");return bytes;
}
struct FusedRequest {FusedNumericJob job;bool fault{};};
using NumericEventQueue=EventBatchQueue<FusedNumericKind,FusedRequest>;
struct Region{unsigned origin,stride,n,id;};
static_assert(sizeof(Region)==16&&sizeof(int)==4);
// Logical codec slots preserve generation identity. Only the immutable
// device input pool remains borrowed between batches (slot 4). Other
// backing returns to the context-wide pool after terminal reader proof.
class NumericBacking {
 struct Slot {BackingSlotSpec spec;DataVersion last{};PoolLease lease{};bool live{};};
 std::unique_ptr<CudaBackingSlots> legacy_;
 BoundedBackingPool* common_{};
 uint64_t owner_id_{};
 std::thread::id owner_=std::this_thread::get_id();
 std::vector<Slot> slots_;
 BackingSlotStats stat_;
 void owned()const{need(owner_==std::this_thread::get_id()&&!stat_.closed,"numeric backing owner");}
 bool release(Slot& s,bool proof){
  if(!s.lease)return true;
  if(!common_->give_back(s.lease,owner_id_,proof))return false;
  if(s.spec.location==Location::device)stat_.allocated_device-=s.spec.bytes;
  else stat_.allocated_pinned-=s.spec.bytes;
  s.lease={};return true;
 }
public:
 NumericBacking(CudaDriver& api,const ResourceProfile& p,std::span<const BackingSlotSpec> specs,uint64_t control_bytes,uint64_t scratch,BoundedBackingPool* common,uint64_t id):common_(common),owner_id_(id){
  auto checked=std::make_unique<CudaBackingSlots>(api,p,specs,control_bytes,scratch);
  if(!common_){legacy_=std::move(checked);return;}
  need(owner_id_&&specs.size()==7&&specs[4].location==Location::device,"pooled numeric slot layout");
  stat_=checked->stats();need(checked->close(true,false),"numeric slot admission");
  for(auto s:specs)slots_.push_back({s,{},{},false});
 }
 BackingSlotView acquire(size_t i,DataVersion id,uint64_t bytes){
  if(legacy_)return legacy_->acquire(i,id,bytes);
  owned();auto& s=slots_.at(i);
  need(id.session&&id.object&&id.version&&!s.live&&bytes&&bytes<=s.spec.bytes,"pooled slot scope");
  if(s.last.session)need(id.session==s.last.session&&id.object==s.last.object&&id.version>s.last.version,"pooled slot stale version");
  if(!s.lease){
   const auto space=s.spec.location==Location::device?PoolSpace::device:PoolSpace::pinned;
   s.lease=common_->borrow(space,s.spec.bytes,owner_id_);
   if(s.lease.reused)++stat_.reuses;else ++stat_.allocations;
   if(space==PoolSpace::device){stat_.allocated_device+=s.spec.bytes;stat_.peak_device=std::max(stat_.peak_device,stat_.allocated_device);}
   else{stat_.allocated_pinned+=s.spec.bytes;stat_.peak_pinned=std::max(stat_.peak_pinned,stat_.allocated_pinned);}
  }else ++stat_.reuses;
  s.last=id;s.live=true;++stat_.leases;
  if(s.spec.location==Location::device)return {nullptr,s.lease.handle};
  return {reinterpret_cast<void*>(static_cast<std::uintptr_t>(s.lease.handle)),0};
 }
 void retire(size_t i,DataVersion id){
  if(legacy_){legacy_->retire(i,id);return;}
  owned();auto& s=slots_.at(i);need(s.live&&s.last==id,"pooled slot retirement");
  s.live=false;++stat_.retirements;
  if(i!=4)need(release(s,true),"pooled slot return");
 }
 bool idle()const noexcept{
  if(legacy_)return legacy_->idle();
  for(auto& s:slots_)if(s.live)return false;
  return true;
 }
 // Caller proves the stream is quiescent and forces the next pool upload.
 void reset_phase(){
  if(legacy_)return;
  owned();need(idle(),"pooled phase live");
  for(auto& s:slots_)need(release(s,true),"pooled phase return");
 }
 bool close(bool quiescent,bool aborting)noexcept{
  if(legacy_)return legacy_->close(quiescent,aborting);
  if(owner_!=std::this_thread::get_id())return false;
  if(stat_.closed)return !stat_.quarantined;
  bool ok=quiescent&&(aborting||idle());
  try{for(auto& s:slots_){ok=release(s,quiescent)&&ok;s.live=false;}}catch(...){ok=false;}
  stat_.closed=true;stat_.quarantined=!ok;return ok;
 }
 BackingSlotStats stats()const noexcept{return legacy_?legacy_->stats():stat_;}
};
struct Done:CompletionEvent{explicit Done(const Operation& o):CompletionEvent(o){}EventStatus poll()override{return EventStatus::complete;}bool quiesce()noexcept override{return true;}};
}
struct ResidentNumericContext::Impl {
 CudaDriver api;
 std::thread::id owner=std::this_thread::get_id();
 mutable std::mutex mutex;
 void* ctx{};
 int(*push)(void*){};
 int(*pop)(void**){};
 unsigned limit{},live{},peak{};
 uint64_t next_owner=1;
 std::unique_ptr<BoundedBackingPool> pool;
 std::string asset_path;
 void* asset_module{};
 uint64_t asset_device{},asset_table{},asset_basis{},asset_norm{};
 ResidentAssetStats assets;
 const bool async_stages,resident_input,compact_return;
 const ResolvedFusionTuning tuning;
 std::unique_ptr<BatchRendezvous<FusedNumericKind,FusedRequest>> fusion;
 FusedNumericFunctions fused_fn{};
 FusedNumericWire fused_wire{};
 struct GroupSlot {FusedNumericWire wire;void* stream{};void* event{};};
 std::vector<GroupSlot> group_slots;
 std::unique_ptr<NumericEventQueue> event_queue;
 int(*group_sync)(void*){};
 uint64_t fused_local{};
 bool poisoned{},closed{},close_ok=true;
 Impl(unsigned lanes,uint64_t hb,uint64_t db,uint64_t pb,bool pooled,const char* asset_cubin,bool async_mode,bool fused_mode,bool event_mode,bool resident_mode,FusionTuning requested,bool compact):limit(lanes),async_stages(async_mode),resident_input(resident_mode),compact_return(compact),tuning(resolve_fusion_tuning(lanes,fused_mode,event_mode,requested)){
  need(native_qindex()==208||(compact&&event_mode&&fused_mode),"extended Q resident coverage");
  need(lanes&&lanes<=16&&lanes<=hb/host_cap&&lanes<=db/device_cap&&lanes<=pb/pinned_cap,"shared numeric admission");
  need(!asset_cubin||(pooled&&*asset_cubin),"shared asset admission");
  need(!async_stages||asset_cubin,"async requires shared assets");
  need(!fused_mode||async_stages,"fusion requires async shared assets");
  need(!event_mode||fused_mode,"event groups require fusion");
  need(!resident_input||event_mode,"resident ingress requires event groups");
  need(!compact_return||(event_mode&&!resident_input),"compact return admission");
  api.bind(push,"cuCtxPushCurrent_v2");api.bind(pop,"cuCtxPopCurrent_v2");
  check(api.init(0),"shared init");int dev=0;check(api.dev(&dev,0),"shared device");
  check(api.ctx_create(&ctx,0,dev),"shared context");
  try{
   using MemInfo=int(*)(size_t*,size_t*);MemInfo meminfo{};api.bind(meminfo,"cuMemGetInfo_v2");
   size_t available=0,total=0;check(meminfo(&available,&total),"shared memory");
   need(total>=available&&available>=uint64_t(lanes)*device_cap+1024*mib,"shared headroom");
   if(asset_cubin){
    int major=0,minor=0;check(api.attr(&major,75,dev),"shared asset architecture");check(api.attr(&minor,76,dev),"shared asset architecture");
    need(major==7&&minor==0,"shared asset SM70 hardware");
    asset_path=asset_cubin;
    auto bytes=load_cubin(asset_cubin);check(api.load(&asset_module,bytes.data()),"shared asset module");++assets.module_loads;
    auto tables=native_numeric_tables();auto packed=pack_numeric_tables(tables.levels,tables.bases,tables.norms,!native_gpu_intra());
    need(!packed.bytes.empty()&&packed.bytes.size()<=asset_cap,"shared table admission");
    check(api.alloc(&asset_device,packed.bytes.size()),"shared table allocation");
    check(api.upload(asset_device,packed.bytes.data(),packed.bytes.size()),"shared table upload");
    // Synchronous upload is followed by actual context proof before any lane attaches.
    check(api.ctx_sync(),"shared asset ready");
    asset_table=packed.table;asset_basis=packed.basis;asset_norm=packed.norm;
    ++assets.table_uploads;assets.table_bytes=packed.bytes.size();
   }
   if(fused_mode){
    const unsigned max_regions=tuning.jobs*cap;
    if(!event_mode)fusion=std::make_unique<BatchRendezvous<FusedNumericKind,FusedRequest>>(tuning.jobs,max_regions,std::chrono::microseconds(tuning.wait_us));
    auto function=[&](const char* name,int threads){
     void* fn{};check(api.function(&fn,asset_module,name),"fused function");
     int local=0,shared_bytes=0,maximum=0;check(api.fn_attr(&local,3,fn),"fused local");check(api.fn_attr(&shared_bytes,1,fn),"fused shared");check(api.fn_attr(&maximum,0,fn),"fused threads");
     need(local>=0&&shared_bytes>=0&&shared_bytes<=49152&&maximum>=threads,"fused resource");
     fused_local=std::max(fused_local,uint64_t(local)*128*cap);return fn;
    };
    fused_fn={function("fused_intra_anchor_analysis_sm70",128),function("fused_prepare_regions_sm70",128),function("fused_prepare_regions_parallel_sm70",128),function(native_qindex()==208?"fused_chain_inverse":"fused_chain_inverse_q",64),function("fused_chain_publish",128),function(compact_return?"fused_chain_rd_pack_compact":"fused_chain_rd_pack",128)};
    const uint64_t jb=tuning.jobs*sizeof(FusedNumericJob),bb=max_regions*sizeof(FusedNumericBlock);
    const unsigned groups=tuning.depth;
    need(groups*(jb+bb)<=fused_reserve,"fusion wire budget");
    auto make_wire=[&](FusedNumericWire& wire){
     wire.job_capacity=jb;wire.block_capacity=bb;
     check(api.alloc(&wire.device_jobs,jb),"fused device jobs");check(api.alloc(&wire.device_blocks,bb),"fused device blocks");
     void* hp{};check(api.pin(&hp,jb,0),"fused pinned jobs");wire.pinned_jobs={static_cast<FusedNumericJob*>(hp),tuning.jobs};
     hp=nullptr;check(api.pin(&hp,bb,0),"fused pinned blocks");wire.pinned_blocks={static_cast<FusedNumericBlock*>(hp),max_regions};
    };
    if(event_mode){
     api.bind(group_sync,"cuStreamSynchronize");group_slots.resize(groups);
     for(auto& slot:group_slots){make_wire(slot.wire);check(api.stream_create(&slot.stream,1),"group stream");check(api.event_create(&slot.event,2),"group event");}
     event_queue=std::make_unique<NumericEventQueue>(groups,tuning.jobs,max_regions,lanes,std::chrono::microseconds(tuning.wait_us),
      [this](size_t i,const FusedNumericKind& k,std::span<const FusedRequest> r){return launch_group(i,k,r);},
      [this](size_t i){const auto rc=api.query(group_slots.at(i).event);return rc==0?BatchPoll::complete:rc==600?BatchPoll::pending:BatchPoll::failed;},
      [this](size_t i){return group_sync(group_slots.at(i).stream)==0;});
    }else make_wire(fused_wire);
   }
   if(pooled)pool=std::make_unique<BoundedBackingPool>(uint64_t(lanes)*device_cap-assets.table_bytes-(fused_mode?fused_reserve:0),uint64_t(lanes)*pinned_cap-(fused_mode?fused_reserve:0),lanes*(resident_input?9:7),
    [this](PoolSpace s,uint64_t n)->uint64_t{
     if(s==PoolSpace::device){uint64_t d=0;check(api.alloc(&d,n),"shared device allocate");return d;}
     void* p{};check(api.pin(&p,n,0),"shared pinned allocate");return reinterpret_cast<std::uintptr_t>(p);
    },[this](PoolSpace s,uint64_t value){
     return s==PoolSpace::device?api.free(value)==0:api.unpin(reinterpret_cast<void*>(static_cast<std::uintptr_t>(value)))==0;
    });
   void* popped{};check(pop(&popped),"shared detach owner");need(popped==ctx,"shared owner identity");
  }catch(...){free_group_slots();free_fused_wire(fused_wire);if(asset_device)api.free(asset_device);if(asset_module)api.unload(asset_module);api.ctx_destroy(ctx);ctx=nullptr;throw;}
 }
 bool free_fused_wire(FusedNumericWire& fused_wire)noexcept{
  bool ok=true;
  if(fused_wire.device_jobs){ok=(api.free(fused_wire.device_jobs)==0)&&ok;fused_wire.device_jobs=0;}
  if(fused_wire.device_blocks){ok=(api.free(fused_wire.device_blocks)==0)&&ok;fused_wire.device_blocks=0;}
  if(fused_wire.pinned_jobs.data()){ok=(api.unpin(fused_wire.pinned_jobs.data())==0)&&ok;fused_wire.pinned_jobs={};}
  if(fused_wire.pinned_blocks.data()){ok=(api.unpin(fused_wire.pinned_blocks.data())==0)&&ok;fused_wire.pinned_blocks={};}
  return ok;
 }
 bool free_group_slots()noexcept{
  bool ok=true;
  for(auto& slot:group_slots){
   if(slot.event){ok=(api.event_destroy(slot.event)==0)&&ok;slot.event=nullptr;}
   if(slot.stream){ok=(api.stream_destroy(slot.stream)==0)&&ok;slot.stream=nullptr;}
   ok=free_fused_wire(slot.wire)&&ok;
  }
  return ok;
 }
 EventBatchLaunch launch_group(size_t i,FusedNumericKind kind,std::span<const FusedRequest> requests){
  auto& slot=group_slots.at(i);
  std::vector<FusedNumericJob> jobs;jobs.reserve(requests.size());bool fault=false;
  for(const auto& r:requests){jobs.push_back(r.job);fault=fault||r.fault;}
  const FusedNumericTables tables{asset_device+asset_table,asset_device+asset_basis,asset_device+asset_norm};
  const auto receipt=enqueue_fused_numeric(api,kind,jobs,fused_fn,tables,slot.wire,slot.stream,slot.event,limit*cap,compact_return,native_qindex());
  if(fault)throw std::runtime_error("injected event group submission");
  return {receipt.kernel_launches,receipt.descriptor_bytes};
 }
 BatchOutcome execute_fused(FusedNumericKind kind,std::span<const FusedRequest> requests,void* stream,void* event,int(*sync_stream)(void*)){
  // Called on an attached leader thread; no buffer is owned by the rendezvous.
  if(failed())return {false,true,0,0};
  FusedNumericSubmission receipt{};
  try{
   std::vector<FusedNumericJob> jobs;jobs.reserve(requests.size());bool fault=false;
   for(const auto& r:requests){jobs.push_back(r.job);fault=fault||r.fault;}
   const FusedNumericTables tables{asset_device+asset_table,asset_device+asset_basis,asset_device+asset_norm};
   receipt=enqueue_fused_numeric(api,kind,jobs,fused_fn,tables,fused_wire,stream,event,limit*cap);
   check(sync_stream(stream),"fused stream proof");check(api.query(event),"fused terminal event");
   if(fault||failed())return {false,true,receipt.kernel_launches,receipt.descriptor_bytes};
   return {true,true,receipt.kernel_launches,receipt.descriptor_bytes};
  }catch(...){return {false,sync_stream(stream)==0,receipt.kernel_launches,receipt.descriptor_bytes};}
 }
 ~Impl(){close();}
 void* attach(uint64_t& id){
  std::lock_guard lock(mutex);need(!closed&&!poisoned&&live<limit,"shared lane unavailable");
  need(next_owner!=UINT64_MAX,"shared owner generation");
  check(push(ctx),"shared attach");id=next_owner++;++live;peak=std::max(peak,live);return ctx;
 }
 bool detach(bool fault)noexcept{
  std::lock_guard lock(mutex);
  void* popped{};bool ok=live&&pop(&popped)==0&&popped==ctx;
  if(live)--live;
  poisoned=poisoned||fault||!ok;return ok;
 }
 bool failed()const noexcept{std::lock_guard lock(mutex);return poisoned;}
 void fail()noexcept{std::lock_guard lock(mutex);poisoned=true;}
 unsigned peak_lanes()const noexcept{std::lock_guard lock(mutex);return peak;}
 bool close()noexcept{
  std::lock_guard lock(mutex);
  if(closed)return close_ok;
  if(owner!=std::this_thread::get_id()||live)return false;
  bool ok=true;
  if(ctx&&pool){
   // All lane owners have detached. Reclaim only after context-wide proof.
   if(api.init(0)!=0||push(ctx)!=0)ok=false;
   else{
    bool queue_ok=true;
    if(event_queue)try{queue_ok=event_queue->close();}catch(...){queue_ok=false;}
    const bool q=api.ctx_sync()==0;
    try{ok=pool->close(q)&&q&&queue_ok;}catch(...){ok=false;}
    if(q){
     ok=free_group_slots()&&ok;
     ok=free_fused_wire(fused_wire)&&ok;
     if(asset_device){if(api.free(asset_device)==0){asset_device=0;++assets.table_frees;}else ok=false;}
     if(asset_module){if(api.unload(asset_module)==0){asset_module=nullptr;++assets.module_unloads;}else ok=false;}
    }
    void* popped{};ok=pop(&popped)==0&&popped==ctx&&ok;
   }
  }
  close_ok=(!ctx||api.ctx_destroy(ctx)==0)&&ok;ctx=nullptr;closed=true;
  poisoned=poisoned||!close_ok;return close_ok;
 }
};
ResidentNumericContext::ResidentNumericContext(unsigned n,uint64_t h,uint64_t d,uint64_t p,bool pooled,const char* asset_cubin,bool async_mode,bool fused_mode,bool event_mode,bool resident_mode,FusionTuning tuning,bool compact):impl_(std::make_unique<Impl>(n,h,d,p,pooled,asset_cubin,async_mode,fused_mode,event_mode,resident_mode,tuning,compact)){}
ResidentNumericContext::~ResidentNumericContext()=default;
unsigned ResidentNumericContext::peak_lanes()const noexcept{return impl_->peak_lanes();}
bool ResidentNumericContext::pooled()const noexcept{return bool(impl_->pool);}
bool ResidentNumericContext::async_stages()const noexcept{return impl_->async_stages;}
bool ResidentNumericContext::fused()const noexcept{return bool(impl_->fusion)||bool(impl_->event_queue);}
bool ResidentNumericContext::resident_input()const noexcept{return impl_->resident_input;}
bool ResidentNumericContext::event_fused()const noexcept{return bool(impl_->event_queue);}
EventBatchStats ResidentNumericContext::event_fused_stats()const{return impl_->event_queue?impl_->event_queue->stats():EventBatchStats{};}
RendezvousStats ResidentNumericContext::fused_stats()const{return impl_->fusion?impl_->fusion->stats():RendezvousStats{};}
bool ResidentNumericContext::shared_assets()const noexcept{return !impl_->asset_path.empty();}
ResidentAssetStats ResidentNumericContext::asset_stats()const{std::lock_guard lock(impl_->mutex);return impl_->assets;}
BackingPoolStats ResidentNumericContext::pool_stats()const{return impl_->pool?impl_->pool->stats():BackingPoolStats{};}
bool ResidentNumericContext::failed()const noexcept{return impl_->failed();}
bool ResidentNumericContext::close()noexcept{return impl_->close();}
struct ResidentNumericSession::Impl {
 CudaDriver api;HostSnapshot host;ResourceProfile profile;
 std::shared_ptr<ResidentNumericContext> shared;
 int(*stream_sync)(void*){};
 std::thread::id owner=std::this_thread::get_id();
 void *ctx{},*module{},*stream{},*event{},*prepare_fn{},*intra_prepare_fn{},*inter_prepare_fn{},*inverse_fn{},*publish_fn{},*pack_fn{};
 std::unique_ptr<NumericBacking> backing;
 uint64_t shared_owner{};
 bool borrowed_assets{},async_mode{},early_input{},unproven_group{};
 PoolLease ingress_device{},ingress_host{};
 ResidentIngressState ingress_state;
 size_t ingress_extent{};
 std::array<void*,4> extra_streams{},extra_events{};
 std::vector<uint8_t> pool;
 std::array<unsigned,3> base{},stride{},rows{};
 uint64_t frame_bytes{},table_offset{},basis_offset{},norm_offset{};
 ResidentNumericStrategy strategy;
 Id operation;
 bool intra;
 int cpu{},sms{},warp{},threads{};uint64_t local_bound{},next=1;
 bool ready{},closed{},poisoned{},close_ok=true,active{};
 ResidentNumericStats stat;
 uint64_t sealed_gops{};
 Impl(const char* path,const HostSnapshot& h,const ResourceProfile& p,ResidentNumericStrategy selected,std::shared_ptr<ResidentNumericContext> common):host(h),profile(p),shared(std::move(common)),strategy(selected),operation(selected==ResidentNumericStrategy::reference?sid:selected==ResidentNumericStrategy::intra_anchor_analysis?7326:7325),intra(selected==ResidentNumericStrategy::intra_anchor_analysis){
  need(strategy==ResidentNumericStrategy::reference||strategy==ResidentNumericStrategy::sm70_parallel_projection||intra,"numeric strategy");
  need(native_gpu_intra()||(shared&&!intra&&strategy==ResidentNumericStrategy::reference),"explicit inter-only Q provider");
  need(profile.cpu_ids.size()==1&&profile.admitted[Resource::host_bytes]==host_cap&&!profile.gpu_admitted,"native numeric host authority");
  cpu=profile.cpu_ids.front();need(sched_getcpu()==cpu,"numeric affinity");
  profile.gpu_admitted=true;profile.admitted[Resource::device_bytes]=device_cap;
  profile.admitted[Resource::scratch_bytes]=32*mib;profile.admitted[Resource::pinned_bytes]=pinned_cap;
  try{
   borrowed_assets=shared&&shared->shared_assets();async_mode=shared&&shared->async_stages();early_input=shared&&shared->resident_input();
   need(!early_input||intra,"resident ingress initial strategy");
   if(borrowed_assets)need(shared->impl_->asset_path==path,"shared cubin identity");
   std::vector<char> bytes;if(!borrowed_assets)bytes=load_cubin(path);
   check(api.init(0),"init");int dev=0,major=0,minor=0;check(api.dev(&dev,0),"device");
   for(auto x:{std::pair{75,&major},std::pair{76,&minor},std::pair{16,&sms},std::pair{10,&warp},std::pair{1,&threads}})check(api.attr(x.second,x.first,dev),"hardware");
   need(major==7&&minor==0&&sms>0&&warp==32&&threads>=128,"SM70 hardware");
   if(async_mode){int engines=0;check(api.attr(&engines,40,dev),"async engine count");need(engines>0&&profile.admitted[Resource::task_slots]>=4&&profile.admitted[Resource::event_slots]>=4,"async stage admission");}
   if(shared){api.bind(stream_sync,"cuStreamSynchronize");ctx=shared->impl_->attach(shared_owner);}
   else check(api.ctx_create(&ctx,0,dev),"context");
   using MemInfo=int(*)(size_t*,size_t*);MemInfo meminfo{};api.bind(meminfo,"cuMemGetInfo_v2");
   size_t available=0,total=0;check(meminfo(&available,&total),"device memory admission");
   need(total>=available&&available>=device_cap+1024*mib,"numeric device headroom");
   if(borrowed_assets){module=shared->impl_->asset_module;need(module&&shared->impl_->asset_device,"shared assets ready");}
   else check(api.load(&module,bytes.data()),"module");
   std::vector<std::pair<void**,const char*>> functions{{&prepare_fn,intra?"intra_anchor_analysis_sm70":strategy==ResidentNumericStrategy::reference?"prepare_regions_sm70":"prepare_regions_parallel_sm70"}};
   if(intra)functions.push_back({&inter_prepare_fn,"prepare_regions_sm70"});
   functions.push_back({&inverse_fn,"chain_inverse"});functions.push_back({&publish_fn,"chain_publish"});functions.push_back({&pack_fn,"chain_rd_pack"});
   for(auto x:functions){
    check(api.function(x.first,module,x.second),"chain function");
    int local=0,shared=0,maxthreads=0;check(api.fn_attr(&local,3,*x.first),"local");check(api.fn_attr(&shared,1,*x.first),"shared");check(api.fn_attr(&maxthreads,0,*x.first),"threads");
    need(local>=0&&shared>=0&&shared<=49152&&maxthreads>=(x.first==&inverse_fn?64:128),"chain resource");
    local_bound=std::max(local_bound,uint64_t(local)*128*cap);
   }
   if(shared&&shared->fused())local_bound=std::max(local_bound,shared->impl_->fused_local);
   if(intra)intra_prepare_fn=prepare_fn;
   else if(!native_gpu_intra())inter_prepare_fn=prepare_fn;
   check(api.stream_create(&stream,1),"stream");check(api.event_create(&event,2),"event");
   if(async_mode)for(unsigned i:{0u,1u,3u}){check(api.stream_create(&extra_streams[i],1),"stage stream");check(api.event_create(&extra_events[i],2),"stage event");}
   // Reserve whole ingress allocations independently of transient slots.
   // Dummy frame slots preserve existing indices; no leases are taken on them.
   const auto frame_capacity=early_input?1:borrowed_assets?2*plane_cap:pool_cap;
   const auto result_capacity=shared&&shared->impl_->compact_return?uint64_t(cap)*(116+2*4096):output_cap;
   std::array<BackingSlotSpec,7> slots{{{Location::pinned,input_cap},{Location::pinned,result_capacity},{Location::device,input_cap},{Location::device,result_capacity},{Location::device,frame_capacity},{Location::pinned,frame_capacity},{Location::device,scratch_cap}}};
   auto backing_profile=profile;
   if(early_input){
    backing_profile.admitted[Resource::device_bytes]-=3*plane_cap;
    backing_profile.admitted[Resource::pinned_bytes]-=2*plane_cap;
    backing_profile.admitted[Resource::host_bytes]-=2*plane_cap;
   }
   backing=std::make_unique<NumericBacking>(api,backing_profile,slots,control,local_bound+(borrowed_assets?shared->impl_->assets.table_bytes:0)+(shared&&shared->fused()?fused_reserve:0),shared?shared->impl_->pool.get():nullptr,shared_owner);
   if(early_input){
    auto& p=*shared->impl_->pool;
    ingress_device=p.borrow(PoolSpace::device,3*plane_cap,shared_owner);
    ingress_host=p.borrow(PoolSpace::pinned,2*plane_cap,shared_owner);
   }
  }catch(...){poisoned=true;close();throw;}
 }
 ~Impl(){close();}
 void* stage_stream(AsyncStage stage)const noexcept{return async_mode&&stage!=AsyncStage::compute?extra_streams[unsigned(stage)]:stream;}
 void* stage_event(AsyncStage stage)const noexcept{return async_mode&&stage!=AsyncStage::compute?extra_events[unsigned(stage)]:event;}
 bool sync()noexcept{
  if(!ctx||owner!=std::this_thread::get_id())return false;
  if(!shared)return api.ctx_sync()==0;
  bool ok=!stream||stream_sync(stream)==0;
  for(auto p:extra_streams)if(p)ok=(stream_sync(p)==0)&&ok;
  // Local stream drain alone cannot certify another worker fused kernel.
  if(unproven_group||(shared->fused()&&(shared->fused_stats().unsafe||shared->event_fused_stats().unsafe)))ok=false;
  return ok;
 }
 bool close()noexcept{
  if(closed)return close_ok;
  if(owner!=std::this_thread::get_id())return false;
  if(shared&&poisoned)shared->impl_->fail();
  bool ok=!ctx||sync();
  const bool quiescent=ok;
  if(backing){ok=backing->close(quiescent,poisoned)&&ok;auto b=backing->stats();stat.device_peak=b.peak_device+ingress_device.bytes;stat.pinned_peak=b.peak_pinned+ingress_host.bytes;}
  if(early_input&&shared){try{auto& p=*shared->impl_->pool;if(ingress_device){ok=p.give_back(ingress_device,shared_owner,quiescent)&&ok;ingress_device={};}if(ingress_host){ok=p.give_back(ingress_host,shared_owner,quiescent)&&ok;ingress_host={};}}catch(...){ok=false;}}
  for(auto& e:extra_events)if(e){ok=api.event_destroy(e)==0&&ok;e=nullptr;}
  for(auto& p:extra_streams)if(p){ok=api.stream_destroy(p)==0&&ok;p=nullptr;}
  if(event){ok=api.event_destroy(event)==0&&ok;event=nullptr;}
  if(stream){ok=api.stream_destroy(stream)==0&&ok;stream=nullptr;}
  if(module){if(!borrowed_assets)ok=api.unload(module)==0&&ok;module=nullptr;}
  if(ctx){if(shared)ok=shared->impl_->detach(poisoned||!ok)&&ok;else ok=api.ctx_destroy(ctx)==0&&ok;ctx=nullptr;}
  closed=true;close_ok=ok;if(!ok)poisoned=true;return ok;
 }
 uint8_t* ingress_pinned()const{return reinterpret_cast<uint8_t*>(static_cast<std::uintptr_t>(ingress_host.handle));}
 uint64_t resident_pool_address()const{
  need(early_input&&ingress_device&&ingress_extent==frame_bytes&&
       (intra?ingress_state.intra_ready():ingress_state.inter_ready()),"resident pool identity");
  return ingress_device.handle+(intra?0:ingress_extent);
 }
 void preload(unsigned w,unsigned h,std::span<const uint8_t> i,std::span<const uint8_t> p){
  need(early_input&&intra&&!closed&&!poisoned&&!shared->failed()&&!active&&!ready&&pool.empty()&&owner==std::this_thread::get_id()&&ingress_device&&ingress_host,"resident preload scope");
  try{
   ingress_state.begin();ingress_extent=resident_frame_extent(w,h);
   auto* host_data=ingress_pinned();
   pack_resident_frame(w,h,i,{host_data,ingress_extent});
   pack_resident_frame(w,h,p,{host_data+ingress_extent,ingress_extent});
   const auto stream=stage_stream(AsyncStage::frame),event=stage_event(AsyncStage::frame);
   check(api.h2d(ingress_device.handle,host_data,2*ingress_extent,stream),"resident source pair H2D");
   check(api.record(event,stream),"resident source event");
   stat.early_h2d+=2*ingress_extent;++stat.early_uploads;
  }catch(...){poisoned=true;close();throw;}
 }
 void admit_resident_pool(){
  need(early_input&&ingress_extent==frame_bytes,"resident bind extent");
  const auto stream=stage_stream(AsyncStage::frame),event=stage_event(AsyncStage::frame);
  auto* host_data=ingress_pinned();
  if(intra){
   check(stream_sync(stream),"resident source proof");check(api.query(event),"resident source event query");
   ingress_state.prove_intra(true,{host_data,frame_bytes},pool);
  }else{
   need(pool.size()==2*frame_bytes&&ingress_state.intra_ready(),"resident inter binding");
   // Only the reconstructed reference supplied by the codec binding is used.
   // The I source staging bytes may now be overwritten, not the P source.
   auto declared=std::span<const uint8_t>(pool);
   need(std::equal(host_data+frame_bytes,host_data+2*frame_bytes,declared.begin()),"resident P source identity");
   std::memcpy(host_data,declared.data()+frame_bytes,frame_bytes);
   check(api.h2d(ingress_device.handle+2*frame_bytes,host_data,frame_bytes,stream),"resident normative reference H2D");
   check(api.record(event,stream),"resident reference event");
   check(stream_sync(stream),"resident reference proof");check(api.query(event),"resident reference event query");
   ingress_state.prove_inter(true,{host_data+frame_bytes,frame_bytes},declared.first(frame_bytes));
   stat.early_h2d+=frame_bytes;++stat.early_uploads;
  }
  ready=true;
 }
 void bind(unsigned w,unsigned h,std::span<const CodecBinding> bindings){
  need(!closed&&!poisoned&&(!shared||!shared->failed())&&!active&&pool.empty()&&owner==std::this_thread::get_id(),"numeric bind scope");
  need((w==640&&h==384)||(w==1920&&h==1080),"numeric geometry");
  const auto padded=(h+63)/64*64;
  for(unsigned k=0;k<(intra?1u:2u);++k)for(unsigned p=0;p<3;++p){
   auto role=CodecBuffer(unsigned(k?CodecBuffer::reference_y:CodecBuffer::source_y)+p);
   auto it=std::find_if(bindings.begin(),bindings.end(),[&](const auto& b){return b.role==role;});
   unsigned st=p?w/2:w,rr=p?padded/2:padded;
   need(it!=bindings.end()&&!it->writer&&it->input.size()==uint64_t(st)*rr&&it->bytes==it->input.size(),"numeric plane extent");
   if(!k){base[p]=pool.size();stride[p]=st;rows[p]=rr;}
   else need(pool.size()==frame_bytes+base[p],"reference plane identity");
   pool.insert(pool.end(),it->input.begin(),it->input.end());if(!k&&p==2)frame_bytes=pool.size();
  }
  if(borrowed_assets){need(pool.size()<=2*plane_cap,"shared frame pool cap");if(early_input)admit_resident_pool();return;}
  auto tables=native_numeric_tables();
  need(tables.levels.size()==3*4095&&tables.bases.size()==15*(256+1024+4096)&&tables.norms.size()==45,"numeric static tables");
  if(intra){for(unsigned sh=0;sh<3;++sh){const auto* t=tables.levels.data()+sh*4095;need(t[0]>1&&t[0]<=2047&&t[1]<=-255&&t[1+2*(t[0]-1)]>=255,"intra level coverage");for(int j=1;j<t[0];++j)need(t[1+2*j]>t[1+2*(j-1)]&&t[1+2*j]-t[1+2*(j-1)]<=int(4>>sh),"intra level gap");}}
  auto append=[&](const auto& x){while(pool.size()%8)pool.push_back(0);auto off=pool.size();auto* a=reinterpret_cast<const uint8_t*>(x.data());pool.insert(pool.end(),a,a+x.size()*sizeof(x[0]));return off;};
  table_offset=append(tables.levels);basis_offset=append(tables.bases);norm_offset=append(tables.norms);
  need(pool.size()<=pool_cap,"numeric pool cap");
 }
 // All generated batches have terminal reader proof. Retain only the
 // allocated slot-4 backing, never its old contents or replica authority.
 void advance_compact_frame(){
  need(shared&&shared->impl_->compact_return&&!early_input&&borrowed_assets&&!closed&&!poisoned&&!shared->failed()&&!active&&ready&&stat.batches&&owner==std::this_thread::get_id()&&sched_getcpu()==cpu&&backing->idle()&&inter_prepare_fn,"compact frame advance scope");
  try{
   need(sync(),"compact frame quiescence");
   pool.clear();frame_bytes=table_offset=basis_offset=norm_offset=0;
   base={};stride={};rows={};ready=false;stat={};
   intra=false;strategy=ResidentNumericStrategy::reference;operation=sid;prepare_fn=inter_prepare_fn;
  }catch(...){poisoned=true;close();throw;}
 }
 ResidentNumericStats begin_inter(unsigned w,unsigned h,std::span<const CodecBinding> bindings){
  need(intra&&!closed&&!poisoned&&(!shared||!shared->failed())&&!active&&ready&&owner==std::this_thread::get_id()&&backing->idle()&&inter_prepare_fn,"intra to inter transition");
  try{
   need(sync(),"intra transition quiescence");auto completed=stat;auto bs=backing->stats();completed.device_peak=bs.peak_device+ingress_device.bytes;completed.pinned_peak=bs.peak_pinned+ingress_host.bytes;
   // All I leases are retired. New immutable P pool has a new version
   // and must upload; never reuse I content as a P reference implicitly.
   backing->reset_phase();
   pool.clear();frame_bytes=table_offset=basis_offset=norm_offset=0;
   ready=false;stat={};intra=false;strategy=ResidentNumericStrategy::reference;operation=sid;prepare_fn=inter_prepare_fn;
   bind(w,h,bindings);return completed;
  }catch(...){poisoned=true;close();throw;}
 }
 ResidentNumericStats seal_inter_for_next_gop(){
  need(shared&&!intra&&!closed&&!poisoned&&!shared->failed()&&!active&&ready&&owner==std::this_thread::get_id()&&sched_getcpu()==cpu&&backing->idle()&&intra_prepare_fn&&inter_prepare_fn&&stat.batches,"persistent GOP seal");
  try{
   need(sync(),"persistent GOP quiescence");
   if(early_input){ingress_state.seal(true);ingress_extent=0;}
   auto completed=stat;auto bs=backing->stats();completed.device_peak=bs.peak_device+ingress_device.bytes;completed.pinned_peak=bs.peak_pinned+ingress_host.bytes;
   // Preserve backing allocation and monotonic next version, not contents.
   // New I bindings must upload new source/table bytes; no prior P reference.
   backing->reset_phase();
   pool.clear();frame_bytes=table_offset=basis_offset=norm_offset=0;
   base={};stride={};rows={};ready=false;stat={};
   intra=true;strategy=ResidentNumericStrategy::intra_anchor_analysis;operation=7326;prepare_fn=intra_prepare_fn;
   ++sealed_gops;return completed;
  }catch(...){poisoned=true;close();throw;}
 }
 ResidentNumericLifecycle lifecycle()const noexcept{
  auto b=backing?backing->stats():BackingSlotStats{};
  return {b.allocations,b.reuses,sealed_gops};
 }
 struct Batch final:DevicePlanBackend{
  Impl& s;DataVersion in,out,pool_id,scratch_id,asset_id;std::vector<uint8_t> wire;size_t output_bytes;std::function<void(const uint8_t*)> consume;unsigned n;bool fault,upload;
  struct Buffer{uint64_t bytes;BackingSlotView v;};
  std::map<ReplicaKey,Buffer> live;BackingSlotView scratch{};
  AsyncStageGate gate;
  std::optional<NumericEventQueue::Ticket> group_ticket;
  bool stopped{},abort_ok=true;unsigned launches{},copies{},published{},retired{},peak_pending{};
  bool dual_upload{};
  uint64_t scratch_bytes()const{return s.intra?0:n*(4172+2*4104+2*16+116);}
  Batch(Impl& p,Id generation,std::vector<uint8_t> w,size_t bytes,unsigned count,bool inject,std::function<void(const uint8_t*)> reader):s(p),in{sid,1,generation},out{sid,2,generation},pool_id{sid,3,generation},scratch_id{sid,4,generation},asset_id{sid,5,1},wire(std::move(w)),output_bytes(bytes),consume(std::move(reader)),n(count),fault(inject),upload(!s.ready),gate(s.ready){}
  ~Batch()override{if(!stopped)abort();}
  bool cancel_group()noexcept{
   if(!group_ticket)return !s.unproven_group;
   bool q=false;try{q=s.shared->impl_->event_queue->cancel(*group_ticket);}catch(...){q=false;}
   s.unproven_group|=!q;group_ticket.reset();return q;
  }
  size_t slot(ReplicaKey k)const{return k.first==pool_id?(k.second==2?4:5):(k.second==1?0:2)+(k.first==out?1:0);}
  Credits prepare(const PlanRequest& req,const ExecutionPlan& plan)override{
   need(!stopped&&live.empty()&&req.profile.gpu_admitted&&req.data.size()==3+size_t(s.borrowed_assets)&&plan.epochs.size()==1,"numeric sealed plan");
   Credits actual{};
   for(auto& x:plan.retirements){ReplicaKey k{x.version,x.storage};
    if(k.first==asset_id){
     need(s.borrowed_assets&&k.second==2,"shared table replica");
     auto bytes=s.shared->impl_->assets.table_bytes;
     need(live.emplace(k,Buffer{bytes,{nullptr,s.shared->impl_->asset_device}}).second,"duplicate shared table replica");
     actual[Resource::device_bytes]+=bytes;continue;
    }
    need((k.first==in||k.first==out||k.first==pool_id)&&(k.second==1||k.second==2),"numeric replica");
    auto bytes=k.first==in?wire.size():k.first==out?output_bytes:s.pool.size();
    BackingSlotView v;
    if(s.early_input&&k.first==pool_id){need(!upload&&k.second==2,"resident frame replica");v={nullptr,s.resident_pool_address()};}
    else v=s.backing->acquire(slot(k),k.first,bytes);
    need(live.emplace(k,Buffer{bytes,v}).second,"duplicate numeric replica");
    if(k.second==1){actual[Resource::host_bytes]+=bytes;actual[Resource::pinned_bytes]+=bytes;}else actual[Resource::device_bytes]+=bytes;
   }
   need(actual==plan.resident&&live.size()==5+unsigned(upload)+unsigned(s.borrowed_assets),"numeric plan footprint");
   std::memcpy(live.at({in,1}).v.host,wire.data(),wire.size());
   if(upload)std::memcpy(live.at({pool_id,1}).v.host,s.pool.data(),s.pool.size());
   return actual;
  }
  AsyncStage classify(const PlanStep& step)const{
   if(step.kind==StepKind::compute&&step.device==2)return AsyncStage::compute;
   if(step.kind==StepKind::transfer&&step.device==3){
    if(step.from==1&&step.to==2&&step.version==in)return AsyncStage::descriptor;
    if(step.from==1&&step.to==2&&step.version==pool_id&&upload)return AsyncStage::frame;
    if(step.from==2&&step.to==1&&step.version==out)return AsyncStage::download;
   }
   throw std::logic_error("numeric stage route");
  }
  bool available(const PlanStep& step)const override{
   if(stopped||s.poisoned||gate.failed())return false;
   if(step.kind==StepKind::compute&&step.device==1)return gate.terminal()&&!published;
   return gate.ready(classify(step),!s.async_mode);
  }
  std::unique_ptr<CompletionEvent> submit(const PlanStep& step,const Operation& op,std::span<const DataAccess> a)override{
   need(available(step),"numeric provider busy");
   need(!s.shared||!s.shared->failed(),"shared numeric peer failure");
   if(step.kind==StepKind::compute&&step.device==1){
    need(step.implementation==7321&&a.size()==1&&a[0].data==out&&!a[0].write&&a[0].bytes==output_bytes&&launches==(s.intra?1u:4u)&&copies==2+unsigned(upload)&&!published,"numeric publication");
    need(bool(consume),"numeric output reader");consume(static_cast<const uint8_t*>(live.at({out,1}).v.host));++published;return std::make_unique<Done>(op);
   }
   const auto stage=classify(step);const auto stream=s.stage_stream(stage),event=s.stage_event(stage);
   need(stream&&event,"stage resources");
   return std::make_unique<CudaCompletion>(op,[&,step,stage,stream,event]{
    gate.begin(stage,!s.async_mode);peak_pending=std::max(peak_pending,unsigned(std::popcount(gate.pending())));dual_upload=dual_upload||gate.pending()==3;
    if(step.kind==StepKind::transfer){
     need(step.device==3,"numeric transfer device");auto src=live.at({step.version,step.from}),dst=live.at({step.version,step.to});
     need(src.bytes==step.bytes&&dst.bytes==step.bytes,"numeric transfer extent");
     if(step.from==1&&step.to==2&&(step.version==in||(upload&&step.version==pool_id)))check(s.api.h2d(dst.v.device,src.v.host,step.bytes,stream),"numeric H2D");
     else if(step.from==2&&step.to==1&&step.version==out)check(s.api.d2h(dst.v.host,src.v.device,step.bytes,stream),"numeric D2H");
     else throw std::runtime_error("numeric DMA direction");
     ++copies;
    }else{
     need(step.kind==StepKind::compute&&step.device==2&&step.implementation==s.operation&&!launches&&a.size()==3+size_t(s.borrowed_assets),"numeric chain route");
     auto has=[&](DataVersion id,uint64_t bytes,bool write){return std::count_if(a.begin(),a.end(),[&](const auto& x){return x.data==id&&!x.offset&&x.bytes==bytes&&x.write==write;})==1;};
     need(has(in,wire.size(),false)&&has(pool_id,s.pool.size(),false)&&has(out,output_bytes,true),"numeric chain accesses");
     if(s.borrowed_assets)need(has(asset_id,s.shared->impl_->assets.table_bytes,false),"shared table access");
     if(!s.intra)scratch=s.backing->acquire(6,scratch_id,scratch_bytes());
     auto p=live.at({pool_id,2}).v.device,src=p,ref=p+s.frame_bytes,table=p+s.table_offset,basis=p+s.basis_offset,norm=p+s.norm_offset;
     if(s.borrowed_assets){const auto a=live.at({asset_id,2}).v.device;table=a+s.shared->impl_->asset_table;basis=a+s.shared->impl_->asset_basis;norm=a+s.shared->impl_->asset_norm;}
     auto desc=live.at({in,2}).v.device,dst=live.at({out,2}).v.device;
     if(s.shared&&s.shared->fused()){
      FusedNumericJob job{};job.source=src;job.source_bytes=s.frame_bytes;job.regions=desc;job.output=dst;job.count=n;
      if(!s.intra&&s.shared->impl_->compact_return)job.reserved=output_bytes;
      const auto kind=s.intra?FusedNumericKind::intra:s.strategy==ResidentNumericStrategy::reference?FusedNumericKind::inter_reference:FusedNumericKind::inter_parallel;
      if(!s.intra){job.reference=ref;job.reference_bytes=s.frame_bytes;job.anchors=scratch.device;job.recon=job.anchors+uint64_t(n)*4172;job.meta=job.recon+uint64_t(n)*2*4104;job.summary=job.meta+uint64_t(n)*32;}
      auto& ctx=*s.shared->impl_;
      if(ctx.event_queue)group_ticket=ctx.event_queue->submit(kind,FusedRequest{job,fault},n);
      else{
       auto result=ctx.fusion->submit(kind,FusedRequest{job,fault},n,[&](FusedNumericKind k,std::span<const FusedRequest> r){return ctx.execute_fused(k,r,stream,event,s.stream_sync);});
       need(result.success&&result.quiescent,"fused group failed");
      }
      // Per-plan logical kernel count retained for legacy receipt; actual
      // physical launches are counted once in the context rendezvous.
      launches=s.intra?1:4;
     }else{
     check(s.api.memset(dst,0,output_bytes,stream),"clear intra publication");
     if(s.intra){void* args[]{&src,&desc,&basis,&norm,&dst,&n};check(s.api.launch(s.prepare_fn,n,1,1,128,1,1,0,stream,args,nullptr),"intra anchor analysis");++launches;if(fault)throw std::runtime_error("injected intra analysis launch");}
     else{
     auto anchors=scratch.device,recon=anchors+uint64_t(n)*4172,meta=recon+uint64_t(n)*2*4104,summary=meta+uint64_t(n)*32;
     void* p1[]{&src,&ref,&desc,&table,&basis,&norm,&anchors,&n};check(s.api.launch(s.prepare_fn,n,1,1,128,1,1,0,stream,p1,nullptr),"prepare");++launches;
     if(fault)throw std::runtime_error("injected resident numeric launch");
     void* p2[]{&src,&ref,&desc,&anchors,&recon,&meta,&n};check(s.api.launch(s.inverse_fn,2*n,1,1,64,1,1,0,stream,p2,nullptr),"inverse");++launches;
     void* p3[]{&src,&ref,&desc,&anchors,&meta,&summary,&n};check(s.api.launch(s.publish_fn,n,1,1,128,1,1,0,stream,p3,nullptr),"summary");++launches;
     void* p4[]{&ref,&desc,&anchors,&recon,&summary,&dst,&n};check(s.api.launch(s.pack_fn,n,1,1,128,1,1,0,stream,p4,nullptr),"RD-ready pack");++launches;
     }
     }
    }
    if(stage!=AsyncStage::compute||!group_ticket)check(s.api.record(event,stream),"numeric stage event");
   },[this,stage,event]{
    if(stage==AsyncStage::compute&&group_ticket){
     need(!s.shared->failed(),"event group peer failure");
     auto result=s.shared->impl_->event_queue->poll(*group_ticket);
     if(result==BatchPoll::pending)return false;
     need(result==BatchPoll::complete,"event group failed");group_ticket.reset();
    }else{const int rc=s.api.query(event);if(rc==600)return false;check(rc,"numeric stage event query");}
    gate.complete(stage);if(stage==AsyncStage::compute&&scratch.device){need(gate.can_retire(6),"scratch stage proof");s.backing->retire(6,scratch_id);scratch={};}return true;},[this]{gate.fail();s.poisoned=true;if(s.shared)s.shared->impl_->fail();const bool q=cancel_group();return s.sync()&&q;});
  }
  void retire(ReplicaKey k)override{need(gate.can_retire(k.first==asset_id?7:unsigned(slot(k))),"numeric stage reader still active");if(s.early_input&&k.first==pool_id)need(k.second==2&&live.contains(k),"resident input logical retirement");else if(k.first!=asset_id)s.backing->retire(slot(k),k.first);else need(s.borrowed_assets&&k.second==2&&live.contains(k),"shared table logical retirement");live.erase(k);++retired;}
  void finish()override{need(live.empty()&&gate.terminal()&&!scratch.device&&s.backing->idle()&&launches==(s.intra?1u:4u)&&copies==2+unsigned(upload)&&published==1&&retired==5+unsigned(upload)+unsigned(s.borrowed_assets),"numeric terminal");stopped=true;}
  bool abort()noexcept override{
   if(stopped)return abort_ok;
   gate.fail();s.poisoned=true;if(s.shared)s.shared->impl_->fail();
   // A provider abort may be reached without the per-operation callback.
   // Drain the cross-worker group before local backing can be reclaimed.
   const bool q=cancel_group();abort_ok=s.close()&&q;
   live.clear();stopped=true;return abort_ok;
  }
 };
 std::vector<NativeNumeric> execute(std::span<const InverseRegion> regions,bool fault,std::vector<IntraAnchorAnalysis>* analysis=nullptr){
  need(bool(analysis)==intra,"native numeric result mode");
  need(!closed&&!poisoned&&(!shared||!shared->failed())&&!active&&!pool.empty()&&owner==std::this_thread::get_id()&&sched_getcpu()==cpu&&!regions.empty()&&regions.size()<=(!intra&&shared&&shared->impl_->compact_return?cap:140),"actual native numeric scope");
  active=true;auto started=std::chrono::steady_clock::now();
  try{
   const bool compact=!intra&&shared&&shared->impl_->compact_return;
   unsigned n=regions.size();std::vector<Region> desc;std::vector<unsigned> offsets;unsigned ob=0;
   for(auto r:regions){need(r.plane<3&&(r.size==16||r.size==32||r.size==64),"numeric region shape");
    auto st=stride[r.plane],rr=rows[r.plane];need(r.size<=st&&r.size<=rr&&r.x<=st-r.size&&r.y<=rr-r.size,"numeric region bounds");
    desc.push_back({base[r.plane]+r.y*st+r.x,st,r.size,unsigned(desc.size())});offsets.push_back(ob);ob+=intra?intra_bytes:116+(compact?2:4)*r.size*r.size;
   }
   std::vector<uint8_t> wire(n*20);std::memcpy(wire.data(),desc.data(),n*16);std::memcpy(wire.data()+n*16,offsets.data(),n*4);
   std::vector<NativeNumeric> values;values.reserve(n);uint64_t candidates=0,eligible=0;
   auto decode=[&](const uint8_t* published_bytes){
   need(published_bytes!=nullptr,"numeric publication bytes");
   for(unsigned j=0;j<n;++j){
    if(intra){std::array<int,81> m{};std::memcpy(m.data(),published_bytes+offsets[j],intra_bytes);const auto d=desc[j];const int nn=int(d.n*d.n);
     need(m[0]==int(j)&&m[1]==0&&m[2]>=0&&m[2]<=nn*255&&m[3]>=0&&m[3]<=nn*65025&&m[4]>=0&&m[5]>0&&m[5]<=5&&m[4]+m[5]<=256,"intra analysis output");
     const int gap=d.n==16?4:d.n==32?2:1,lo=(std::max(0,2*m[2]-gap*nn)+2*nn-1)/(2*nn),hi=std::min(255,(2*m[2]+gap*nn)/(2*nn));
     need(m[4]==lo&&m[5]==hi-lo+1,"intra analysis coverage");
     IntraAnchorAnalysis z;z.sum=m[2];z.sum_squares=m[3];z.first=m[4];z.count=m[5];
     for(int p=0;p<5;++p)for(int a=0;a<15;++a){const int x=m[6+p*15+a];need(x>=-63&&x<=63&&(p<z.count||x==0),"intra AC output");z.ac[p][a]=x;}
     analysis->push_back(z);continue;
    }
    std::array<int,29> m{};auto* raw=published_bytes+offsets[j];std::memcpy(m.data(),raw,116);auto d=desc[j];unsigned nn=d.n*d.n;
    need(m[0]==int(j)&&m[1]==0&&m[2]>=-1023&&m[2]<=1023&&m[3]>=0&&m[3]<=int(nn*65025)&&m[19]>=0&&m[19]<=int(nn*65025)&&m[20]==int(m[2]!=0),"native numeric summary");
    NativeNumeric z;z.dc=m[2];z.anchor_sse=m[3];std::array<int,16> anchor{},full{},shortq{},zero{};anchor[0]=full[0]=m[2];
    for(unsigned a=1;a<16;++a){need(m[a+3]>=-63&&m[a+3]<=63,"native AC range");full[a]=m[a+3];}
    std::copy_n(full.begin(),5,shortq.begin());
    auto append=[&](auto q,unsigned lane,int err){
     std::vector<uint8_t> pixels(nn);
     uint64_t sse=0;
     if(compact&&(lane==0||lane==3)){
      static const auto levels=[]{
       auto t=native_numeric_tables();std::array<std::array<int,2047>,3> result;
       for(unsigned shape=0;shape<3;++shape){result[shape].fill(1000);auto* v=t.levels.data()+shape*4095;for(int i=0;i<v[0];++i)result[shape].at(v[2+2*i]+1023)=v[1+2*i];}
       return result;
      }();
      int delta=0;if(lane==0){const auto& l=levels[d.n==16?0:d.n==32?1:2];delta=l.at(q[0]+1023);need(delta>=-256&&delta<=256,"compact canonical level");}
      sse=compact_research::restore_sse(pool.data()+d.origin,pool.data()+frame_bytes+d.origin,d.stride,d.n,delta,pixels.data(),true);
     }else{
      const auto* p=raw+116+(compact?lane-1:lane)*nn;
      if(compact)sse=compact_research::restore_sse(pool.data()+d.origin,p,d.stride,d.n,0,pixels.data(),false);
      else{std::copy_n(p,nn,pixels.begin());for(unsigned t=0;t<nn;++t){int x=int(pool[d.origin+(t/d.n)*d.stride+t%d.n])-pixels[t];sse+=x*x;}}
     }
     need(sse==uint64_t(err),"native candidate SSE");
     z.choices.push_back({q,std::move(pixels),sse});
    };
    z.proposals.push_back({0,anchor});append(anchor,0,m[3]);
    for(unsigned lane=0;lane<2;++lane){auto q=lane?full:shortq;bool on=q!=anchor&&(!lane||q!=shortq);const auto a=21+4*lane;
     need(m[a]==int(on)&&m[a+1]>=0&&(m[a+3]==0||m[a+3]==1),"native lane status");
     if(!on){need(m[a+1]==0&&m[a+2]==-1&&!m[a+3],"inactive native lane");continue;}
     z.proposals.push_back({1,q});++z.ac;++candidates;
     if(m[a+1]){int axis=(m[a+1]-1)/(64*4096),x=(m[a+1]-1)%(64*4096),vec=x/4096,stage=(x%4096-1)/128;need(x%4096>0&&axis<2&&vec<int(d.n)&&stage>=2&&stage<=31&&m[a+2]==-1&&!m[a+3],"native inverse error");continue;}
     need(m[a+2]>=0&&m[a+2]<=int(nn*65025)&&m[a+3]==int(m[a+2]<=m[3]),"native eligible rule");
     if(m[a+3]){append(q,lane+1,m[a+2]);++eligible;}
    }
    if(m[20]){z.proposals.push_back({2,zero});append(zero,3,m[19]);}
    values.push_back(std::move(z));
   }
   };
   Batch b(*this,next++,std::move(wire),ob,n,fault,decode);
   const auto ib=b.wire.size(),pb=pool.size();
   Credits gpu{};gpu[Resource::task_slots]=gpu[Resource::event_slots]=1;gpu[Resource::device_bytes]=gpu[Resource::scratch_bytes]=b.scratch_bytes()+local_bound;
   Credits hc{};hc[Resource::cpu_lanes]=hc[Resource::task_slots]=hc[Resource::event_slots]=1;
   Capability compute{operation,operation,operation,2,DeviceKind::cuda,1,cap,false,false,false,gpu},publish{7321,7321,7321,1,DeviceKind::cpu,1,cap,false,false,false,hc};
   VariantRequirements requirement{};requirement.minimum_cuda=ComputeCapability{7,0};requirement.needs_streams=requirement.needs_events=true;
   std::array<RegisteredVariant,2> registry{{{compute,requirement,ReaderProofMode::terminal},{publish,{},ReaderProofMode::terminal}}};
   CudaDescription cuda{};cuda.architecture=ComputeCapability{7,0};cuda.multiprocessors=sms;cuda.warp_size=warp;cuda.max_block_threads=threads;cuda.streams=cuda.events=true;
   std::array<HardwareDevice,3> devices{{{1,1,DeviceKind::cpu,true,1,{}},{2,2,DeviceKind::cuda,true,1,cuda},{3,0,DeviceKind::dma,true,async_mode?2u:1u,{}}}};
   std::array<HardwareStorage,2> storage{{{1,Location::pinned,pinned_cap,4},{2,Location::device,device_cap,4}}};
   std::array<HardwareLink,2> links{{{41,1,2,3,4,4},{42,2,1,3,4,4}}};
   HardwareProfileView hw{sid,host,profile,devices,storage,links};
   std::vector<DeclaredVersion> versions{{b.in,ib,VersionOrigin::external,false,true},{b.pool_id,pb,VersionOrigin::external,false,true},{b.out,ob,VersionOrigin::produced,false,true}};
   std::vector<DataAccess> access{{b.in,0,ib,false},{b.pool_id,0,pb,false},{b.out,0,ob,true}};
   if(borrowed_assets){const auto n=shared->impl_->assets.table_bytes;versions.push_back({b.asset_id,n,VersionOrigin::external,false,true});access.push_back({b.asset_id,0,n,false});}
   std::array<DataAccess,1> pub{{{b.out,0,ob,false}}};
   std::array<TaskDeclaration,2> tasks{{{{1,operation,0,0,{},access,n},operation,{&compute,1}},{{2,7321,0,0,{},pub,n},7321,{&publish,1}}}};
   auto graph=generate_semantic_graph({versions,tasks,{}});need(bool(graph.graph),"native numeric semantic graph");
   std::vector<InitialReplica> replicas{{b.in,1},{b.pool_id,b.upload?1u:2u}};
   if(borrowed_assets)replicas.push_back({b.asset_id,2});
   auto key=[&](Capability c){CostEvidenceKey k{};k.subject=CostSubject::compute;k.hardware=k.toolchain=k.driver=sid;k.provider=operation;k.operation=c.operation;k.implementation=c.implementation;k.equivalence=c.equivalence;k.device=c.device;k.shape=k.layout=k.pressure=sid;k.residency=borrowed_assets?7327:sid;k.protocol=early_input?7331:shared&&shared->event_fused()?7330:shared&&shared->fused()?7329:async_mode?7328:operation;if(shared&&shared->fused()){const auto& cfg=shared->impl_->tuning;k.protocol|=(uint64_t(cfg.wait_us)<<16)|(uint64_t(cfg.depth)<<30)|(uint64_t(cfg.jobs)<<33);}if(compact)k.protocol|=uint64_t(1)<<40;k.precision=32;k.work_units=k.batch=n;k.workers=c.device==1?1:0;k.slots=c.device==2?1:0;k.link=k.bytes=0;return k;};
   auto gk=key(compute),hk=key(publish),uk=gk,dk=gk,rk=gk;
   uk.subject=dk.subject=rk.subject=CostSubject::transfer;uk.device=dk.device=rk.device=3;uk.link=rk.link=41;dk.link=42;uk.bytes=ib;dk.bytes=ob;rk.bytes=pb;uk.work_units=dk.work_units=rk.work_units=1;
   auto query=[&](CostEvidenceKey k,CostWindowKind kind){return CostQuery{k,profile.snapshot,sid,sid,kind};};
   std::array<RouteCostQuery,2> qs{{{1,query(gk,CostWindowKind::route_service)},{2,query(hk,CostWindowKind::route_service)}}};
   std::vector<TransferCostQuery> ts{{41,ib,query(uk,CostWindowKind::transfer_host)},{42,ob,query(dk,CostWindowKind::transfer_host)}};
   std::vector<ConservativeCost> prices{{gk,profile.snapshot,sid,CostWindowKind::route_service,100000000},{hk,profile.snapshot,7321,CostWindowKind::route_service,100000000},{uk,profile.snapshot,7322,CostWindowKind::transfer_host,100000000},{dk,profile.snapshot,7323,CostWindowKind::transfer_host,100000000}};
   if(b.upload){ts.push_back({41,pb,query(rk,CostWindowKind::transfer_host)});prices.push_back({rk,profile.snapshot,7324,CostWindowKind::transfer_host,100000000});}
   OptimizationInput opt{};opt.variants=registry;opt.replicas=replicas;opt.queries=qs;opt.copies=ts;opt.fallback=prices;opt.control_bytes=control;opt.limits.placement=PlacementPolicy::prefer_cuda;
   auto result=optimize_frontier(*graph.graph,hw,opt);
   if(!(result.registered.selected==std::optional<Id>(0)&&result.registered.baseline.status==PhysicalStatus::valid&&result.edges.status==EdgeRewriteStatus::valid&&!result.select_edges&&result.edges.certificates.empty())){
    const auto& p=result.registered.baseline;
    std::string reason="numeric generated route: status="+std::to_string(int(p.status))+" rejected="+std::to_string(p.rejected_task)+" plan="+p.plan.reason+" edge="+std::to_string(int(result.edges.status));
    for(const auto& t:p.routes)reason+=" route("+std::to_string(t.task)+","+std::to_string(int(t.decision))+","+std::to_string(int(t.cost.status))+")";
    for(const auto& t:p.transfers)reason+=" transfer("+std::to_string(t.link)+","+std::to_string(t.bytes)+","+std::to_string(int(t.decision))+","+std::to_string(int(t.cost.status))+")";
    throw std::runtime_error(reason);
   }
   auto receipt=execute_generated_plan(result.registered.baseline,b,!async_mode,DeviceDispatch::queues,false,DeviceExecution::epoch_barrier);
   need(receipt.computes==2&&receipt.transfers==2+unsigned(b.upload)&&receipt.proofs==4+unsigned(b.upload)&&receipt.retired==5+unsigned(b.upload)+unsigned(borrowed_assets)&&receipt.terminal==Credits{}&&receipt.h2d==ib+(b.upload?pb:0)&&receipt.d2h==ob,"numeric generated receipt");
   ready=true;stat.peak_stage_pending=std::max(stat.peak_stage_pending,uint64_t(b.peak_pending));stat.dual_upload_batches+=unsigned(b.dual_upload);stat.batches++;stat.regions+=n;stat.launches+=b.launches;stat.pool_uploads+=unsigned(b.upload);stat.transfers+=receipt.transfers;stat.proofs+=receipt.proofs;stat.retired+=receipt.retired;stat.h2d+=receipt.h2d;stat.d2h+=receipt.d2h;stat.active_candidates+=candidates;stat.eligible_candidates+=eligible;stat.wall_ns+=std::chrono::duration_cast<std::chrono::nanoseconds>(std::chrono::steady_clock::now()-started).count();active=false;return values;
  }catch(...){poisoned=true;active=false;close();throw;}
 }
};
ResidentNumericSession::ResidentNumericSession(const char* cubin,const HostSnapshot& h,const ResourceProfile& p,ResidentNumericStrategy strategy,std::shared_ptr<ResidentNumericContext> shared):impl_(std::make_unique<Impl>(cubin,h,p,strategy,std::move(shared))){}
ResidentNumericSession::~ResidentNumericSession()=default;
void ResidentNumericSession::preload(unsigned w,unsigned h,std::span<const uint8_t> i,std::span<const uint8_t> p){impl_->preload(w,h,i,p);}
void ResidentNumericSession::bind(unsigned w,unsigned h,std::span<const CodecBinding> b){impl_->bind(w,h,b);}
std::vector<NativeNumeric> ResidentNumericSession::execute(std::span<const InverseRegion> r,bool fault){return impl_->execute(r,fault);}
std::vector<IntraAnchorAnalysis> ResidentNumericSession::execute_intra(std::span<const InverseRegion> r,bool fault){std::vector<IntraAnchorAnalysis> a;impl_->execute(r,fault,&a);return a;}
void ResidentNumericSession::advance_compact_frame(){impl_->advance_compact_frame();}
ResidentNumericStats ResidentNumericSession::begin_inter(unsigned w,unsigned h,std::span<const CodecBinding> b){return impl_->begin_inter(w,h,b);}
ResidentNumericStats ResidentNumericSession::seal_inter_for_next_gop(){return impl_->seal_inter_for_next_gop();}
ResidentNumericLifecycle ResidentNumericSession::lifecycle()const noexcept{return impl_->lifecycle();}
bool ResidentNumericSession::close()noexcept{return impl_->close();}
bool ResidentNumericSession::failed()const noexcept{return impl_->poisoned;}
const ResidentNumericStats& ResidentNumericSession::stats()const noexcept{return impl_->stat;}
}
