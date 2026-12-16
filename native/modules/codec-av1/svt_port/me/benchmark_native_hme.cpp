// Native SVT AVX2 HME comparison on the same A02 captures as the CUDA replay.
// Link only the pinned upstream SAD implementation, not a replacement algorithm.
#include "me_contract.hpp"
#include <algorithm>
#include <array>
#include <barrier>
#include <chrono>
#include <cstdio>
#include <fstream>
#include <stdexcept>
#include <thread>
#include <vector>
extern "C" void svt_sad_loop_kernel_avx2_intrin(uint8_t*,uint32_t,uint8_t*,uint32_t,uint32_t,uint32_t,uint64_t*,int16_t*,int16_t*,uint32_t,uint8_t,int16_t,int16_t);
using namespace r9me;
static void need(bool b,const char*s){if(!b)throw std::runtime_error(s);}
template<class T>void get(std::ifstream&f,T*p,size_t n){need(bool(f.read(reinterpret_cast<char*>(p),n*sizeof(T))),"truncated");}
struct Job{Search q;std::vector<uint8_t>s,r;Result expected;};
static Result native(Job&j){
 auto q=j.q;uint64_t sad=no_sad;int16_t x=q.initial_x,y=q.initial_y;
 svt_sad_loop_kernel_avx2_intrin(j.s.data(),q.ss,j.r.data(),q.rs,q.bh,q.bw,&sad,&x,&y,q.raw,q.skip,q.sw,q.sh);
 return {uint32_t(sad),x,y};
}
static bool eq(Result a,Result b){return a.sad==b.sad&&a.x==b.x&&a.y==b.y;}
static void bench(std::vector<Job>&jobs,const char*panel,const char*shape,unsigned workers){
 if(jobs.empty())return;
 constexpr unsigned reps=64;
 std::vector<Result> out(jobs.size());
 std::barrier gate(int(workers)+1);
 std::vector<std::thread> pool;
 for(unsigned t=0;t<workers;++t)pool.emplace_back([&,t]{
  for(unsigned k=0;k<=reps;++k){
   gate.arrive_and_wait();
   for(size_t i=t;i<jobs.size();i+=workers)out[i]=native(jobs[i]);
   gate.arrive_and_wait();
  }
 });
 std::vector<double> us;unsigned checked=0;
 for(unsigned k=0;k<=reps;++k){
  auto start=std::chrono::steady_clock::now();gate.arrive_and_wait();gate.arrive_and_wait();
  auto end=std::chrono::steady_clock::now();
  if(k)us.push_back(std::chrono::duration<double,std::micro>(end-start).count());
  for(size_t i=0;i<jobs.size();++i){if(!eq(out[i],jobs[i].expected)){fprintf(stderr,"mismatch %zu\n",i);std::abort();}++checked;}
 }
 for(auto&t:pool)t.join();
 std::sort(us.begin(),us.end());
 printf("NATIVE_AVX2_HME panel=%s shape=%s workers=%u jobs=%zu reps=%u checked=%u median_us=%.3f p95_us=%.3f min_us=%.3f\n",panel,shape,workers,jobs.size(),reps,checked,(us[31]+us[32])/2,us[60],us.front());
}
int main(int argc,char**argv){try{
 need(argc==3,"usage: bbb-me.bin misty-me.bin");
 need(__builtin_cpu_supports("avx2"),"AVX2 required");
 unsigned total=0;
 for(int p=1;p<3;++p){
  std::ifstream f(argv[p],std::ios::binary);need(bool(f),"open");
  std::array<std::vector<Job>,2> jobs;
  while(f.peek()!=EOF){
   uint64_t id,sad;std::array<uint32_t,17>h;get(f,&id,1);get(f,h.data(),17);get(f,&sad,1);
   need(h[0]==0x4d453931&&h[1]==1&&h[11]<=4194304&&h[12]<=4194304,"header");
   Job j{{0,0,h[3],h[4],h[5],h[6],h[7],h[8],h[9],h[10],int32_t(h[13]),int32_t(h[14])},std::vector<uint8_t>(h[11]+64),std::vector<uint8_t>(h[12]+64),{uint32_t(sad),int32_t(h[15]),int32_t(h[16])}};
   get(f,j.s.data(),h[11]);get(f,j.r.data(),h[12]);
   need(valid(j.q,h[11],h[12]),"geometry");need(eq(native(j),j.expected),"native snapshot mismatch");
   jobs[j.q.sw*j.q.sh>64].push_back(std::move(j));++total;
  }
  for(unsigned g=0;g<2;++g)for(unsigned workers:{1u,2u})bench(jobs[g],p==1?"bbb":"misty",g?"large":"small",workers);
 }
 need(total==302,"capture coverage");printf("AVX2_CAPTURE_EXACT %u/%u\n",total,total);return 0;
 }catch(const std::exception&e){fprintf(stderr,"%s\n",e.what());return 1;}}
