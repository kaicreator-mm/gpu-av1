#!/usr/bin/env python3
"""Explicit adjacent transform/quantize owner; never defer across SATD."""
from pathlib import Path
import re,sys
d=Path(sys.argv[1])/"Source/Lib/Codec"
p=d/"full_loop.c";s=p.read_text()
a='static _Atomic uint64_t r9_fused_used,r9_fused_checked,r9_fused_coeffs;'
s=s.replace(a,a+'''
static int (*r9_residual_call)(const R9FuseJobV1*,const R9QuantV1*,const int16_t*,uint32_t,uint32_t,uint32_t,int32_t*,int32_t*,int32_t*,const int16_t*,const void*,uint32_t,const void*,uint32_t,R9FuseOutV1*);
static _Atomic uint64_t r9_residual_used,r9_residual_checked,r9_residual_eligible;
''')
a='  r9_rdoq_device_call=NULL;';s=s.replace(a,a+'''
  const char*r=getenv("R9_RESIDUAL_LIVE");if(r&&strcmp(r,"1")==0){
   r9_residual_call=(int(*)(const R9FuseJobV1*,const R9QuantV1*,const int16_t*,uint32_t,uint32_t,uint32_t,int32_t*,int32_t*,int32_t*,const int16_t*,const void*,uint32_t,const void*,uint32_t,R9FuseOutV1*))dlsym(h,"r9_residual_device_v1");
   if(!r9_residual_call)abort();
  }
''')
a=' if(r9_fused_call)fprintf';s=s.replace(a,''' if(r9_residual_call)fprintf(stderr,"R9_RESIDUAL_LIVE eligible=%" PRIu64 " selected=%" PRIu64 " checked=%" PRIu64 "\\n",atomic_load(&r9_residual_eligible),atomic_load(&r9_residual_used),atomic_load(&r9_residual_checked));
'''+a,1)
m=re.search(r'uint8_t svt_aom_quantize_inv_quantize\((.*?)\) \{',s,re.S);assert m
sig=m.group(1)
extra='int16_t *r9_residual,uint32_t r9_stride,uint64_t *r9_energy,EB_TRANS_COEFF_SHAPE r9_shape'
s=s[:m.start()]+'static uint8_t r9_quantize_impl('+sig+', '+extra+') {'+s[m.end():]
# Only adjacent explicit owner calls can defer. Other callers pass NULL.
a='    if (perform_rdoq && ctx->rdoq_ctrls.satd_factor != ((uint8_t)~0)) {'
assert s.count(a)==1
s=s.replace(a,'''    pthread_once(&r9_rdoq_once,r9_rdoq_init);
    int r9_defer=r9_residual&&r9_residual_call&&perform_rdoq&&ctx->rdoq_ctrls.satd_factor==(uint8_t)~0&&
      bit_depth==EB_EIGHT_BIT&&!is_encode_pass&&!q_matrix&&!iq_matrix&&!is_inter&&component_type==COMPONENT_LUMA&&tx_type==DCT_DCT&&
      (txsize==TX_16X16||txsize==TX_32X32)&&r9_shape==DEFAULT_SHAPE;
    if(r9_defer)atomic_fetch_add(&r9_residual_eligible,1);
    if(r9_residual&&!r9_defer)svt_aom_estimate_transform(r9_residual,r9_stride,coeff,NOT_USED_VALUE,txsize,r9_energy,bit_depth,tx_type,PLANE_TYPE_Y,r9_shape);
'''+a)
s=s.replace('TranLow r9_fused_q[1024],r9_fused_d[1024];','TranLow r9_fused_q[1024],r9_fused_d[1024],r9_residual_c[1024];')
a='      int rc=r9_fused_call(&j,&p,coeff,r9_fused_q,r9_fused_d,scan_order->scan,cost,sizeof(*cost),ec,sizeof(*ec),&r9_fused_out);'
assert s.count(a)==1
s=s.replace(a,'''      int rc=r9_defer?r9_residual_call(&j,&p,r9_residual,r9_stride,tx_size_wide[txsize],r9_shape,r9_residual_c,r9_fused_q,r9_fused_d,scan_order->scan,cost,sizeof(*cost),ec,sizeof(*ec),&r9_fused_out):
       (r9_residual_call?1:r9_fused_call(&j,&p,coeff,r9_fused_q,r9_fused_d,scan_order->scan,cost,sizeof(*cost),ec,sizeof(*ec),&r9_fused_out));
      if(r9_defer&&rc==0){
       atomic_fetch_add(&r9_residual_used,1);
       if(r9_rdoq_verify){
        svt_aom_estimate_transform(r9_residual,r9_stride,coeff,NOT_USED_VALUE,txsize,r9_energy,bit_depth,tx_type,PLANE_TYPE_Y,r9_shape);
        if(memcmp(coeff,r9_residual_c,n_coeffs*4))abort();
       }else memcpy(coeff,r9_residual_c,n_coeffs*4);
      }
''')
a='    pthread_once(&r9_fuse_once,r9_fuse_open);'
s=s.replace(a,'''    if(r9_defer&&!r9_fused_check)svt_aom_estimate_transform(r9_residual,r9_stride,coeff,NOT_USED_VALUE,txsize,r9_energy,bit_depth,tx_type,PLANE_TYPE_Y,r9_shape);
'''+a)
s=s.replace('atomic_fetch_add(&r9_fused_checked,1);','atomic_fetch_add(&r9_fused_checked,1);if(r9_defer)atomic_fetch_add(&r9_residual_checked,1);')
a='\\nvoid svt_aom_inv_transform_recon_wrapper';a=a.replace('\\n','\n')
assert s.count(a)==1
args='pcs,ctx,coeff,quant_coeff,recon_coeff,qindex,segmentation_qp_offset,txsize,eob,component_type,bit_depth,tx_type,txb_skip_context,dc_sign_context,pred_mode,lambda,is_encode_pass'
s=s.replace(a,'\nuint8_t svt_aom_quantize_inv_quantize('+sig+'){return r9_quantize_impl('+args+',NULL,0,NULL,DEFAULT_SHAPE);}\nuint8_t r9_residual_quantize('+sig+', '+extra+'){return r9_quantize_impl('+args+',r9_residual,r9_stride,r9_energy,r9_shape);}\n'+a)
p.write_text(s)
p=d/"product_coding_loop.c";s=p.read_text()
# Only two adjacent luma sites, no intervening SATD/search decision.
pat=r'svt_aom_estimate_transform\((&\(\(\(int16_t \*\)cand_bf->residual->buffer_y\)\[(?:loc->blk_origin_index|txb_origin_index)\]\)),\s*cand_bf->residual->stride_y,\s*(&\(\(\(int32_t \*\)ctx->tx_coeffs->buffer_y\)\[(?:0|txb_1d_offset)\]\)),\s*NOT_USED_VALUE,\s*tx_size,\s*&ctx->three_quad_energy,\s*ctx->hbd_md \? EB_TEN_BIT : EB_EIGHT_BIT,\s*(?:DCT_DCT|tx_type),\s*PLANE_TYPE_Y,\s*pf_shape\);\s*(cand_bf->quant_dc.y\[(?:0|txb_itr)\]\s*=\s*)svt_aom_quantize_inv_quantize\((.*?)\bFALSE\);'
def sub(m):
 assert m.group(2) in m.group(4)
 return m.group(3)+'r9_residual_quantize('+m.group(4)+'FALSE,'+m.group(1)+',cand_bf->residual->stride_y,&ctx->three_quad_energy,pf_shape);'
s,n=re.subn(pat,sub,s,flags=re.S);assert n==2,n
i=s.index('r9_residual_quantize(')
# insert prototype after includes at the first function use boundary via existing declaration at file scope
# full_loop.h is not the declaring header in all SVT builds; put explicit extern near top after includes.
matches=list(re.finditer(r'^#include[^\n]*\n',s[:i],re.M));assert matches
pos=matches[-1].end()
s=s[:pos]+'\nextern uint8_t r9_residual_quantize('+sig+', '+extra+');\n'+s[pos:]
p.write_text(s)
print("R9_EXPLICIT_RESIDUAL_OWNER_PATCH_OK")
