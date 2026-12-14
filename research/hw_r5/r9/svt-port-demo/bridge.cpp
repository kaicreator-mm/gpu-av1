// Minimal real SVT HME downsampling port; R8 Executor, single submitting owner.
#include "gav1/executor.hpp"
#include <cstdint>
#include <cstdlib>
#include <cstdio>
#include <cstring>
#include <mutex>
#include <vector>
#include <stdexcept>
#include <dlfcn.h>
#include <algorithm>
#include <memory>
#include <string>

namespace {
using U=uint32_t; using Dev=uint64_t; using Handle=void*;
const char *kernel=R"CUDA(
extern "C" __global__ void downsample(const unsigned char* src, unsigned char* dst,
 unsigned stride, unsigned cols, unsigned rows, unsigned step) {
 unsigned x=blockIdx.x*blockDim.x+threadIdx.x, y=blockIdx.y*blockDim.y+threadIdx.y;
 if(x>=cols || y>=rows) return;
 unsigned sx=x*step+(step>>1), sy=y*step+(step>>1);
 const unsigned char* p=src+sy*stride+sx;
 dst[y*cols+x]=(p[0]+p[-1]+p[-(long long)stride]+p[-(long long)stride-1]+2)>>2;
}
)CUDA";
struct Library {
 void* h;
 explicit Library(const char* path):h(dlopen(path,RTLD_NOW|RTLD_LOCAL)) {
  if(!h) throw std::runtime_error(dlerror());
 }
 ~Library(){dlclose(h);}
 template<class T> T sym(const char* s){auto p=dlsym(h,s); if(!p)throw std::runtime_error(s); return reinterpret_cast<T>(p);}
};
void ck(int r,const char* what){if(r)throw std::runtime_error(std::string(what)+" rc="+std::to_string(r));}
struct Cuda {
 Library driver{"libcuda.so.1"};
 Library rtc{[](){const char* p=std::getenv("R8_NVRTC_LIB");return p&&*p?p:"libnvrtc.so.12";}()};
 using Free=int(*)(Dev);
 int (*ctx_destroy)(Handle)=driver.sym<int(*)(Handle)>("cuCtxDestroy_v2");
 int (*module_unload)(Handle)=driver.sym<int(*)(Handle)>("cuModuleUnload");
 Free free_mem=driver.sym<Free>("cuMemFree_v2");
 int (*alloc)(Dev*,size_t)=driver.sym<int(*)(Dev*,size_t)>("cuMemAlloc_v2");
 int (*h2d)(Dev,const void*,size_t)=driver.sym<int(*)(Dev,const void*,size_t)>("cuMemcpyHtoD_v2");
 int (*d2h)(void*,Dev,size_t)=driver.sym<int(*)(void*,Dev,size_t)>("cuMemcpyDtoH_v2");
 int (*launch)(Handle,U,U,U,U,U,U,U,Handle,void**,void**)=driver.sym<int(*)(Handle,U,U,U,U,U,U,U,Handle,void**,void**)>("cuLaunchKernel");
 int (*sync)()=driver.sym<int(*)()>("cuCtxSynchronize");
 Handle ctx{},mod{},fn{}; Dev in{},out{}; size_t ic{},oc{};
 void clean() noexcept { if(ctx){ if(in)free_mem(in); if(out)free_mem(out); if(mod)module_unload(mod);ctx_destroy(ctx);ctx=nullptr;} }
 Cuda(){
  try{
   ck(driver.sym<int(*)(U)>("cuInit")(0),"cuInit");
   int d;ck(driver.sym<int(*)(int*,int)>("cuDeviceGet")(&d,0),"cuDeviceGet");
   ck(driver.sym<int(*)(Handle*,U,int)>("cuCtxCreate_v2")(&ctx,0,d),"cuCtxCreate");
   Handle p{};auto destroy=rtc.sym<int(*)(Handle*)>("nvrtcDestroyProgram");
   ck(rtc.sym<int(*)(Handle*,const char*,const char*,int,const char* const*,const char* const*)>("nvrtcCreateProgram")(&p,kernel,"downsample.cu",0,nullptr,nullptr),"nvrtcCreateProgram");
   std::vector<char> ptx;
   try{
    const char* options[]={"--gpu-architecture=compute_70"};
    int rc=rtc.sym<int(*)(Handle,int,const char* const*)>("nvrtcCompileProgram")(p,1,options);
    if(rc){size_t n{};rtc.sym<int(*)(Handle,size_t*)>("nvrtcGetProgramLogSize")(p,&n);std::vector<char> log(n+1);rtc.sym<int(*)(Handle,char*)>("nvrtcGetProgramLog")(p,log.data());throw std::runtime_error(log.data());}
    size_t n{};ck(rtc.sym<int(*)(Handle,size_t*)>("nvrtcGetPTXSize")(p,&n),"nvrtcGetPTXSize");ptx.resize(n);
    ck(rtc.sym<int(*)(Handle,char*)>("nvrtcGetPTX")(p,ptx.data()),"nvrtcGetPTX");
   }catch(...){destroy(&p);throw;}
   ck(destroy(&p),"nvrtcDestroyProgram");
   ck(driver.sym<int(*)(Handle*,const void*)>("cuModuleLoadData")(&mod,ptx.data()),"cuModuleLoadData");
   ck(driver.sym<int(*)(Handle*,Handle,const char*)>("cuModuleGetFunction")(&fn,mod,"downsample"),"cuModuleGetFunction");
  }catch(...){clean();throw;}
 }
 ~Cuda(){clean();}
 void reserve(Dev& p,size_t& cap,size_t n){if(n<=cap)return; if(p){ck(free_mem(p),"cuMemFree");p=0;cap=0;}ck(alloc(&p,n),"cuMemAlloc");cap=n;}
 void run(const uint8_t* src,U stride,U w,U h,uint8_t* dst,U cols,U rows,U step){
  size_t bytes=size_t(h-1)*stride+w, n=size_t(cols)*rows;
  reserve(in,ic,bytes);reserve(out,oc,n);ck(h2d(in,src,bytes),"H2D");
  void* args[]={&in,&out,&stride,&cols,&rows,&step};
  ck(launch(fn,(cols+31)/32,(rows+7)/8,1,32,8,1,0,nullptr,args,nullptr),"launch");
  ck(sync(),"sync");ck(d2h(dst,out,n),"D2H");
 }
};
std::mutex owner;
}
extern "C" int r8_svt_downsample(const uint8_t* src,U stride,U w,U h,uint8_t* dst,U ds,U step){
 try{
  if(!src||!dst||(step!=2&&step!=4)||w<=step/2||h<=step/2||stride<w||w>8192||h>8192||stride>16384)throw std::runtime_error("invalid geometry");
  U cols=1+(w-1-step/2)/step,rows=1+(h-1-step/2)/step;
  if(ds<cols)throw std::runtime_error("invalid output stride");
  std::lock_guard lock(owner); // SVT may invoke from different native threads.
  const char* mode=std::getenv("R8_SVT_DEMO_BACKEND");std::string backend=mode?mode:"cpu";
  if(backend!="cpu"&&backend!="cuda")throw std::runtime_error("invalid backend");
  if(backend=="cuda"&&(!std::getenv("R8_SVT_DEMO_GPU_ADMITTED")||std::strcmp(std::getenv("R8_SVT_DEMO_GPU_ADMITTED"),"1")))throw std::runtime_error("external GPU admission required");
  static gav1::Executor executor(1,1);
  std::vector<uint8_t> staged(size_t(cols)*rows);
  gav1::ExecutionTask t;
  t.work.compute=[&]{
   if(backend=="cuda"){
    thread_local std::unique_ptr<Cuda> gpu;
    if(!gpu)gpu=std::make_unique<Cuda>();
    gpu->run(src,stride,w,h,staged.data(),cols,rows,step);
   }else{
    for(U y=0;y<rows;y++)for(U x=0;x<cols;x++){
     size_t i=size_t(y*step+step/2)*stride+x*step+step/2;
     staged[size_t(y)*cols+x]=(src[i]+src[i-1]+src[i-stride]+src[i-stride-1]+2)>>2;
    }
   }
  };
  t.work.commit=[&]{for(U y=0;y<rows;y++)std::memcpy(dst+size_t(y)*ds,staged.data()+size_t(y)*cols,cols);};
  auto s=executor.run({t});
  if(s.tasks!=1||s.commit_order.size()!=1)throw std::runtime_error("missing commit");
  std::fprintf(stderr,"R8_SVT_DEMO backend=%s input=%ux%u step=%u commit=1\n",backend.c_str(),w,h,step);
  return 0;
 }catch(const std::exception& e){std::fprintf(stderr,"R8_SVT_DEMO failure=%s\n",e.what());return -1;}
}
