// Diagnostic-only forwarding library. Capture real intra inverse calls,
// not a replacement algorithm; one bounded GOP, one admitted worker.
#include <array>
#include <chrono>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <dlfcn.h>
#include <mutex>
#include <stdexcept>
#include <cstring>
namespace {
constexpr unsigned cap=32768;
constexpr int scan[16]={0,1,32,64,33,2,3,34,65,96,128,97,66,35,4,5};
struct Record {int input[20],identity,status;unsigned char recon[4096];uint64_t cpu_ns;};
static_assert(sizeof(Record)==4192);
using Anchor=int(*)(int,const unsigned char*,int,const int*,const int*,const int64_t*,int*,int64_t*,unsigned char*,int*);
using Inter=int(*)(int,const unsigned char*,const unsigned char*,const int*,int,const int*,const int64_t*,int*,int64_t*,unsigned char*,int*);
using Inverse=int(*)(const int*,int*,unsigned,int);
struct Capture {
 void* lib{};FILE* file{};Anchor anchor{};Inter inter{};Inverse inverse{};unsigned records{};std::mutex lock;
 Capture(){
  const char* p=std::getenv("GAV1_REAL_ALGORITHM"),*q=std::getenv("GAV1_CAPTURE_PATH");
  if(!p||!q)throw std::runtime_error("capture environment");
  lib=dlopen(p,RTLD_NOW|RTLD_LOCAL);if(!lib)throw std::runtime_error("capture algorithm");
  anchor=reinterpret_cast<Anchor>(dlsym(lib,"intra_anchor"));inter=reinterpret_cast<Inter>(dlsym(lib,"inter_anchor"));inverse=reinterpret_cast<Inverse>(dlsym(lib,"inverse_native_on_cpu"));
  if(!anchor||!inter||!inverse)throw std::runtime_error("capture symbols");
  file=std::fopen(q,"wbx");if(!file)throw std::runtime_error("capture file");
 }
 ~Capture(){if(file&&std::fclose(file)!=0)std::abort();if(lib)dlclose(lib);}
};
Capture& capture(){static Capture c;return c;}
}
extern "C" int intra_anchor(int n,const unsigned char* s,int p,const int* l,const int* b,const int64_t* m,int* q,int64_t* e,unsigned char* r,int* a){
 try{return capture().anchor(n,s,p,l,b,m,q,e,r,a);}catch(...){return 1;}
}
extern "C" int inter_anchor(int n,const unsigned char* s,const unsigned char* p,const int* l,int k,const int* b,const int64_t* m,int* q,int64_t* e,unsigned char* r,int* a){
 try{return capture().inter(n,s,p,l,k,b,m,q,e,r,a);}catch(...){return 1;}
}
extern "C" int inverse_native_on_cpu(const int* in,int* out,unsigned count,int cpu){
 try{
  auto& c=capture();std::lock_guard<std::mutex> guard(c.lock);
  if(count!=1||c.records==cap)return 1;
  const int n=in[0],tw=n<32?n:32;if((n!=16&&n!=32&&n!=64)||in[1]!=208||in[1027]<0||in[1027]>255)return 1;
  Record r{};r.input[0]=n;r.input[1]=in[1];r.input[2]=int(c.records);r.input[3]=in[1027];
  std::array<int,1024> expected{};
  for(int i=0;i<16;i++){int pos=scan[i]/32*tw+scan[i]%32;int q=in[3+pos];if(q<-(i?63:1023)||q>(i?63:1023))return 1;r.input[4+i]=q;expected[pos]=q;}
  for(int i=0;i<1024;i++)if(in[3+i]!=expected[i])return 1;
  for(int i=0;i<n*n;i++)if(in[1027+i]!=r.input[3])return 1;
  auto start=std::chrono::steady_clock::now();int rc=c.inverse(in,out,count,cpu);
  r.cpu_ns=std::chrono::duration_cast<std::chrono::nanoseconds>(std::chrono::steady_clock::now()-start).count();
  if(rc||out[0]!=in[2]||out[1]<0)return 1;
  r.identity=int(c.records);r.status=out[1];
  if(!r.status)for(int i=0;i<n*n;i++){if(out[5122+i]<0||out[5122+i]>255)return 1;r.recon[i]=static_cast<unsigned char>(out[5122+i]);}
  if(std::fwrite(&r,sizeof r,1,c.file)!=1)return 1;
  ++c.records;return 0;
 }catch(...){return 1;}
}
