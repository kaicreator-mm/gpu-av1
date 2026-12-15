#!/usr/bin/env python3
"""Private trace patch: bounded real square DCT residual/output pairs.
Apply only once to the A02 private source. Does not replace native dispatch.
"""
from pathlib import Path
import sys
p=Path(sys.argv[1])/"Source/Lib/Codec/transforms.c";s=p.read_text()
a="EbErrorType svt_aom_estimate_transform("
assert s.count(a)==1 and "r9_tx_original" not in s
s=s.replace(a,"static EbErrorType r9_tx_original(",1)
a="// PF_N4"
assert s.count(a)==1
wrapper=r'''
#include <stdatomic.h>
#include <pthread.h>
#include <stdio.h>
static pthread_once_t r9_tx_once=PTHREAD_ONCE_INIT;
static _Atomic uint64_t r9_tx_counts[4][4];
static FILE *r9_tx_file;
static void r9_tx_open(void){
 const char *p=getenv("R9_TX_FILE");if(p){r9_tx_file=fopen(p,"wbx");if(!r9_tx_file)abort();}
}
static void r9_tx_put(const void*p,size_t n){if(fwrite(p,1,n,r9_tx_file)!=n)abort();}
EbErrorType svt_aom_estimate_transform(int16_t *residual_buffer,uint32_t residual_stride,int32_t *coeff_buffer,
 uint32_t coeff_stride,TxSize transform_size,uint64_t *three_quad_energy,uint32_t bit_depth,TxType transform_type,
 PlaneType component_type,EB_TRANS_COEFF_SHAPE trans_coeff_shape){
 pthread_once(&r9_tx_once,r9_tx_open);
 unsigned sz=transform_size,shape=trans_coeff_shape,n=0;uint64_t id=0;int take=0;int16_t r[1024];
 if(r9_tx_file&&bit_depth==8&&transform_type==DCT_DCT&&sz<4&&shape<4){
  n=4u<<sz;id=atomic_fetch_add(&r9_tx_counts[sz][shape],1);
  take=id<32||(id%128==0&&id/128<96);
  if(take)for(unsigned y=0;y<n;y++)memcpy(r+y*n,residual_buffer+y*residual_stride,n*2);
 }
 EbErrorType rc=r9_tx_original(residual_buffer,residual_stride,coeff_buffer,coeff_stride,transform_size,three_quad_energy,bit_depth,transform_type,component_type,trans_coeff_shape);
 if(take&&rc==EB_ErrorNone){
  uint32_t h[]={0x54583932u,1,sz,shape,n,component_type,residual_stride,coeff_stride};
  flockfile(r9_tx_file);r9_tx_put(&id,8);r9_tx_put(h,sizeof(h));r9_tx_put(r,n*n*2);r9_tx_put(coeff_buffer,n*n*4);funlockfile(r9_tx_file);
 }
 return rc;
}
__attribute__((destructor))static void r9_tx_close(void){
 if(r9_tx_file){
  uint32_t magic=0x544f544cu;uint64_t total[16];
  for(unsigned i=0;i<4;i++)for(unsigned j=0;j<4;j++)total[i*4+j]=atomic_load(&r9_tx_counts[i][j]);
  r9_tx_put(&magic,4);r9_tx_put(total,sizeof(total));if(fclose(r9_tx_file))abort();
 }
}
'''
s=s.replace(a,wrapper+'\n'+a);p.write_text(s);print("SQUARE_DCT_CAPTURE_PATCH_OK")
