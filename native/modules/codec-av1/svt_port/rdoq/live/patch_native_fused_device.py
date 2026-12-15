#!/usr/bin/env python3
"""Bounded fused quant/RDOQ seam AFTER native SATD admission. No DCT bypass."""
from pathlib import Path
import sys
p=Path(sys.argv[1])/"Source/Lib/Codec/full_loop.c";s=p.read_text()
a='#include "rdoq_native_abi.h"';assert s.count(a)==1;s=s.replace(a,a+'\n#include "fused_native_abi.h"')
a='static int r9_rdoq_verify;';assert s.count(a)==1
s=s.replace(a,'''static int (*r9_fused_call)(const R9FuseJobV1*,const R9QuantV1*,const int32_t*,int32_t*,int32_t*,const int16_t*,const void*,uint32_t,const void*,uint32_t,R9FuseOutV1*);
static _Atomic uint64_t r9_fused_used,r9_fused_checked,r9_fused_coeffs;
'''+a)
a=' const char*v=getenv("R9_RDOQ_VERIFY");';assert s.count(a)==1
s=s.replace(a,''' const char*f=getenv("R9_FUSED_LIVE");if(f&&strcmp(f,"1")==0){
  r9_fused_call=(int(*)(const R9FuseJobV1*,const R9QuantV1*,const int32_t*,int32_t*,int32_t*,const int16_t*,const void*,uint32_t,const void*,uint32_t,R9FuseOutV1*))dlsym(h,"r9_fused_device_v1");
  if(!r9_fused_call||!r9_rdoq_direct_fallback)abort();
  r9_rdoq_device_call=NULL;
 }
'''+a)
a='__attribute__((destructor))static void r9_rdoq_report(void){';assert s.count(a)==1
s=s.replace(a,a+'''
 if(r9_fused_call)fprintf(stderr,"R9_FUSED_LIVE selected=%" PRIu64 " checked=%" PRIu64 " coeffs=%" PRIu64 "\\n",atomic_load(&r9_fused_used),atomic_load(&r9_fused_checked),atomic_load(&r9_fused_coeffs));
''')
a='    pthread_once(&r9_fuse_once,r9_fuse_open);';assert s.count(a)==1
s=s.replace(a,'''    pthread_once(&r9_rdoq_once,r9_rdoq_init);
    int r9_fused_check=0;R9FuseOutV1 r9_fused_out={0};TranLow r9_fused_q[1024],r9_fused_d[1024];
    if(r9_fused_call&&perform_rdoq&&bit_depth==EB_EIGHT_BIT&&!is_encode_pass&&!q_matrix&&!iq_matrix&&n_coeffs>=256&&n_coeffs<=1024&&!is_inter){
      int pl=component_type==COMPONENT_LUMA?0:1;
      int fast=(ctx->rdoq_ctrls.eob_fast_y_intra&&!pl)||(ctx->rdoq_ctrls.eob_fast_uv_intra&&pl);
      R9FuseJobV1 j={{n_coeffs,0,txsize,tx_type,pl,is_inter,fast,scs->vq_ctrls.sharpness_ctrls.rdoq,pcs->ppcs->frm_hdr.delta_q_params.delta_q_present,pcs->picture_qp,lambda,txb_skip_context,dc_sign_context,ctx->blk_geom->sq_size,ctx->rdoq_ctrls.early_exit_th,ctx->sb_ptr->qindex,0,qparam.log_scale},(!component_type&&ctx->rdoq_ctrls.fp_q_y)||(component_type&&ctx->rdoq_ctrls.fp_q_uv),ctx->rdoq_ctrls.eob_th,ctx->rdoq_ctrls.eob_fast_th,tx_size_wide[txsize]*tx_size_high[txsize],ctx->rate_est_ctrls.update_skip_ctx_dc_sign_ctx};
      R9QuantV1 p;const int16_t*tabs[]={candidate_plane.zbin_qtx,candidate_plane.round_qtx,candidate_plane.quant_qtx,candidate_plane.quant_shift_qtx,candidate_plane.round_fp_qtx,candidate_plane.quant_fp_qtx,candidate_plane.dequant_qtx};
      memcpy(p.zbin,tabs[0],4);memcpy(p.round,tabs[1],4);memcpy(p.quant,tabs[2],4);memcpy(p.qshift,tabs[3],4);memcpy(p.round_fp,tabs[4],4);memcpy(p.quant_fp,tabs[5],4);memcpy(p.dequant,tabs[6],4);
      const LvMapCoeffCost*cost=&ctx->md_rate_est_ctx->coeff_fac_bits[get_txsize_entropy_ctx_tab[txsize]][pl];
      const LvMapEobCost*ec=&ctx->md_rate_est_ctx->eob_frac_bits[txsize_log2_minus4[txsize]][pl];
      int rc=r9_fused_call(&j,&p,coeff,r9_fused_q,r9_fused_d,scan_order->scan,cost,sizeof(*cost),ec,sizeof(*ec),&r9_fused_out);
      if(rc<0)abort();
      if(rc==0){
       atomic_fetch_add(&r9_fused_used,1);atomic_fetch_add(&r9_fused_coeffs,n_coeffs);
       if(!r9_rdoq_verify){memcpy(quant_coeff,r9_fused_q,n_coeffs*4);memcpy(recon_coeff,r9_fused_d,n_coeffs*4);*eob=r9_fused_out.eob;return (uint8_t)r9_fused_out.cul;}
       r9_fused_check=1;
      }
    }

'''+a)
a='    return r9_cul;';assert s.count(a)==1
s=s.replace(a,'''    if(r9_fused_check){
     if(*eob!=r9_fused_out.eob||r9_cul!=r9_fused_out.cul||memcmp(quant_coeff,r9_fused_q,n_coeffs*4)||memcmp(recon_coeff,r9_fused_d,n_coeffs*4)){fprintf(stderr,"R9 fused native mismatch tx=%d type=%d\\n",txsize,tx_type);abort();}
     atomic_fetch_add(&r9_fused_checked,1);
    }
'''+a)
p.write_text(s);print("R9_FUSED_NATIVE_PATCH_OK")
