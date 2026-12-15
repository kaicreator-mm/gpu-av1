#include "hme_provider.hpp"
#include <array>
#include <fstream>
#include <iostream>
using namespace r9svt;using namespace hetero;
static void need(bool b,const char*m){if(!b)throw std::logic_error(m);}
template<class F>static void reject(F f){bool yes=false;try{f();}catch(const std::exception&){yes=true;}need(yes,"expected rejection");}
template<class T>void get(std::ifstream& f,T*p,size_t n){need(bool(f.read(reinterpret_cast<char*>(p),n*sizeof(T))),"truncated");}
struct FakeDriver {
 unsigned launches=0,polls=0,drains=0;bool fail=false;
 int h2d(uint64_t dst,const void*src,size_t n,void*){memcpy(reinterpret_cast<void*>(dst),src,n);return 0;}
 int launch(void*,unsigned,unsigned,unsigned,unsigned,unsigned,unsigned,unsigned,void*,void**args,void**){
  ++launches;if(fail)return 719;
  auto src=*static_cast<uint64_t*>(args[0]),ref=*static_cast<uint64_t*>(args[1]),desc=*static_cast<uint64_t*>(args[2]),out=*static_cast<uint64_t*>(args[3]);
  auto n=*static_cast<unsigned*>(args[4]);auto*j=reinterpret_cast<r9me::Search*>(desc);auto*r=reinterpret_cast<r9me::Result*>(out);
  for(unsigned i=0;i<n;i++){r[i]=r9me::reference(reinterpret_cast<uint8_t*>(src),reinterpret_cast<uint8_t*>(ref),j[i]);}return 0;
 }
 int d2h(void*dst,uint64_t src,size_t n,void*){memcpy(dst,reinterpret_cast<void*>(src),n);return 0;}
 int record(void*,void*){polls=0;return 0;}
 int query(void*){return polls++?0:600;}
 int ctx_sync(){++drains;return 0;}
};
template class r9svt::HmeProvider<hetero::CudaDriver>; // compile actual driver specialization without constructing it
int main(int argc,char**argv){try{
 using r9me::Search;using r9me::Result;
 FakeDriver api;std::array<Search,32> hd{},dd{};std::array<Result,32> hr{},dr{};
 int stream=1,event=2,small=3,large=4;
 HmeSlot slot{reinterpret_cast<uintptr_t>(dd.data()),reinterpret_cast<uintptr_t>(dr.data()),hd,hr,&stream,&event};
 ResourceProfile profile{};profile.snapshot=1;profile.gpu_admitted=true;profile.admitted[Resource::device_bytes]=1<<20;profile.admitted[Resource::pinned_bytes]=1<<16;profile.admitted[Resource::host_bytes]=1<<16;
 Credits caps{};caps[Resource::task_slots]=caps[Resource::event_slots]=2;
 auto provider=std::make_shared<HmeProvider<FakeDriver>>(api,slot,&small,&large,profile);
 need(choose_hme(false,true,true,32,1,true)==HmeRoute::native_cpu&&choose_hme(true,true,true,32,0,true)==HmeRoute::native_cpu&&choose_hme(true,true,true,32,16,true)==HmeRoute::small_gpu,"route");
 unsigned checked=0,batches=0;uint64_t epoch=0;std::function<bool()> old_available;std::function<void()> old_finalize;
 for(int k=1;k<argc;k++){
  std::ifstream f(argv[k],std::ios::binary);need(bool(f),"open");
  std::array<std::vector<Search>,2> jobs;std::array<std::vector<Result>,2> expected;
  std::array<std::vector<uint8_t>,2> src,ref;
  auto run=[&](unsigned g){
   if(jobs[g].empty())return;
   ++epoch;HmeArena s{{epoch,1,1,1,1,src[g].size()},reinterpret_cast<uintptr_t>(src[g].data())},r{{epoch,2,1,1,2,ref[g].size()},reinterpret_cast<uintptr_t>(ref[g].data())};
   SegmentGraph graph(epoch,4,4,8);graph.initial(s.binding);graph.initial(r.binding);
   auto route=g?HmeRoute::large_gpu:HmeRoute::small_gpu;
   auto w=provider->prepare(1,s,r,jobs[g],route,[&](auto results){
    need(results.size()==expected[g].size()&&api.polls>=2,"visibility");for(size_t i=0;i<results.size();i++){
     auto a=results[i],b=expected[g][i];need(a.sad==b.sad&&a.x==b.x&&a.y==b.y,"native result");++checked;
    }
   });
   if(old_available){need(!old_available(),"stale availability");reject(old_finalize);}
   old_available=w.available;old_finalize=w.finalize;
   std::array<FrameBinding,2> in{s.binding,r.binding};graph.compute(in,std::move(w));
   auto st=graph.run(caps);need(st.completed==1&&st.terminal==Credits{}&&provider->idle(),"terminal");
   ++batches;jobs[g].clear();expected[g].clear();src[g].clear();ref[g].clear();
  };
  while(f.peek()!=EOF){
   uint64_t id,sad;std::array<uint32_t,17>h;get(f,&id,1);get(f,h.data(),17);get(f,&sad,1);
   need(h[0]==0x4d453931&&h[1]==1&&h[11]<=4194304&&h[12]<=4194304,"header");
   unsigned g=uint64_t(h[8])*h[9]>64;auto so=src[g].size(),ro=ref[g].size();
   src[g].resize(so+h[11]);ref[g].resize(ro+h[12]);get(f,src[g].data()+so,h[11]);get(f,ref[g].data()+ro,h[12]);
   jobs[g].push_back({uint32_t(so),uint32_t(ro),h[3],h[4],h[5],h[6],h[7],h[8],h[9],h[10],int32_t(h[13]),int32_t(h[14])});
   expected[g].push_back({uint32_t(sad),int32_t(h[15]),int32_t(h[16])});
   if(jobs[g].size()==32)run(g);
  }run(0);run(1);
 }
 need(checked>0,"no work");
 std::vector<uint8_t> a(1024),b(1024);HmeArena s{{999,1,1,1,1,a.size()},reinterpret_cast<uintptr_t>(a.data())},r{{999,2,1,1,2,b.size()},reinterpret_cast<uintptr_t>(b.data())};
 Search j{0,0,16,16,16,4,4,4,4,0,0,0};bool consumed=false;
 auto cb=[&](auto){consumed=true;};
 auto invalid=j;invalid.so=UINT32_MAX;reject([&]{provider->prepare(1,s,r,std::span(&invalid,1),HmeRoute::small_gpu,cb);});
 reject([&]{provider->prepare(1,s,r,std::span(&j,1),HmeRoute::large_gpu,cb);});
 auto foreign=r;foreign.binding.session=998;reject([&]{provider->prepare(1,s,foreign,std::span(&j,1),HmeRoute::small_gpu,cb);});
 auto alias=r;alias.device=slot.results;reject([&]{provider->prepare(1,s,alias,std::span(&j,1),HmeRoute::small_gpu,cb);});
 auto unaligned=r;unaligned.device+=1;reject([&]{provider->prepare(1,s,unaligned,std::span(&j,1),HmeRoute::small_gpu,cb);});
 need(provider->idle(),"invalid poisoned");
 auto w=provider->prepare(1,s,r,std::span(&j,1),HmeRoute::small_gpu,cb);
 reject([&]{provider->prepare(2,s,r,std::span(&j,1),HmeRoute::small_gpu,cb);});
 api.fail=true;SegmentGraph graph(999,4,4,8);graph.initial(s.binding);graph.initial(r.binding);std::array<FrameBinding,2> in{s.binding,r.binding};graph.compute(in,std::move(w));
 reject([&]{graph.run(caps);});need(provider->failed()&&!consumed&&api.drains&&provider->drain_failed(),"fault drain");
 std::cout<<"HME_PROVIDER_FAKE_DRIVER_REAL_INPUT "<<checked<<"/"<<checked<<" batches="<<batches<<" launches="<<api.launches<<" fault_drains="<<api.drains<<"\nADMISSION_BOUNDS_ALIGNMENT_ALIAS_ROUTE_BUSY_STALE_GENERATION_FAULT_PASS\n";
 return 0;}catch(const std::exception&e){std::cerr<<e.what()<<'\n';return 1;}}
