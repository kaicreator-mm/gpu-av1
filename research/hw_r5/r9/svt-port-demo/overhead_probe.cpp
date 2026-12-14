// Research-only overhead probe: identical scalar algorithm in direct and R8 arms.
#include "gav1/executor.hpp"
#include <algorithm>
#include <chrono>
#include <cstdint>
#include <cstdlib>
#include <cstdio>
#include <cstring>
#include <mutex>
#include <stdexcept>
#include <vector>
namespace {
using U=uint32_t; using Clock=std::chrono::steady_clock;
uint64_t ns(Clock::time_point a,Clock::time_point b){return std::chrono::duration_cast<std::chrono::nanoseconds>(b-a).count();}
struct Totals {
 uint64_t calls{},pixels{},total{},compute{},commit{},wait{};
 ~Totals(){std::fprintf(stderr,"R9_PROBE calls=%llu pixels=%llu total_ns=%llu compute_ns=%llu commit_ns=%llu lock_ns=%llu\n",
 (unsigned long long)calls,(unsigned long long)pixels,(unsigned long long)total,(unsigned long long)compute,(unsigned long long)commit,(unsigned long long)wait);}
};
std::mutex owner; Totals totals;
}
extern "C" int r8_svt_downsample(const uint8_t* src,U stride,U w,U h,uint8_t* dst,U ds,U step){
 try{
  auto begin=Clock::now();
  if(!src||!dst||(step!=2&&step!=4)||w<=step/2||h<=step/2||stride<w||w>8192||h>8192||stride>16384)throw std::runtime_error("geometry");
  U cols=1+(w-1-step/2)/step,rows=1+(h-1-step/2)/step;
  if(ds<cols)throw std::runtime_error("stride");
  std::lock_guard lock(owner);
  auto locked=Clock::now();
  const char* mode=std::getenv("R9_PROBE_MODE");
  if(!mode || (std::strcmp(mode,"direct")&&std::strcmp(mode,"r8")))throw std::runtime_error("mode");
  std::vector<uint8_t> staged(size_t(cols)*rows);
  uint64_t compute=0,commit=0;
  auto work=[&]{auto a=Clock::now();for(U y=0;y<rows;y++)for(U x=0;x<cols;x++){
     size_t i=size_t(y*step+step/2)*stride+x*step+step/2;
     staged[size_t(y)*cols+x]=(src[i]+src[i-1]+src[i-stride]+src[i-stride-1]+2)>>2;
   }compute=ns(a,Clock::now());};
  auto publish=[&]{auto a=Clock::now();for(U y=0;y<rows;y++)std::memcpy(dst+size_t(y)*ds,staged.data()+size_t(y)*cols,cols);commit=ns(a,Clock::now());};
  if(!std::strcmp(mode,"direct")){work();publish();}
  else {static gav1::Executor executor(1,1);gav1::ExecutionTask t;t.work.compute=work;t.work.commit=publish;auto s=executor.run({t});if(s.commit_order.size()!=1)throw std::runtime_error("commit");}
  totals.calls++;totals.pixels+=uint64_t(cols)*rows;totals.compute+=compute;totals.commit+=commit;totals.wait+=ns(begin,locked);totals.total+=ns(begin,Clock::now());
  return 0;
 }catch(const std::exception& e){std::fprintf(stderr,"R9_PROBE failure=%s\n",e.what());return -1;}
}
