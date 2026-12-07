#pragma once
#include <cstddef>
#include <cstdint>
#include <dlfcn.h>
#include <stdexcept>
namespace hetero {
// Thin CUDA Driver API table; no CUDA SDK, codec or scheduler dependency.
// Owner controls context, allocation and admitted resource lifetimes.
struct CudaDriver {
    using V=void*;using D=uint64_t;using U=unsigned;using Z=size_t;using I=int;
    V lib{};
    I(*init)(U){};I(*dev)(I*,I){};I(*attr)(I*,I,I){};
    I(*ctx_create)(V*,U,I){};I(*ctx_destroy)(V){};I(*ctx_sync)(){};
    I(*load)(V*,const void*){};I(*unload)(V){};I(*function)(V*,V,const char*){};I(*fn_attr)(I*,I,V){};
    I(*alloc)(D*,Z){};I(*free)(D){};I(*pin)(V*,Z,U){};I(*unpin)(V){};
    I(*stream_create)(V*,U){};I(*stream_destroy)(V){};I(*event_create)(V*,U){};I(*event_destroy)(V){};
    I(*upload)(D,const void*,Z){};I(*h2d)(D,const void*,Z,V){};I(*d2h)(V,D,Z,V){};I(*memset)(D,unsigned char,Z,V){};
    I(*d2d)(D,D,Z,V){};I(*wait_event)(V,V,U){};I(*elapsed)(float*,V,V){};
    I(*launch)(V,U,U,U,U,U,U,U,V,V*,V*){};I(*record)(V,V){};I(*query)(V){};
    template<class F> void bind(F& f,const char* n){f=reinterpret_cast<F>(dlsym(lib,n));if(!f)throw std::runtime_error(n);}
    CudaDriver(){
        lib=dlopen("libcuda.so.1",RTLD_NOW|RTLD_LOCAL);if(!lib)throw std::runtime_error("CUDA driver absent");
        try{
#define B(a,b) bind(a,#b)
            B(init,cuInit);B(dev,cuDeviceGet);B(attr,cuDeviceGetAttribute);
            B(ctx_create,cuCtxCreate_v2);B(ctx_destroy,cuCtxDestroy_v2);B(ctx_sync,cuCtxSynchronize);
            B(load,cuModuleLoadData);B(unload,cuModuleUnload);B(function,cuModuleGetFunction);B(fn_attr,cuFuncGetAttribute);
            B(alloc,cuMemAlloc_v2);B(free,cuMemFree_v2);B(pin,cuMemHostAlloc);B(unpin,cuMemFreeHost);
            B(stream_create,cuStreamCreate);B(stream_destroy,cuStreamDestroy_v2);B(event_create,cuEventCreate);B(event_destroy,cuEventDestroy_v2);
            B(upload,cuMemcpyHtoD_v2);B(h2d,cuMemcpyHtoDAsync_v2);B(d2h,cuMemcpyDtoHAsync_v2);B(memset,cuMemsetD8Async);
            B(d2d,cuMemcpyDtoDAsync_v2);B(wait_event,cuStreamWaitEvent);B(elapsed,cuEventElapsedTime);
            B(launch,cuLaunchKernel);B(record,cuEventRecord);B(query,cuEventQuery);
#undef B
        }catch(...){dlclose(lib);throw;}
    }
    ~CudaDriver(){dlclose(lib);}
    CudaDriver(const CudaDriver&)=delete;
    CudaDriver& operator=(const CudaDriver&)=delete;
};
}
