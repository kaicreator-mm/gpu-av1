// Actual R6 pinned quantizer-table fixture: native baseline vs packed batch.
// CPU-only. Compare full outputs, measure process time on isolated host.
#include <array>
#include <cstdint>
#include <iostream>
#include <stdexcept>
#include <vector>
#include <memory>
#include <fstream>
#include <dlfcn.h>
#include <chrono>
#include <algorithm>
#include "anchor_batch.cpp"
using I=int64_t;using Out=std::array<int,15>;
extern "C" void* r6_anchor_plan_create(int,int,const int*,const I*) noexcept;
extern "C" void r6_anchor_plan_destroy(void*) noexcept;
using Anchor=int(*)(int,const uint8_t*,const uint8_t*,const int*,int,const int*,const I*,int*,I*,uint8_t*,int*);
template<class T>void read(std::ifstream& f,T* p,size_t n){if(!f.read(reinterpret_cast<char*>(p),std::streamsize(sizeof(T)*n)))throw std::runtime_error("truncated");}
struct Row{std::vector<uint8_t> a,b,rec,refrec;std::vector<int> pairs;int choice=-1,refchoice=-1;I sse=-1,refsse=-1;Out ac{},refac{};};
int main(int argc,char**argv){
 try{
 if(argc!=3)return 2;
 void* lib=dlopen(argv[2],RTLD_NOW|RTLD_LOCAL);if(!lib)throw std::runtime_error(dlerror());
 auto baseline=reinterpret_cast<Anchor>(dlsym(lib,"inter_anchor_avx2"));if(!baseline)return 3;
 std::ifstream f(argv[1],std::ios::binary);char magic[8];read(f,magic,8);if(std::string(magic,8)!="ACBASIS1")return 3;
 uint32_t tables;read(f,&tables,1);if(tables!=24)return 3;
 size_t exact=0;std::array<I,3> old{},now{},single{};
 for(uint32_t t=0;t<tables;++t){
  uint32_t m[3];read(f,m,3);int q=m[0],n=m[1],c=n*n;
  if(q!=128+16*int(t/3)||n!=16*(1<<(t%3))||m[2]!=64)return 4;
  std::vector<int> basis(15*c);std::array<I,15> norms;read(f,basis.data(),basis.size());read(f,norms.data(),15);
  std::unique_ptr<void,decltype(&r6_anchor_plan_destroy)> plan(r6_anchor_plan_create(n,q,basis.data(),norms.data()),r6_anchor_plan_destroy);if(!plan)return 77;
  std::vector<Row> rows(64);std::array<R7AnchorItem,64> items{};std::array<int,64> status{};
  for(size_t j=0;j<rows.size();++j){
   auto& r=rows[j];r.a.resize(c);r.b.resize(c);r.rec.resize(c);r.refrec.resize(c);read(f,r.a.data(),c);read(f,r.b.data(),c);uint32_t pc;read(f,&pc,1);if(pc<1||pc>6)return 4;r.pairs.resize(2*pc);read(f,r.pairs.data(),r.pairs.size());
   items[j]={r.a.data(),r.b.data(),r.pairs.data(),int(pc),&r.choice,&r.sse,r.rec.data(),r.ac.data()};
  }
  auto a=[&](){for(auto&r:rows)if(baseline(n,r.a.data(),r.b.data(),r.pairs.data(),int(r.pairs.size()/2),basis.data(),norms.data(),&r.refchoice,&r.refsse,r.refrec.data(),r.refac.data()))throw std::runtime_error("baseline");};
  auto b=[&](){if(r7_anchor_batch(plan.get(),n,q,items.data(),items.size(),status.data())||std::any_of(status.begin(),status.end(),[](int s){return s!=0;}))throw std::runtime_error("batch");};
  auto s=[&](){for(auto&r:rows)if(r6_anchor_inter(plan.get(),n,q,r.a.data(),r.b.data(),r.pairs.data(),int(r.pairs.size()/2),&r.choice,&r.sse,r.rec.data(),r.ac.data()))throw std::runtime_error("single");};
  auto verify=[&](){for(auto&r:rows)if(r.choice!=r.refchoice||r.sse!=r.refsse||r.rec!=r.refrec||r.ac!=r.refac)throw std::runtime_error("parity");};
  a();b();verify();s();verify();exact+=rows.size();
  auto timed=[&](auto fn){auto start=std::chrono::steady_clock::now();for(int k=0;k<32;++k)fn();return std::chrono::duration_cast<std::chrono::nanoseconds>(std::chrono::steady_clock::now()-start).count();};
  std::array<I,5> aa{},bb{},ss{};
  for(int k=0;k<5;++k){if(k%2){bb[k]=timed(b);ss[k]=timed(s);aa[k]=timed(a);}else{aa[k]=timed(a);ss[k]=timed(s);bb[k]=timed(b);}verify();}
  std::sort(aa.begin(),aa.end());std::sort(bb.begin(),bb.end());std::sort(ss.begin(),ss.end());old[t%3]+=aa[2];now[t%3]+=bb[2];single[t%3]+=ss[2];
 }
 if(f.peek()!=EOF||exact!=1536)return 5;
 for(int i=0;i<3;++i)std::cout<<"n="<<(16<<i)<<" baseline_ns="<<old[i]<<" packed_single_ns="<<single[i]<<" packed_batch_ns="<<now[i]<<" baseline_over_batch="<<double(old[i])/now[i]<<" single_over_batch="<<double(single[i])/now[i]<<'\n';
 std::cout<<"actual_fixture_exact="<<exact<<" calls_per_arm_size=16384; no Python boundary or encode throughput claim\n";dlclose(lib);return 0;
 }catch(const std::exception&e){std::cerr<<e.what()<<'\n';return 9;}
}
