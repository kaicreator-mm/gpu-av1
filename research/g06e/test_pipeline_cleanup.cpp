// Mock only the teardown API boundary, not any physical CUDA fault.
#include <cuda.h>
#include <cassert>
#include <vector>
#include <string>
static std::vector<std::string> calls;
static int scenario;
static CUresult m_sync(){calls.push_back("sync");return scenario==0?CUDA_ERROR_UNKNOWN:CUDA_SUCCESS;}
static CUresult m_destroy(CUcontext){calls.push_back("destroy");return scenario==0?CUDA_ERROR_UNKNOWN:CUDA_SUCCESS;}
static CUresult m_event(CUevent){calls.push_back("event");return CUDA_ERROR_INVALID_HANDLE;}
static CUresult m_stream(CUstream){calls.push_back("stream");return CUDA_SUCCESS;}
static CUresult m_mem(CUdeviceptr){calls.push_back("device");return CUDA_ERROR_INVALID_VALUE;}
static CUresult m_host(void*){calls.push_back("host");return CUDA_SUCCESS;}
static CUresult m_module(CUmodule){calls.push_back("module");return CUDA_SUCCESS;}
#undef cuCtxSynchronize
#undef cuCtxDestroy
#undef cuEventDestroy
#undef cuStreamDestroy
#undef cuMemFree
#undef cuMemFreeHost
#undef cuModuleUnload
#define cuCtxSynchronize m_sync
#define cuCtxDestroy m_destroy
#define cuEventDestroy m_event
#define cuStreamDestroy m_stream
#define cuMemFree m_mem
#define cuMemFreeHost m_host
#define cuModuleUnload m_module
#define main pipeline_original_main
#include "pipeline.cpp"
#undef main
int main(){
 for(scenario=0;scenario<2;scenario++){
  calls.clear();Engine e;e.ctx=reinterpret_cast<CUcontext>(1);e.planes=1;e.mod=reinterpret_cast<CUmodule>(1);
  e.slots[0].ev[0]=reinterpret_cast<CUevent>(1);e.slots[0].up=reinterpret_cast<CUstream>(1);
  e.slots[0].di=1;e.slots[0].desc=reinterpret_cast<D*>(1);e.slots[0].phase=Slot::INFLIGHT;
  e.close();assert(e.closed&&e.errors.size()>=2);
  if(scenario==0){assert(!e.drained&&!e.destroyed&&e.cleanup_attempts==2);assert((calls==std::vector<std::string>{"sync","destroy"}));}
  else{assert(e.drained&&e.destroyed&&e.cleanup_attempts==8);assert((calls==std::vector<std::string>{"sync","event","stream","device","host","device","module","destroy"}));assert(e.errors.size()==3);}
  auto count=calls.size();e.close();assert(calls.size()==count);
 }
 std::puts("E03_MOCK_CLEANUP_PASS 2 compounded cases; no physical GPU faults");
}
