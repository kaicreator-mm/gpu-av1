#!/usr/bin/env python3
"""Attach explicit CPU live-call validation seam to the private A02 trace tree.
Requires prior A02 trace and B01 fullpel capture patches. No CUDA or production route.
"""
from pathlib import Path
import sys
p=Path(sys.argv[1])/"Source/Lib/Codec/motion_estimation.c";s=p.read_text()
a="#define svt_sad_loop_kernel(...) r9_sad(__LINE__,__VA_ARGS__)"
assert s.count(a)==1 and "r9_me_live_init" not in s
live=r'''
#include <dlfcn.h>
#include "me_native_abi.h"
static pthread_once_t r9_me_once=PTHREAD_ONCE_INIT;
static int (*r9_hme_call)(const R9HmeV1*,R9HmeOutV1*);
static int (*r9_full_call)(const R9FullpelV1*,const R9BestV1*,R9BestV1*);
static int r9_me_verify;
static _Atomic uint64_t r9_hme_used,r9_hme_fallback,r9_full_used,r9_full_fallback,r9_hme_checked,r9_full_checked;
static void r9_me_live_init(void){
 const char*p=getenv("R9_ME_CPU_LIB");if(!p||!*p)return;
 void*h=dlopen(p,RTLD_NOW|RTLD_LOCAL);if(!h){fprintf(stderr,"R9 ME dlopen: %s\n",dlerror());abort();}
 uint32_t(*version)(void)=(uint32_t(*)(void))dlsym(h,"r9_me_abi_version");
 r9_hme_call=(int(*)(const R9HmeV1*,R9HmeOutV1*))dlsym(h,"r9_me_hme_v1");
 r9_full_call=(int(*)(const R9FullpelV1*,const R9BestV1*,R9BestV1*))dlsym(h,"r9_me_fullpel_v1");
 if(!version||version()!=1||!r9_hme_call||!r9_full_call){fprintf(stderr,"R9 ME ABI mismatch\n");abort();}
 const char*v=getenv("R9_ME_VERIFY");r9_me_verify=v&&strcmp(v,"1")==0;
}
static void r9_me_live_hme(int type,int site,uint8_t*src,uint32_t ss,uint8_t*ref,uint32_t rs,uint32_t bh,uint32_t bw,uint64_t*sad,int16_t*x,int16_t*y,uint32_t raw,uint8_t skip,int16_t sw,int16_t sh){
 pthread_once(&r9_me_once,r9_me_live_init);
 if(!r9_hme_call||type!=ME_OPEN_LOOP){r9_sad(site,src,ss,ref,rs,bh,bw,sad,x,y,raw,skip,sw,sh);return;}
 if(sw<=0||sh<=0){atomic_fetch_add(&r9_hme_fallback,1);r9_sad(site,src,ss,ref,rs,bh,bw,sad,x,y,raw,skip,sw,sh);return;}
 R9HmeV1 j={src,ref,ss,rs,raw,bw,bh,(uint32_t)sw,(uint32_t)sh,skip,*x,*y};R9HmeOutV1 out;
 int rc=r9_hme_call(&j,&out);
 if(rc==1){atomic_fetch_add(&r9_hme_fallback,1);r9_sad(site,src,ss,ref,rs,bh,bw,sad,x,y,raw,skip,sw,sh);return;}
 if(rc!=0){fprintf(stderr,"R9 HME explicit route failed\n");abort();}
 if(r9_me_verify){r9_sad(site,src,ss,ref,rs,bh,bw,sad,x,y,raw,skip,sw,sh);
  if(out.sad!=*sad||out.x!=*x||out.y!=*y){fprintf(stderr,"R9 HME native mismatch site=%d\n",site);abort();}
  atomic_fetch_add(&r9_hme_checked,1);
 }
 *sad=out.sad;*x=(int16_t)out.x;*y=(int16_t)out.y;atomic_fetch_add(&r9_hme_used,1);
}
#define svt_sad_loop_kernel(...) r9_me_live_hme(me_ctx->me_type,__LINE__,__VA_ARGS__)
__attribute__((destructor)) static void r9_me_live_report(void){
 if(r9_hme_call)fprintf(stderr,"R9_ME_LIVE hme=%" PRIu64 " hme_fallback=%" PRIu64 " hme_checked=%" PRIu64 " fullpel=%" PRIu64 " fullpel_fallback=%" PRIu64 " fullpel_checked=%" PRIu64 "\n",atomic_load(&r9_hme_used),atomic_load(&r9_hme_fallback),atomic_load(&r9_hme_checked),atomic_load(&r9_full_used),atomic_load(&r9_full_fallback),atomic_load(&r9_full_checked));
}
'''
s=s.replace(a,live)
a=" pthread_once(&r9_fullpel_once,r9_fullpel_open);"
assert s.count(a)==1
full=r'''
 pthread_once(&r9_me_once,r9_me_live_init);
 if(r9_full_call&&m->me_type==ME_OPEN_LOOP){
  uint32_t ss=m->b64_src_stride,rs=m->interpolated_full_stride[li][ri];
  const uint8_t*r=m->integer_buffer_ptr[li][ri]+(ME_FILTER_TAP>>1)*(rs+1);
  R9FullpelV1 j={m->b64_src_ptr,r,ss,rs,sw,sh,m->me_search_method==SUB_SAD_SEARCH,ox,oy};
  uint32_t sad[85],mv[85];R9BestV1 prior[85],out[85];r9_fullpel_best(m,sad,mv);
  for(unsigned i=0;i<85;i++)prior[i]=(R9BestV1){sad[i],mv[i]};
  int rc=r9_full_call(&j,prior,out);
  if(rc==0){
   if(r9_me_verify){
    r9_fullpel_original(m,li,ri,ox,oy,sw,sh);r9_fullpel_best(m,sad,mv);
    for(unsigned i=0;i<85;i++)if(out[i].sad!=sad[i]||out[i].mv!=mv[i]){fprintf(stderr,"R9 fullpel native mismatch partition=%u\n",i);abort();}
    atomic_fetch_add(&r9_full_checked,1);
   }
   uint32_t*sp[]={m->p_best_sad_8x8,m->p_best_sad_16x16,m->p_best_sad_32x32,m->p_best_sad_64x64};
   uint32_t*vp[]={m->p_best_mv8x8,m->p_best_mv16x16,m->p_best_mv32x32,m->p_best_mv64x64};
   unsigned sizes[]={64,16,4,1},off=0;
   for(unsigned i=0;i<4;i++){for(unsigned k=0;k<sizes[i];k++){sp[i][k]=out[off+k].sad;vp[i][k]=out[off+k].mv;}off+=sizes[i];}
   atomic_fetch_add(&r9_full_used,1);return;
  }
  if(rc!=1){fprintf(stderr,"R9 fullpel explicit route failed\n");abort();}
  atomic_fetch_add(&r9_full_fallback,1);
 }
'''
s=s.replace(a,full+'\n'+a);p.write_text(s);print("R9_LIVE_ME_PATCH_OK")
