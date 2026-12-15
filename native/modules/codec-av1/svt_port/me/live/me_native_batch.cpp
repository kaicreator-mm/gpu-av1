#include "me_native_abi.h"
// Batch boundary is supplied by native owner. Each unsupported member is
// explicitly reported; no retention, no per-call device launch.
extern "C" int r9_me_hme_batch_v1(const R9HmeV1*jobs,uint32_t n,R9HmeOutV1*out,int32_t*status){
 if(!jobs||!out||!status||!n||n>16)return -1;
 for(uint32_t i=0;i<n;++i){status[i]=r9_me_hme_v1(jobs+i,out+i);if(status[i]<0)return -1;}
 return 0;
}
