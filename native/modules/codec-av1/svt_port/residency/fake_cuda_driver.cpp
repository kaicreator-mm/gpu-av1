// Test-only driver DSO: never load on an actual GPU run.
#include <cstdlib>
#include <cstdint>
#include <cstddef>
#include <cstring>
static int live=0,calls=0,fail_at=0,sync_fail=0,transfer=0,polls=0;
static int take(void**p,size_t n){if(++calls==fail_at)return 2;*p=malloc(n?n:1);if(!*p)return 2;++live;return 0;}
static int drop(void*p){if(!p)return 1;free(p);--live;return 0;}
extern "C"{
void r9_fake_transfer(int t){transfer=t;}
int r9_fake_live(){return live;}void r9_fake_reset(int f){calls=0;fail_at=f;sync_fail=0;}void r9_fake_sync_fail(int f){sync_fail=f;}
int cuInit(unsigned){return 0;}int cuDeviceGet(int*d,int n){*d=n;return 0;}int cuDeviceGetAttribute(int*,int,int){return 0;}
int cuCtxCreate_v2(void**p,unsigned,int){return take(p,1);}int cuCtxDestroy_v2(void*p){return drop(p);}int cuCtxSynchronize(){return sync_fail?719:0;}
int cuModuleLoadData(void**p,const void*){return take(p,1);}int cuModuleUnload(void*p){return drop(p);}int cuModuleGetFunction(void**p,void*m,const char*){*p=m;return 0;}int cuFuncGetAttribute(int*,int,void*){return 0;}
int cuMemAlloc_v2(uint64_t*p,size_t n){void*v=nullptr;int r=take(&v,n);*p=reinterpret_cast<uintptr_t>(v);return r;}
int cuMemFree_v2(uint64_t p){return drop(reinterpret_cast<void*>(p));}int cuMemHostAlloc(void**p,size_t n,unsigned){return take(p,n);}int cuMemFreeHost(void*p){return drop(p);}
int cuStreamCreate(void**p,unsigned){return take(p,1);}int cuStreamDestroy_v2(void*p){return drop(p);}
int cuEventCreate(void**p,unsigned){return take(p,1);}int cuEventDestroy_v2(void*p){return drop(p);}
int cuMemcpyHtoD_v2(uint64_t,const void*,size_t){return 999;}int cuMemcpyHtoDAsync_v2(uint64_t d,const void*s,size_t n,void*){if(!transfer)return 999;memcpy(reinterpret_cast<void*>(d),s,n);return 0;}
int cuMemcpyDtoHAsync_v2(void*,uint64_t,size_t,void*){return 999;}int cuMemsetD8Async(uint64_t,unsigned char,size_t,void*){return 999;}
int cuMemcpyDtoDAsync_v2(uint64_t,uint64_t,size_t,void*){return 999;}int cuStreamWaitEvent(void*,void*,unsigned){return 999;}int cuEventElapsedTime(float*,void*,void*){return 999;}
int cuLaunchKernel(void*,unsigned,unsigned,unsigned,unsigned,unsigned,unsigned,unsigned,void*,void**,void**){return 999;}int cuEventRecord(void*,void*){polls=0;return transfer?0:999;}int cuEventQuery(void*){return transfer?(polls++?0:600):999;}
}
