#!/usr/bin/env python3
"""Capture bounded actual 8-bit quantize -> RDOQ -> entropy context inputs/outputs."""
from pathlib import Path
import sys
p=Path(sys.argv[1])/"Source/Lib/Codec/full_loop.c";s=p.read_text()
anchor="uint8_t svt_aom_quantize_inv_quantize("
assert s.count(anchor)==1 and "r9_fuse_capture" not in s
helper=r'''
static _Atomic uint64_t r9_fuse_count;
static pthread_once_t r9_fuse_once=PTHREAD_ONCE_INIT;
static FILE *r9_fuse_file;
static void r9_fuse_open(void){
 const char *p=getenv("R9_FUSE_FILE");if(p){r9_fuse_file=fopen(p,"wbx");if(!r9_fuse_file)abort();}
}
static void r9_fuse_write(const void*p,size_t n){if(fwrite(p,1,n,r9_fuse_file)!=n)abort();}
__attribute__((destructor)) static void r9_fuse_close(void){if(r9_fuse_file&&fclose(r9_fuse_file))abort();}
'''
s=s.replace(anchor,helper+'\n'+anchor)
a="    if (perform_rdoq && ((!component_type && ctx->rdoq_ctrls.fp_q_y) || (component_type && ctx->rdoq_ctrls.fp_q_uv))) {"
assert s.count(a)==1
capture=r'''
    pthread_once(&r9_fuse_once,r9_fuse_open);
    int r9_fuse_capture=0;uint64_t r9_fuse_id=0;
    uint32_t r9_h[30]={0};int16_t r9_params[14]={0};
    LvMapCoeffCost r9_cost;LvMapEobCost r9_ec;
    if(r9_fuse_file && bit_depth==EB_EIGHT_BIT && !is_encode_pass && !q_matrix && !iq_matrix && perform_rdoq && n_coeffs>0 && n_coeffs<=1024){
      r9_fuse_id=atomic_fetch_add(&r9_fuse_count,1);
      r9_fuse_capture=r9_fuse_id<32 || (r9_fuse_id%128==0 && r9_fuse_id/128<224);
      if(r9_fuse_capture){
       int pl=component_type==COMPONENT_LUMA?0:1;
       int fast=(ctx->rdoq_ctrls.eob_fast_y_inter&&is_inter&&!pl)||(ctx->rdoq_ctrls.eob_fast_y_intra&&!is_inter&&!pl)||(ctx->rdoq_ctrls.eob_fast_uv_inter&&is_inter&&pl)||(ctx->rdoq_ctrls.eob_fast_uv_intra&&!is_inter&&pl);
       uint32_t h[]={0x46553931u,1,n_coeffs,0,0,txsize,tx_type,pl,is_inter,fast,scs->vq_ctrls.sharpness_ctrls.rdoq,pcs->ppcs->frm_hdr.delta_q_params.delta_q_present,pcs->picture_qp,lambda,(uint32_t)(int32_t)txb_skip_context,(uint32_t)(int32_t)dc_sign_context,ctx->blk_geom->sq_size,ctx->rdoq_ctrls.early_exit_th,ctx->sb_ptr->qindex,qparam.log_scale,(!component_type&&ctx->rdoq_ctrls.fp_q_y)||(component_type&&ctx->rdoq_ctrls.fp_q_uv),ctx->rdoq_ctrls.eob_th,ctx->rdoq_ctrls.eob_fast_th,tx_size_wide[txsize]*tx_size_high[txsize],ctx->rate_est_ctrls.update_skip_ctx_dc_sign_ctx,sizeof(r9_cost),sizeof(r9_ec),0,0,0};
       memcpy(r9_h,h,sizeof(h));
       const int16_t* tabs[]={candidate_plane.zbin_qtx,candidate_plane.round_qtx,candidate_plane.quant_qtx,candidate_plane.quant_shift_qtx,candidate_plane.round_fp_qtx,candidate_plane.quant_fp_qtx,candidate_plane.dequant_qtx};
       for(int i=0;i<7;i++)memcpy(r9_params+2*i,tabs[i],4);
       r9_cost=ctx->md_rate_est_ctx->coeff_fac_bits[get_txsize_entropy_ctx_tab[txsize]][pl];
       r9_ec=ctx->md_rate_est_ctx->eob_frac_bits[txsize_log2_minus4[txsize]][pl];
      }
    }
'''
s=s.replace(a,capture+'\n'+a)
a="    if (perform_rdoq && *eob != 0) {\n        int width"
assert s.count(a)==1
s=s.replace(a,"    if(r9_fuse_capture)r9_h[3]=*eob;\n"+a)
a="    if (perform_rdoq && *eob != 0) {\n        // Perform rdoq"
assert s.count(a)==1
s=s.replace(a,"    if(r9_fuse_capture){r9_h[27]=perform_rdoq;r9_h[28]=*eob;}\n"+a)
a="    if (!ctx->rate_est_ctrls.update_skip_ctx_dc_sign_ctx)\n        return 0;\n\n    // Derive cul_level\n    return svt_av1_compute_cul_level(scan_order->scan, quant_coeff, eob);"
assert s.count(a)==1
s=s.replace(a,r'''
    uint8_t r9_cul=ctx->rate_est_ctrls.update_skip_ctx_dc_sign_ctx?svt_av1_compute_cul_level(scan_order->scan,quant_coeff,eob):0;
    if(r9_fuse_capture){
      r9_h[4]=*eob;r9_h[29]=r9_cul;
      flockfile(r9_fuse_file);r9_fuse_write(&r9_fuse_id,8);r9_fuse_write(r9_h,sizeof(r9_h));r9_fuse_write(r9_params,sizeof(r9_params));
      r9_fuse_write(coeff,n_coeffs*4);r9_fuse_write(scan_order->scan,n_coeffs*2);r9_fuse_write(&r9_cost,sizeof(r9_cost));r9_fuse_write(&r9_ec,sizeof(r9_ec));r9_fuse_write(quant_coeff,n_coeffs*4);r9_fuse_write(recon_coeff,n_coeffs*4);funlockfile(r9_fuse_file);
    }
    return r9_cul;''')
p.write_text(s);print("FUSED_CAPTURE_PATCH_OK")
