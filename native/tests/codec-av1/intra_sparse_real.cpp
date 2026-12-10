#include "gav1/key_encoder.hpp"
#include "hetero/cuda_driver.hpp"
#include "hetero/event_batch_queue.hpp"
#include "hetero/host_profile.hpp"
#include <algorithm>
#include <atomic>
#include <chrono>
#include <cstring>
#include <fstream>
#include <iostream>
#include <memory>
#include <mutex>
#include <sched.h>
#include <stdexcept>
#include <thread>
#include <vector>
using namespace gav1;
using namespace hetero;
namespace {
void need(bool ok,const char* msg){if(!ok)throw std::runtime_error(msg);}
void check(int rc,const char* msg){if(rc)throw std::runtime_error(std::string(msg)+":"+std::to_string(rc));}
using Clock=std::chrono::steady_clock;
struct Request {std::vector<IntraSparseCandidate> in;std::vector<IntraSparseResult> out;};
using Job=std::shared_ptr<Request>;
using Queue=EventBatchQueue<int,Job>;
struct Slot {uint64_t in{},out{};void *hi{},*ho{},*stream{},*event{};std::vector<Job> jobs;unsigned count{};};
struct SparseProvider {
 CudaDriver api;void *ctx{},*module{},*fn{};int(*push)(void*){},(*pop)(void**){},(*sync)(void*){};
 std::vector<Slot> slots;std::unique_ptr<Queue> queue;bool closed=false;
 static constexpr unsigned cap=32;
 SparseProvider(const char* cubin,unsigned lanes,unsigned wait,unsigned depth){
  need(lanes>=1&&lanes<=16&&wait<=1000&&depth>=1&&depth<=2&&depth<=lanes,"provider scope");
  api.bind(push,"cuCtxPushCurrent_v2");api.bind(pop,"cuCtxPopCurrent_v2");api.bind(sync,"cuStreamSynchronize");
  check(api.init(0),"init");int dev=0,a=0,b=0;check(api.dev(&dev,0),"device");check(api.attr(&a,75,dev),"major");check(api.attr(&b,76,dev),"minor");need(a==7&&b==0,"SM70");
  check(api.ctx_create(&ctx,0,dev),"context");
  try{
   size_t free=0,total=0;int(*meminfo)(size_t*,size_t*){};api.bind(meminfo,"cuMemGetInfo_v2");check(meminfo(&free,&total),"memory");need(free>1024ULL*1024*1024&&total>=free,"headroom");
   std::ifstream f(cubin,std::ios::binary|std::ios::ate);auto n=f.tellg();need(n>0&&n<32*1024*1024,"cubin extent");std::vector<char> image(size_t(n),0);f.seekg(0);f.read(image.data(),n);need(bool(f),"cubin read");
   check(api.load(&module,image.data()),"module");check(api.function(&fn,module,"intra_sparse_inverse_sm70"),"function");
   slots.resize(depth);
   for(auto& s:slots){check(api.alloc(&s.in,cap*sizeof(IntraSparseCandidate)),"alloc in");check(api.alloc(&s.out,cap*sizeof(IntraSparseResult)),"alloc out");check(api.pin(&s.hi,cap*sizeof(IntraSparseCandidate),0),"pin in");check(api.pin(&s.ho,cap*sizeof(IntraSparseResult),0),"pin out");check(api.stream_create(&s.stream,1),"stream");check(api.event_create(&s.event,2),"event");}
   queue=std::make_unique<Queue>(depth,lanes,2*lanes,lanes,std::chrono::microseconds(wait),
    [this](size_t i,const int&,std::span<const Job> jobs){return launch(i,jobs);},
    [this](size_t i){return poll(i);},[this](size_t i){return drain(i);});
   void* p{};check(pop(&p),"detach");need(p==ctx,"context identity");
  }catch(...){release_current();throw;}
 }
 EventBatchLaunch launch(size_t i,std::span<const Job> jobs){
  auto& s=slots.at(i);need(s.jobs.empty(),"busy slot");s.jobs.assign(jobs.begin(),jobs.end());s.count=0;
  auto* in=static_cast<IntraSparseCandidate*>(s.hi);
  for(auto& j:jobs)for(auto a:j->in){
   need(s.count<cap&&a.identity==0,"request extent");a.identity=int(s.count);in[s.count++]=a;
  }
  check(api.h2d(s.in,s.hi,s.count*sizeof(IntraSparseCandidate),s.stream),"upload");
  check(api.memset(s.out,255,s.count*sizeof(IntraSparseResult),s.stream),"clear");
  void* args[]{&s.in,&s.out,&s.count};check(api.launch(fn,s.count,1,1,64,1,1,0,s.stream,args,nullptr),"launch");
  check(api.d2h(s.ho,s.out,s.count*sizeof(IntraSparseResult),s.stream),"download");check(api.record(s.event,s.stream),"event");
  return {1,s.count*sizeof(IntraSparseCandidate)};
 }
 BatchPoll poll(size_t i){
  auto& s=slots.at(i);auto rc=api.query(s.event);if(rc==600)return BatchPoll::pending;if(rc)return BatchPoll::failed;
  auto* out=static_cast<const IntraSparseResult*>(s.ho);unsigned k=0;
  for(auto& j:s.jobs)for(auto& z:j->out){
   if(k>=s.count||out[k].identity!=int(k)||out[k].status<0)return BatchPoll::failed;
   z=out[k++];z.identity=0;
  }
  if(k!=s.count)return BatchPoll::failed;
  s.jobs.clear();s.count=0;return BatchPoll::complete;
 }
 bool drain(size_t i){auto& s=slots.at(i);if(sync(s.stream))return false;s.jobs.clear();s.count=0;return true;}
 void run(std::span<const IntraSparseCandidate> in,std::span<IntraSparseResult> out){
  need(!in.empty()&&in.size()<=2&&out.size()==in.size(),"ready request");
  auto j=std::make_shared<Request>();j->in.assign(in.begin(),in.end());j->out.resize(in.size());
  for(auto& a:j->in){need((a.size==16||a.size==32||a.size==64)&&a.qindex==208&&a.identity==0&&a.prediction>=0&&a.prediction<=255&&a.coeff[0]>=-1023&&a.coeff[0]<=1023,"input scope");for(unsigned k=1;k<16;++k)need(a.coeff[k]>=-63&&a.coeff[k]<=63,"AC scope");}
  auto t=queue->submit(0,j,in.size());
  try{
   auto deadline=Clock::now()+std::chrono::seconds(10);
   for(;;){auto r=queue->poll(t);if(r==BatchPoll::complete)break;need(r!=BatchPoll::failed&&Clock::now()<deadline,"sparse event proof");std::this_thread::yield();}
   std::copy(j->out.begin(),j->out.end(),out.begin());
  }catch(...){queue->cancel(t);throw;}
 }
 bool release_current()noexcept{
  bool ok=true;if(!ctx)return true;
  if(api.ctx_sync()==0){for(auto& s:slots){if(s.event)ok=(api.event_destroy(s.event)==0)&&ok;if(s.stream)ok=(api.stream_destroy(s.stream)==0)&&ok;if(s.in)ok=(api.free(s.in)==0)&&ok;if(s.out)ok=(api.free(s.out)==0)&&ok;if(s.hi)ok=(api.unpin(s.hi)==0)&&ok;if(s.ho)ok=(api.unpin(s.ho)==0)&&ok;}if(module)ok=(api.unload(module)==0)&&ok;}
  else ok=false;
  ok=(api.ctx_destroy(ctx)==0)&&ok;ctx=nullptr;return ok;
 }
 bool close()noexcept{
  if(closed)return !ctx;
  closed=true;bool safe=false;try{safe=queue&&queue->close();}catch(...){}
  if(push(ctx))return false;
  return release_current()&&safe;
 }
 ~SparseProvider(){if(!closed)close();}
};
bool same(const KeyOutput&a,const KeyOutput&b){return a.packet==b.packet&&a.visible_recon==b.visible_recon&&a.tile==b.tile&&a.proposals==b.proposals&&a.canonical==b.canonical&&a.sb==b.sb&&a.candidates==b.candidates&&a.ac==b.ac;}
void pin(int cpu){cpu_set_t s;CPU_ZERO(&s);CPU_SET(cpu,&s);need(!sched_setaffinity(0,sizeof s,&s),"worker affinity");}
void write(const std::string&p,const std::vector<uint8_t>& b){std::ofstream f(p,std::ios::binary);f.write(reinterpret_cast<const char*>(b.data()),b.size());need(bool(f),"write");}
void put(std::vector<uint8_t>& b,uint64_t v,unsigned n){for(unsigned i=0;i<n;i++)b.push_back((v>>(8*i))&255);}
}
int main(int argc,char**argv){
 try{
  need(argc==10,"usage algo input w h cubin workers frames wait prefix");
  unsigned w=std::stoul(argv[3]),h=std::stoul(argv[4]),lanes=std::stoul(argv[6]),count=std::stoul(argv[7]),wait=std::stoul(argv[8]);need((w==640&&h==384)||(w==1920&&h==1080),"geometry");need(lanes&&lanes<=16&&count>=lanes&&count<=32,"scope");
  auto host=discover_host(2);HostPolicy policy{};policy.reserve_bytes=8ULL*1024*1024*1024;policy.allow_smt=lanes>8;policy.ceilings[Resource::cpu_lanes]=lanes;policy.ceilings[Resource::host_bytes]=uint64_t(lanes)*256*1024*1024;
  auto profile=admit_host(host,policy);need(profile.cpu_ids.size()>=lanes&&profile.admitted[Resource::host_bytes]>=uint64_t(lanes)*256*1024*1024,"host admission");
  size_t bytes=size_t(w)*h*3/2;std::vector<uint8_t> src(2*bytes);std::ifstream f(argv[2],std::ios::binary);f.read(reinterpret_cast<char*>(src.data()),src.size());need(size_t(f.gcount())==src.size(),"source");
  std::array<KeyOutput,2> ref;std::vector<int> cpus(profile.cpu_ids.begin(),profile.cpu_ids.begin()+lanes);
  auto t0=Clock::now();std::exception_ptr error;
  std::jthread witness([&]{try{pin(cpus[0]);for(unsigned i=0;i<2;i++)ref[i]=encode_key(w,h,{src.data()+i*bytes,bytes},argv[1],true,true);}catch(...){error=std::current_exception();}});witness.join();if(error)std::rethrow_exception(error);
  auto ref_ns=std::chrono::duration_cast<std::chrono::nanoseconds>(Clock::now()-t0).count();
  SparseProvider provider(argv[5],lanes,wait,std::min(lanes,2u));
  auto execute=[&](bool gpu){
   std::atomic<unsigned> next{},done{};std::atomic<bool> failed{};std::mutex mu;std::exception_ptr ex;
   auto start=Clock::now();std::vector<std::jthread> threads;
   for(unsigned i=0;i<lanes;i++)threads.emplace_back([&,i]{
    bool attached=false;
    try{pin(cpus[i]);if(gpu){check(provider.push(provider.ctx),"attach");attached=true;}
     IntraSparseExecutor sparse=[&](auto a,auto b){provider.run(a,b);};
     while(!failed){unsigned j=next++;if(j>=count)break;auto span=std::span<const uint8_t>(src.data()+(j%2)*bytes,bytes);
      auto out=gpu?encode_key_sparse_diagnostic(w,h,span,argv[1],sparse,true):encode_key(w,h,span,argv[1],true,true);
      need(same(ref[j%2],out),"actual key result mismatch");++done;
     }
    }catch(...){failed=true;std::lock_guard l(mu);if(!ex)ex=std::current_exception();}
    if(attached){void* p{};if(provider.pop(&p)||p!=provider.ctx){failed=true;std::lock_guard l(mu);if(!ex)ex=std::make_exception_ptr(std::runtime_error("detach"));}}
   });
   threads.clear();if(ex)std::rethrow_exception(ex);need(done==count,"all frames");
   return std::chrono::duration_cast<std::chrono::nanoseconds>(Clock::now()-start).count();
  };
  auto cpu=execute(false),gpu=execute(true);auto st=provider.queue->stats();
  need(st.requests==st.completed&&st.failed==0&&st.groups==st.proved_groups&&!st.unsafe&&provider.close(),"terminal proof");
  auto after=discover_host(2);need(host.swap_counters_known&&after.swap_counters_known&&after.swap_out==host.swap_out&&after.swap_in>=host.swap_in,"swap out");
  std::vector<uint8_t> ivf{'D','K','I','F'};put(ivf,0,2);put(ivf,32,2);ivf.insert(ivf.end(),{'A','V','0','1'});put(ivf,w,2);put(ivf,h,2);put(ivf,30,4);put(ivf,1,4);put(ivf,2,4);put(ivf,0,4);
  std::vector<uint8_t> recon;for(unsigned j=0;j<2;++j){put(ivf,ref[j].packet.size(),4);put(ivf,j,8);ivf.insert(ivf.end(),ref[j].packet.begin(),ref[j].packet.end());recon.insert(recon.end(),ref[j].visible_recon.begin(),ref[j].visible_recon.end());}
  write(std::string(argv[9])+".ivf",ivf);write(std::string(argv[9])+".yuv",recon);
  std::cout<<"SPARSE_REAL "<<lanes<<" "<<count<<" "<<wait<<" "<<ref_ns<<" "<<cpu<<" "<<gpu<<" "<<st.requests<<" "<<st.units<<" "<<st.groups<<" "<<st.merged<<" "<<st.peak_jobs<<" "<<st.peak_inflight<<" "<<st.descriptor_bytes<<" "<<(after.swap_in-host.swap_in)<<" exact=1 cleanup=1\n";
 }catch(const std::exception& e){std::cerr<<e.what()<<"\n";return 1;}
}
