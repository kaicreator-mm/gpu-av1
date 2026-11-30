#include <cuda.h>
#include <dlfcn.h>
#include <cstdint>
#include <cstdio>
#include <cstring>
#include <stdexcept>
#include <string>
template<class F> F sym(void* h,const char* n){void* p=dlsym(h,n);if(!p)throw std::runtime_error(n);return reinterpret_cast<F>(p);}
static void ok(CUresult r,const char* n){if(r!=CUDA_SUCCESS)throw std::runtime_error(std::string(n)+":"+std::to_string(r));}
int main(){
 void* h=dlopen("libcuda.so.1",RTLD_NOW|RTLD_LOCAL);if(!h)return 1;
#define F(n) auto n##_p=sym<decltype(&n)>(h,#n)
#define C(n,...) ok(n##_p(__VA_ARGS__),#n)
 // Use versioned exported names explicitly; cuda.h provides the declarations.
 auto init=sym<decltype(&cuInit)>(h,"cuInit");
 auto get=sym<decltype(&cuDeviceGet)>(h,"cuDeviceGet");
 auto attr=sym<decltype(&cuDeviceGetAttribute)>(h,"cuDeviceGetAttribute");
 auto create=sym<decltype(&cuCtxCreate)>(h,"cuCtxCreate_v2");
 auto destroy=sym<decltype(&cuCtxDestroy)>(h,"cuCtxDestroy_v2");
 auto alloc=sym<decltype(&cuMemAlloc)>(h,"cuMemAlloc_v2");
 auto free_d=sym<decltype(&cuMemFree)>(h,"cuMemFree_v2");
 auto host=sym<decltype(&cuMemHostAlloc)>(h,"cuMemHostAlloc");
 auto free_h=sym<decltype(&cuMemFreeHost)>(h,"cuMemFreeHost");
 auto stream=sym<decltype(&cuStreamCreate)>(h,"cuStreamCreate");
 auto stream_destroy=sym<decltype(&cuStreamDestroy)>(h,"cuStreamDestroy_v2");
 auto event=sym<decltype(&cuEventCreate)>(h,"cuEventCreate");
 auto record=sym<decltype(&cuEventRecord)>(h,"cuEventRecord");
 auto wait=sym<decltype(&cuStreamWaitEvent)>(h,"cuStreamWaitEvent");
 auto sync=sym<decltype(&cuEventSynchronize)>(h,"cuEventSynchronize");
 auto event_destroy=sym<decltype(&cuEventDestroy)>(h,"cuEventDestroy_v2");
 auto ctx_sync=sym<decltype(&cuCtxSynchronize)>(h,"cuCtxSynchronize");
 auto up=sym<decltype(&cuMemcpyHtoDAsync)>(h,"cuMemcpyHtoDAsync_v2");
 auto down=sym<decltype(&cuMemcpyDtoHAsync)>(h,"cuMemcpyDtoHAsync_v2");
 CUcontext ctx=nullptr; CUdeviceptr d=0; void *a=nullptr,*b=nullptr;
 CUstream s1=nullptr,s2=nullptr;CUevent e1=nullptr,e2=nullptr;int rc=0;
 constexpr std::size_t N=1024*1024;
 try{CUdevice dev;int major,minor;ok(init(0),"init");ok(get(&dev,0),"device");
 ok(attr(&major,CU_DEVICE_ATTRIBUTE_COMPUTE_CAPABILITY_MAJOR,dev),"major");
 ok(attr(&minor,CU_DEVICE_ATTRIBUTE_COMPUTE_CAPABILITY_MINOR,dev),"minor");
 if(major!=7||minor!=0)throw std::runtime_error("not sm70");
 ok(create(&ctx,0,dev),"context");ok(alloc(&d,N),"alloc");
 ok(host(&a,N,0),"host a");ok(host(&b,N,0),"host b");
 ok(stream(&s1,CU_STREAM_NON_BLOCKING),"stream1");ok(stream(&s2,CU_STREAM_NON_BLOCKING),"stream2");
 ok(event(&e1,CU_EVENT_DISABLE_TIMING),"event1");ok(event(&e2,CU_EVENT_DISABLE_TIMING),"event2");
 auto* p=static_cast<std::uint8_t*>(a);for(std::size_t i=0;i<N;i++)p[i]=static_cast<std::uint8_t>((i*29+i/251)%256);
 std::memset(b,0,N);ok(up(d,a,N,s1),"H2D");ok(record(e1,s1),"record1");ok(wait(s2,e1,0),"wait1");ok(down(b,d,N,s2),"D2H");ok(record(e2,s2),"record2");ok(sync(e2),"sync2");
 if(std::memcmp(a,b,N))throw std::runtime_error("mismatch");
 std::printf("SM=%d%d CUDA_HEADER_VERSION=%d EXACT_BYTES=%zu\n",major,minor,CUDA_VERSION,N);
 }catch(const std::exception& e){std::fprintf(stderr,"FAIL %s\n",e.what());rc=1;}
 auto clean=[&](CUresult r,const char* n){std::printf("cleanup %s=%d\n",n,int(r));if(r!=CUDA_SUCCESS)rc=1;};
 if(ctx){auto r=ctx_sync();clean(r,"ctx_sync");
 if(r==CUDA_SUCCESS){if(e1)clean(event_destroy(e1),"event1");if(e2)clean(event_destroy(e2),"event2");if(s1)clean(stream_destroy(s1),"stream1");if(s2)clean(stream_destroy(s2),"stream2");if(d)clean(free_d(d),"device");if(a)clean(free_h(a),"host1");if(b)clean(free_h(b),"host2");}
 clean(destroy(ctx),"context");}
 dlclose(h);if(!rc)std::puts("NATIVE_DRIVER_PREFLIGHT_PASS");return rc;
}
