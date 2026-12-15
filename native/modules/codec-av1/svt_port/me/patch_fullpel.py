#!/usr/bin/env python3
# B01: bounded actual fullpel input/initial-best/final-best capture. Private trace tree only.
from pathlib import Path
import sys
p=Path(sys.argv[1])/"Source/Lib/Codec/motion_estimation.c"
s=p.read_text();anchor="static void open_loop_me_fullpel_search_sblock("
assert s.count(anchor)==1 and "r9_fullpel_original" not in s
s=s.replace(anchor,"static void r9_fullpel_original(",1)
anchor="// Perform HME Level 0 for one 64x64 block on the given picture"
assert s.count(anchor)==1
wrapper=r'''
static _Atomic uint64_t r9_fullpel_count;
static pthread_once_t r9_fullpel_once=PTHREAD_ONCE_INIT;
static FILE *r9_fullpel_file;
static void r9_fullpel_open(void){
 const char *p=getenv("R9_FULLPEL_FILE");if(p){r9_fullpel_file=fopen(p,"wbx");if(!r9_fullpel_file)abort();}
}
static void r9_fullpel_write(const void *p,size_t n){if(fwrite(p,1,n,r9_fullpel_file)!=n)abort();}
static void r9_fullpel_best(MeContext *m,uint32_t *s,uint32_t *v){
 uint32_t *sp[]={m->p_best_sad_8x8,m->p_best_sad_16x16,m->p_best_sad_32x32,m->p_best_sad_64x64};
 uint32_t *vp[]={m->p_best_mv8x8,m->p_best_mv16x16,m->p_best_mv32x32,m->p_best_mv64x64};
 unsigned sizes[]={64,16,4,1},off=0;
 for(unsigned i=0;i<4;i++){memcpy(s+off,sp[i],sizes[i]*4);memcpy(v+off,vp[i],sizes[i]*4);off+=sizes[i];}
}
static void open_loop_me_fullpel_search_sblock(MeContext *m,uint32_t li,uint32_t ri,int16_t ox,int16_t oy,uint32_t sw,uint32_t sh){
 pthread_once(&r9_fullpel_once,r9_fullpel_open);
 uint64_t id=atomic_fetch_add(&r9_fullpel_count,1);
 int take=r9_fullpel_file&&(id<16||(id%512==0&&id/512<48))&&sw&&sh&&sw<=128&&sh<=128;
 uint32_t s0[85],v0[85],s1[85],v1[85],rw=sw+63,rh=sh+63;uint8_t *src=NULL,*ref=NULL;
 if(take){
  src=calloc(1,4096+8);ref=calloc(1,rw*rh+8);if(!src||!ref)abort();
  uint32_t rs=m->interpolated_full_stride[li][ri];const uint8_t *r=m->integer_buffer_ptr[li][ri]+(ME_FILTER_TAP>>1)*(rs+1);
  for(unsigned y=0;y<64;y++)memcpy(src+y*64,m->b64_src_ptr+y*m->b64_src_stride,64);
  for(unsigned y=0;y<rh;y++)memcpy(ref+y*rw,r+y*rs,rw);
  r9_fullpel_best(m,s0,v0);
 }
 r9_fullpel_original(m,li,ri,ox,oy,sw,sh);
 if(take){
  r9_fullpel_best(m,s1,v1);uint32_t h[]={0x46503931u,1,sw,sh,(uint32_t)(int32_t)ox,(uint32_t)(int32_t)oy,m->me_search_method==SUB_SAD_SEARCH,rw,rh};
  flockfile(r9_fullpel_file);r9_fullpel_write(&id,8);r9_fullpel_write(h,sizeof(h));r9_fullpel_write(s0,sizeof(s0));r9_fullpel_write(v0,sizeof(v0));r9_fullpel_write(s1,sizeof(s1));r9_fullpel_write(v1,sizeof(v1));r9_fullpel_write(src,4096+8);r9_fullpel_write(ref,rw*rh+8);funlockfile(r9_fullpel_file);free(src);free(ref);
 }
}
__attribute__((destructor))static void r9_fullpel_close(void){if(r9_fullpel_file&&fclose(r9_fullpel_file))abort();}
'''
s=s.replace(anchor,wrapper+'\n'+anchor);p.write_text(s)
print("FULLPEL_CAPTURE_PATCH_OK")
