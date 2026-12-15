#!/usr/bin/env python3
"""Portable square DCT-DCT kernels derived from the verified SVT 2.3.0 archive.
No native strategy changes. Callers must validate size, shape, bit depth and owner.
"""
from pathlib import Path
import re,sys
root=Path(sys.argv[1]);f=(root/'transforms.c').read_text();i=(root/'inv_transforms.c').read_text()
def fn(name):
 m=re.search(r'(?m)^void '+name+r'\(',f);assert m,name
 a=f.index('{',m.start());b=a+1;d=1
 while d:
  d+=(f[b]=='{')-(f[b]=='}');b+=1
 return f[m.start():b].replace('void '+name,'R9_TX_FN void '+name,1)
m=re.search(r'(?m)^const int32_t svt_aom_eb_av1_cospi_arr_data\[7\]\[64\]\s*=\s*\{',i);assert m
table=i[m.start():i.index('};',m.end())+2].replace('const int32_t','R9_TX_TABLE int32_t',1)
pre=r'''// Derived from SVT-AV1 2.3.0 transforms.c and inv_transforms.c.
// Copyright(c) 2019 Intel Corporation; Copyright(c) 2016 Alliance for Open Media.
// BSD 2 Clause License and Alliance for Open Media Patent License 1.0 apply.
#pragma once
#ifdef __CUDACC__
#define R9_TX_FN __device__ __forceinline__
#define R9_TX_TABLE static __device__ const
#else
#include <stdint.h>
#define R9_TX_FN inline
#define R9_TX_TABLE static const
#endif
namespace r9tx {
'''
helper=r'''
R9_TX_FN const int32_t* cospi_arr(int32_t n){return svt_aom_eb_av1_cospi_arr_data[n-10];}
R9_TX_FN int32_t half_btf(int32_t w0,int32_t in0,int32_t w1,int32_t in1,int bit){
 return int32_t((int64_t(w0)*in0+int64_t(w1)*in1+(1LL<<(bit-1)))>>bit);
}
'''
parts=[pre,table,helper]
for n in (4,8,16,32):
 for suffix in ('','_N2','_N4'):parts.append(fn(f'svt_av1_fdct{n}_new{suffix}'))
dispatch='R9_TX_FN void one_d(int n,int shape,const int32_t* in,int32_t*out,int bit){\n int8_t range[12]={};\n switch(n){\n'
for n in (4,8,16,32):
 dispatch+=f'case {n}: if(shape==0)svt_av1_fdct{n}_new(in,out,bit,range); else if(shape==1)svt_av1_fdct{n}_new_N2(in,out,bit,range);else svt_av1_fdct{n}_new_N4(in,out,bit,range);break;\n'
dispatch+='}}\n'
parts.append(dispatch)
parts.append(r'''
// Square DCT_DCT 8-bit only, contiguous n*n result in native scalar raster order.
// Shape 0 full, 1 N2, 2 N4, 3 ONLY_DC. Caller rejects other shapes/types.
// Scratch is explicitly supplied (n*n words), not a second allocator.
R9_TX_FN void transform(const int16_t*res,uint32_t stride,int n,int shape,int32_t*out,int32_t*scratch){
 int32_t in[32],tmp[32];int shape_1d=shape==3?2:shape;
 int keep=n>>shape_1d;
 int cb=n==32?12:13,rb=n>=16?12:13;
 int down=n==4?0:n==8?1:n==16?2:4;
 for(int c=0;c<n;c++){
  for(int r=0;r<n;r++)in[r]=int32_t(res[r*stride+c])*4;
  one_d(n,shape_1d,in,tmp,cb);
  for(int r=0;r<keep;r++)scratch[r*n+c]=down?int32_t((int64_t(tmp[r])+(1LL<<(down-1)))>>down):tmp[r];
 }
 for(int i=0;i<n*n;i++)out[i]=0;
 for(int r=0;r<keep;r++){
  one_d(n,shape_1d,scratch+r*n,tmp,rb);
  for(int c=0;c<keep;c++)out[r*n+c]=tmp[c];
 }
 if(shape==3)for(int i=1;i<n*n;i++)out[i]=0;
}
R9_TX_FN void residual8(const uint8_t*src,uint32_t ss,const uint8_t*pred,uint32_t ps,int n,int16_t*res){
 for(int y=0;y<n;y++)for(int x=0;x<n;x++)res[y*n+x]=int16_t(int(src[y*ss+x])-int(pred[y*ps+x]));
}
} // namespace r9tx
''')
Path('square_dct_generated.hpp').write_text('\n'.join(parts))
print('SQUARE_DCT_GENERATED')
