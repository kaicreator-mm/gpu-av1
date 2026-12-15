#include "fullpel_provider.hpp"
#include <array>
#include <fstream>
#include <iostream>
#include <cstring>
using namespace r9svt;using namespace hetero;using namespace r9full;
static void need(bool b,const char*m){if(!b)throw std::logic_error(m);}
template<class F>static void reject(F f){bool yes=false;try{f();}catch(const std::exception&){yes=true;}need(yes,"expected rejection");}
template<class T>void get(std::ifstream&f,T*p,size_t n){need(bool(f.read(reinterpret_cast<char*>(p),n*sizeof(T))),"truncated");}
struct Fake {
 unsigned launches=0,polls=0,drains=0;bool fail=false;
 int h2d(uint64_t d,const void*s,size_t n,void*){memcpy(reinterpret_cast<void*>(d),s,n);return 0;}
 int d2h(void*d,uint64_t s,size_t n,void*){memcpy(d,reinterpret_cast<void*>(s),n);return 0;}
 int launch(void*,unsigned gx,unsigned,unsigned,unsigned bx,unsigned,unsigned,unsigned,void*,void**a,void**){
  ++launches;if(fail)return 719;
  auto s=*static_cast<uint64_t*>(a[0]),r=*static_cast<uint64_t*>(a[1]),j=*static_cast<uint64_t*>(a[2]),p=*static_cast<uint64_t*>(a[3]),o=*static_cast<uint64_t*>(a[4]);auto n=*static_cast<unsigned*>(a[5]);
  need(gx==n&&bx==256,"launch dimensions");
  auto*out=reinterpret_cast<Best*>(o);auto*jobs=reinterpret_cast<Search*>(j);memcpy(out,reinterpret_cast<void*>(p),n*85*sizeof(Best));
  for(unsigned i=0;i<n;++i)reference(reinterpret_cast<uint8_t*>(s),reinterpret_cast<uint8_t*>(r),jobs[i],out+i*85);
  return 0;
 }
 int record(void*,void*){polls=0;return 0;}
 int query(void*){return polls++?0:600;}
 int ctx_sync(){++drains;return 0;}
};
template class r9svt::FullpelProvider<hetero::CudaDriver>;
int main(int argc,char**argv){try{
 Fake api;constexpr unsigned cap=16;
 std::array<Search,cap> hd{},dd{};std::array<Best,cap*85> hi{},ho{},di{},dout{};
 int stream=1,event=2,kernel=3;
 FullpelSlot slot{reinterpret_cast<uintptr_t>(dd.data()),reinterpret_cast<uintptr_t>(di.data()),reinterpret_cast<uintptr_t>(dout.data()),hd,hi,ho,&stream,&event};
 ResourceProfile profile{};profile.snapshot=1;profile.gpu_admitted=true;profile.admitted[Resource::device_bytes]=1<<20;profile.admitted[Resource::host_bytes]=1<<16;profile.admitted[Resource::pinned_bytes]=1<<16;
 auto provider=std::make_shared<FullpelProvider<Fake>>(api,slot,&kernel,profile);
 auto invalid_profile=profile;invalid_profile.gpu_admitted=false;reject([&]{FullpelProvider<Fake> no(api,slot,&kernel,invalid_profile);});
 auto alias_slot=slot;alias_slot.initial=slot.results;reject([&]{FullpelProvider<Fake> no(api,alias_slot,&kernel,profile);});
 Credits caps{};caps[Resource::task_slots]=caps[Resource::event_slots]=2;
 unsigned count=0,batches=0;uint64_t epoch=0;std::function<bool()> old_available;std::function<void()> old_finalize;
 for(int k=1;k<argc;k++){
  std::ifstream f(argv[k],std::ios::binary);need(bool(f),"open");std::vector<Search> jobs;std::vector<Best> prior,expected;std::vector<uint8_t> src,ref;
  auto run=[&]{
   if(jobs.empty())return;
   ++epoch;FullpelArena s{{epoch,1,1,1,1,src.size()},reinterpret_cast<uintptr_t>(src.data())},r{{epoch,2,1,1,2,ref.size()},reinterpret_cast<uintptr_t>(ref.data())};
   SegmentGraph graph(epoch,4,4,8);graph.initial(s.binding);graph.initial(r.binding);
   auto w=provider->prepare(1,s,r,jobs,prior,[&](auto result){
    need(api.polls>=2&&result.size()==expected.size(),"visibility");
    for(size_t i=0;i<result.size();i++)need(result[i].sad==expected[i].sad&&result[i].mv==expected[i].mv,"native fullpel mismatch");
    count+=jobs.size();
   });
   if(old_available){need(!old_available(),"stale generation");reject(old_finalize);}
   old_available=w.available;old_finalize=w.finalize;
   std::array<FrameBinding,2> in{s.binding,r.binding};graph.compute(in,std::move(w));auto st=graph.run(caps);
   need(st.completed==1&&st.terminal==Credits{}&&provider->idle(),"terminal");
   ++batches;jobs.clear();prior.clear();expected.clear();src.clear();ref.clear();
  };
  while(f.peek()!=EOF){
   uint64_t id;std::array<uint32_t,9> h;std::array<uint32_t,85> s0,m0,s1,m1;
   get(f,&id,1);get(f,h.data(),9);need(h[0]==0x46503931&&h[1]==1&&h[2]>0&&h[2]<=128&&h[3]>0&&h[3]<=128&&h[7]==h[2]+63&&h[8]==h[3]+63,"header");
   get(f,s0.data(),85);get(f,m0.data(),85);get(f,s1.data(),85);get(f,m1.data(),85);
   size_t so=src.size(),ro=ref.size(),rn=h[7]*h[8]+8;src.resize(so+4104);ref.resize(ro+rn);get(f,src.data()+so,4104);get(f,ref.data()+ro,rn);
   jobs.push_back({uint32_t(so),uint32_t(ro),64,h[7],h[2],h[3],h[6],int32_t(h[4]),int32_t(h[5])});
   for(unsigned i=0;i<85;i++){prior.push_back({s0[i],m0[i]});expected.push_back({s1[i],m1[i]});}
   if(jobs.size()==cap)run();
  }run();
 }
 need(count>0,"empty");
 std::vector<uint8_t> a(8192),b(8192);FullpelArena s{{999,1,1,1,1,a.size()},reinterpret_cast<uintptr_t>(a.data())},r{{999,2,1,1,2,b.size()},reinterpret_cast<uintptr_t>(b.data())};
 Search j{0,0,64,64,1,1,0,0,0};std::array<Best,85> prior{};bool consumed=false;auto cb=[&](auto){consumed=true;};
 reject([&]{provider->prepare(1,s,r,std::span(&j,1),std::span(prior).first(84),cb);});
 auto bad=j;bad.ro=UINT32_MAX;reject([&]{provider->prepare(1,s,r,std::span(&bad,1),prior,cb);});
 auto alias=r;alias.device=slot.initial;reject([&]{provider->prepare(1,s,alias,std::span(&j,1),prior,cb);});
 auto foreign=r;foreign.binding.session=998;reject([&]{provider->prepare(1,s,foreign,std::span(&j,1),prior,cb);});
 need(provider->idle(),"invalid poisoned");
 auto w=provider->prepare(1,s,r,std::span(&j,1),prior,cb);
 reject([&]{provider->prepare(2,s,r,std::span(&j,1),prior,cb);});
 api.fail=true;SegmentGraph graph(999,4,4,8);graph.initial(s.binding);graph.initial(r.binding);std::array<FrameBinding,2> in{s.binding,r.binding};graph.compute(in,std::move(w));
 reject([&]{graph.run(caps);});need(provider->failed()&&!consumed&&api.drains&&provider->drain_failed(),"fault");
 std::cout<<"FULLPEL_PROVIDER_TEST_DOUBLE_EXACT "<<count<<"/"<<count<<" partitions="<<count*85<<" batches="<<batches<<" launches="<<api.launches<<" drains="<<api.drains<<"\nADMISSION_PRIOR_EXTENT_ALIAS_SESSION_BUSY_GENERATION_FAULT_PASS\n";
 return 0;}catch(const std::exception&e){std::cerr<<e.what()<<'\n';return 1;}}
