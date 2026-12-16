// Same native Fullpel leaf and parent functions used by SVT's x86 RTCD.
// Reconstruct only the captured search-window owner state, not ME decisions.
#include "fullpel_contract.hpp"
#include <algorithm>
#include <array>
#include <barrier>
#include <chrono>
#include <cstdio>
#include <cstdlib>
#include <fstream>
#include <stdexcept>
#include <thread>
#include <vector>
extern "C" {
void svt_ext_sad_calculation_8x8_16x16_avx2_intrin(uint8_t*,uint32_t,uint8_t*,uint32_t,uint32_t*,uint32_t*,uint32_t*,uint32_t*,uint32_t,uint32_t*,uint32_t*,uint8_t);
void svt_ext_all_sad_calculation_8x8_16x16_avx2(uint8_t*,uint32_t,uint8_t*,uint32_t,uint32_t,uint32_t*,uint32_t*,uint32_t*,uint32_t*,uint32_t(*)[8],uint32_t(*)[8],uint8_t);
void svt_ext_sad_calculation_32x32_64x64_sse4_intrin(uint32_t*,uint32_t*,uint32_t*,uint32_t*,uint32_t*,uint32_t,uint32_t*);
void svt_ext_eight_sad_calculation_32x32_64x64_avx2(uint32_t(*)[8],uint32_t*,uint32_t*,uint32_t*,uint32_t*,uint32_t,uint32_t(*)[8]);
}
using namespace r9full;
static void need(bool b,const char*m){if(!b)throw std::runtime_error(m);}
template<class T>void get(std::ifstream&f,T*p,size_t n){need(bool(f.read(reinterpret_cast<char*>(p),n*sizeof(T))),"truncated");}
struct alignas(64) Result{alignas(64) std::array<uint32_t,85> sad{},mv{};};
struct Job{Search q;std::vector<uint8_t>s,r;Result initial,expected;};
static void native(Job&j,Result&out){
 out=j.initial;auto q=j.q;auto*s=j.s.data();auto*r=j.r.data();
 auto*b=out.sad.data();auto*m=out.mv.data();
 alignas(64) uint32_t e16[16][8],e8[64][8],e32[4][8],s16[16],s8[64],s32[4];
 for(unsigned y=0;y<q.sh;++y){
  unsigned x=0;
  for(;x+8<=q.sw;x+=8){
   uint32_t mv=(uint32_t(uint16_t(q.oy+int(y)))<<16)|uint16_t(q.ox+int(x));
   svt_ext_all_sad_calculation_8x8_16x16_avx2(s,q.ss,r+y*q.rs+x,q.rs,mv,b,b+64,m,m+64,e16,e8,uint8_t(q.sub));
   svt_ext_eight_sad_calculation_32x32_64x64_avx2(e16,b+80,b+84,m+80,m+84,mv,e32);
  }
  for(;x<q.sw;++x){
   uint32_t mv=(uint32_t(uint16_t(q.oy+int(y)))<<16)|uint16_t(q.ox+int(x));
   for(unsigned by=0;by<4;++by)for(unsigned bx=0;bx<4;++bx){
    unsigned i=morton(bx,by);
    svt_ext_sad_calculation_8x8_16x16_avx2_intrin(s+16*by*q.ss+16*bx,q.ss,r+(y+16*by)*q.rs+x+16*bx,q.rs,b+4*i,b+64+i,m+4*i,m+64+i,mv,s16+i,s8+4*i,uint8_t(q.sub));
   }
   svt_ext_sad_calculation_32x32_64x64_sse4_intrin(s16,b+80,b+84,m+80,m+84,mv,s32);
  }
 }
}
static bool eq(const Result&a,const Result&b){return a.sad==b.sad&&a.mv==b.mv;}
static void bench(std::vector<Job>&jobs,const char*panel,const char*shape,unsigned workers){
 if(jobs.empty())return;
 constexpr unsigned reps=64;std::vector<Result>out(jobs.size());std::barrier gate(int(workers)+1);std::vector<std::thread>pool;
 for(unsigned w=0;w<workers;++w)pool.emplace_back([&,w]{for(unsigned k=0;k<=reps;++k){gate.arrive_and_wait();for(size_t i=w;i<jobs.size();i+=workers)native(jobs[i],out[i]);gate.arrive_and_wait();}});
 std::vector<double>us;unsigned checked=0;
 for(unsigned k=0;k<=reps;++k){
  auto t=std::chrono::steady_clock::now();gate.arrive_and_wait();gate.arrive_and_wait();auto end=std::chrono::steady_clock::now();
  if(k)us.push_back(std::chrono::duration<double,std::micro>(end-t).count());
  for(size_t i=0;i<jobs.size();++i){if(!eq(out[i],jobs[i].expected))std::abort();++checked;}
 }
 for(auto&t:pool)t.join();
 std::sort(us.begin(),us.end());
 printf("NATIVE_FULLPEL panel=%s shape=%s workers=%u jobs=%zu reps=%u checked=%u median_us=%.3f p95_us=%.3f min_us=%.3f\n",panel,shape,workers,jobs.size(),reps,checked,(us[31]+us[32])/2,us[60],us.front());
}
int main(int argc,char**argv){try{
 need(argc==3,"usage: bbb-fullpel.bin misty-fullpel.bin");need(__builtin_cpu_supports("avx2")&&__builtin_cpu_supports("sse4.1"),"x86 SIMD required");
 unsigned total=0;
 for(int p=1;p<3;++p){
  std::ifstream f(argv[p],std::ios::binary);need(bool(f),"open");std::array<std::vector<Job>,2>groups;
  while(f.peek()!=EOF){
   uint64_t id;std::array<uint32_t,9>h;get(f,&id,1);get(f,h.data(),9);
   need(h[0]==0x46503931&&h[1]==1&&h[2]&&h[2]<=128&&h[3]&&h[3]<=128&&h[7]==h[2]+63&&h[8]==h[3]+63,"header");
   size_t rn=size_t(h[7])*h[8]+8;Job j{{0,0,64,h[7],h[2],h[3],h[6],int32_t(h[4]),int32_t(h[5])},std::vector<uint8_t>(4104+64),std::vector<uint8_t>(rn+64),{},{}};
   get(f,j.initial.sad.data(),85);get(f,j.initial.mv.data(),85);get(f,j.expected.sad.data(),85);get(f,j.expected.mv.data(),85);
   get(f,j.s.data(),4104);get(f,j.r.data(),rn);need(valid(j.q,4104,rn),"geometry");
   Result a;native(j,a);
   if(!eq(a,j.expected)){for(unsigned i=0;i<85;++i)if(a.sad[i]!=j.expected.sad[i]||a.mv[i]!=j.expected.mv[i]){fprintf(stderr,"mismatch id=%llu part=%u %u/%u %08x/%08x\n",(unsigned long long)id,i,a.sad[i],j.expected.sad[i],a.mv[i],j.expected.mv[i]);break;}return 3;}
   groups[j.q.sub].push_back(std::move(j));++total;
  }
  for(unsigned g=0;g<2;++g)for(unsigned workers:{1u,2u})bench(groups[g],p==1?"bbb":"misty",g?"sub":"full",workers);
 }
 need(total==126,"capture count");printf("NATIVE_FULLPEL_EXACT %u/%u partitions=%u\n",total,total,total*85);return 0;
 }catch(const std::exception&e){fprintf(stderr,"%s\n",e.what());return 1;}}
