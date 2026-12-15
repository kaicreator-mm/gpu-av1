// A02: replay bounded actual HME snapshots against the pinned native AVX2.
#include <algorithm>
#include <array>
#include <barrier>
#include <chrono>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <dlfcn.h>
#include <fstream>
#include <stdexcept>
#include <string>
#include <thread>
#include <vector>
using Fn=void(*)(uint8_t*,uint32_t,uint8_t*,uint32_t,uint32_t,uint32_t,uint64_t*,int16_t*,int16_t*,uint32_t,uint8_t,int16_t,int16_t);
struct Job{uint64_t id,sad;std::array<uint32_t,17> h;std::vector<uint8_t>s,r;};
static void need(bool b,const char* m){if(!b)throw std::runtime_error(m);}
template<class T> static void read(std::ifstream& f,T* p,size_t n){need(bool(f.read(reinterpret_cast<char*>(p),n*sizeof(T))),"truncated");}
static std::vector<Job> load(const char* p){std::ifstream f(p,std::ios::binary);need(bool(f),"open");std::vector<Job> j;
 while(f.peek()!=EOF){Job q;read(f,&q.id,1);read(f,q.h.data(),17);auto&h=q.h;need(h[0]==0x4d453931&&h[1]==1&&h[11]<=4194304&&h[12]<=4194304,"header");read(f,&q.sad,1);q.s.resize(h[11]);q.r.resize(h[12]);read(f,q.s.data(),q.s.size());read(f,q.r.data(),q.r.size());j.push_back(std::move(q));}
 return j;}
struct Result {uint64_t sad;int16_t x,y;};
static Result eval(Fn fn,Job&j){auto& h=j.h;Result r{0,(int16_t)h[13],(int16_t)h[14]};fn(j.s.data(),h[3],j.r.data(),h[4],h[7],h[6],&r.sad,&r.x,&r.y,h[5],h[10],h[8],h[9]);return r;}
int main(int argc,char**argv){try{
 need(argc>=5,"usage: replay DSO INIT_OFFSET SAD_OFFSET snapshot...");
 void* d=dlopen(argv[1],RTLD_NOW|RTLD_LOCAL);need(d!=nullptr,"dlopen");
 auto init=reinterpret_cast<uintptr_t>(dlsym(d,"svt_av1_enc_init_handle"));need(init!=0,"symbol");
 Fn fn=reinterpret_cast<Fn>(init-std::stoull(argv[2],nullptr,16)+std::stoull(argv[3],nullptr,16));
 std::vector<Job> jobs;for(int i=4;i<argc;i++){auto x=load(argv[i]);jobs.insert(jobs.end(),std::make_move_iterator(x.begin()),std::make_move_iterator(x.end()));}
 need(!jobs.empty(),"empty");
 for(auto&j:jobs){auto r=eval(fn,j);if(r.sad!=j.sad||r.x!=(int16_t)j.h[15]||r.y!=(int16_t)j.h[16]){fprintf(stderr,"MISMATCH id=%llu got=%llu,%d,%d expected=%llu,%d,%d\n",(unsigned long long)j.id,(unsigned long long)r.sad,r.x,r.y,(unsigned long long)j.sad,(int16_t)j.h[15],(int16_t)j.h[16]);return 3;}}
 printf("NATIVE_AVX2_REPLAY_EXACT %zu/%zu\n",jobs.size(),jobs.size());fflush(stdout);
 for(unsigned nt:{1u,4u,8u}){
  std::barrier gate(nt+1);std::vector<std::thread> pool;std::vector<Result> results(jobs.size());size_t n=0;bool stop=false;
  for(unsigned k=0;k<nt;k++)pool.emplace_back([&,k]{for(;;){gate.arrive_and_wait();if(stop)return;for(size_t i=k*n/nt;i<(k+1)*n/nt;i++)results[i]=eval(fn,jobs[i]);gate.arrive_and_wait();}});
  for(size_t b:{16ul,64ul,256ul,jobs.size()}){
   n=std::min(b,jobs.size());std::vector<double> times;
   for(int i=0;i<31;i++){auto t=std::chrono::steady_clock::now();gate.arrive_and_wait();gate.arrive_and_wait();auto e=std::chrono::steady_clock::now();if(i)times.push_back(std::chrono::duration<double,std::micro>(e-t).count());}
   for(size_t i=0;i<n;i++)need(results[i].sad==jobs[i].sad&&results[i].x==(int16_t)jobs[i].h[15]&&results[i].y==(int16_t)jobs[i].h[16],"pool result");
   std::sort(times.begin(),times.end());printf("POOL threads=%u batch=%zu median_us=%.3f p95_us=%.3f\n",nt,n,times[15],times[28]);fflush(stdout);
  }
  stop=true;gate.arrive_and_wait();for(auto&t:pool)t.join();
 }
 dlclose(d);return 0;
 }catch(const std::exception&e){fprintf(stderr,"%s\n",e.what());return 1;}}
