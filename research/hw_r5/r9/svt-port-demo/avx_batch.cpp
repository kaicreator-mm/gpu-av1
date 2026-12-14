#include <cstdint>
#include <dlfcn.h>
#include <thread>
#include <vector>
#include <algorithm>
struct Search {unsigned so,ro,ss,rs,raw,bw,bh,sw,sh,skip;};
struct Result {unsigned sad,x,y;};
using Fn=void(*)(uint8_t*,uint32_t,uint8_t*,uint32_t,uint32_t,uint32_t,uint64_t*,int16_t*,int16_t*,uint32_t,uint8_t,int16_t,int16_t);
static Fn fn;
extern "C" int bind_svt(const char* path,uintptr_t init_offset,uintptr_t sad_offset){
 void* h=dlopen(path,RTLD_NOW|RTLD_LOCAL);if(!h)return 1;
 void* p=dlsym(h,"svt_av1_enc_init_handle");if(!p)return 2;
 fn=reinterpret_cast<Fn>(reinterpret_cast<uintptr_t>(p)-init_offset+sad_offset);return 0;
}
extern "C" int run_batch(uint8_t* src,uint8_t* ref,const Search* jobs,Result* out,unsigned n,unsigned threads){
 if(!fn||!threads||threads>16)return 1;
 auto work=[&](unsigned start,unsigned end){
  for(unsigned j=start;j<end;j++){const auto& q=jobs[j];uint64_t sad=0;int16_t x=-1,y=-1;
   fn(src+q.so,q.ss,ref+q.ro,q.rs,q.bh,q.bw,&sad,&x,&y,q.raw,q.skip,q.sw,q.sh);
   out[j]={static_cast<unsigned>(sad),static_cast<unsigned>(x),static_cast<unsigned>(y)};
  }
 };
 if(threads==1){work(0,n);return 0;}
 std::vector<std::thread> pool;for(unsigned i=0;i<threads;i++)pool.emplace_back(work,n*i/threads,n*(i+1)/threads);for(auto& t:pool)t.join();return 0;
}
