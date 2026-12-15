#!/usr/bin/env python3
"""Private A02 trace tree live RDOQ seam. Explicit CPU diagnostic only."""
from pathlib import Path
import sys
p=Path(sys.argv[1])/"Source/Lib/Codec/full_loop.c";s=p.read_text()
a="static void svt_av1_optimize_b(ModeDecisionContext *ctx,"
assert s.count(a)==1 and "r9_rdoq_init" not in s
helper=r'''
#include <dlfcn.h>
#include "rdoq_native_abi.h"
static pthread_once_t r9_rdoq_once=PTHREAD_ONCE_INIT;
static int (*r9_rdoq_call)(const R9TxbV1*,const int32_t*,int32_t*,int32_t*,uint16_t*,const int16_t*,const int16_t*,const void*,uint32_t,const void*,uint32_t);
static int r9_rdoq_verify;
static _Atomic uint64_t r9_rdoq_used,r9_rdoq_fallback,r9_rdoq_checked,r9_rdoq_eob_changed,r9_rdoq_coeff_count;
static void r9_rdoq_init(void){
 const char*p=getenv("R9_RDOQ_CPU_LIB");if(!p||!*p)return;
 void*h=dlopen(p,RTLD_NOW|RTLD_LOCAL);if(!h){fprintf(stderr,"R9 RDOQ dlopen: %s\n",dlerror());abort();}
 uint32_t(*version)(void)=(uint32_t(*)(void))dlsym(h,"r9_rdoq_abi_version");
 r9_rdoq_call=(int(*)(const R9TxbV1*,const int32_t*,int32_t*,int32_t*,uint16_t*,const int16_t*,const int16_t*,const void*,uint32_t,const void*,uint32_t))dlsym(h,"r9_rdoq_v1");
 if(!version||version()!=1||!r9_rdoq_call){fprintf(stderr,"R9 RDOQ ABI mismatch\n");abort();}
 const char*v=getenv("R9_RDOQ_VERIFY");r9_rdoq_verify=v&&strcmp(v,"1")==0;
}
__attribute__((destructor))static void r9_rdoq_report(void){
 if(r9_rdoq_call)fprintf(stderr,"R9_RDOQ_LIVE selected=%" PRIu64 " fallback=%" PRIu64 " checked=%" PRIu64 " changed_eob=%" PRIu64 " coeffs=%" PRIu64 "\n",atomic_load(&r9_rdoq_used),atomic_load(&r9_rdoq_fallback),atomic_load(&r9_rdoq_checked),atomic_load(&r9_rdoq_eob_changed),atomic_load(&r9_rdoq_coeff_count));
}
'''
s=s.replace(a,helper+'\n'+a,1)
a='    uint64_t t=r9_now();\n    r9_original_optimize_b(ctx,txb_skip_context,dc_sign_context,coeff_ptr,p,qcoeff_ptr,dqcoeff_ptr,eob,qparam,tx_size,tx_type,is_inter,use_sharpness,delta_q_present,picture_qp,lambda,plane);'
assert s.count(a)==1
b=r'''
    pthread_once(&r9_rdoq_once,r9_rdoq_init);
    if(r9_rdoq_call){
      R9TxbV1 j={n,before,tx_size,tx_type,(uint32_t)plane,is_inter,(uint32_t)fast,use_sharpness,delta_q_present,picture_qp,lambda,txb_skip_context,dc_sign_context,ctx->blk_geom->sq_size,ctx->rdoq_ctrls.early_exit_th,ctx->sb_ptr->qindex,qparam->iqmatrix!=NULL,av1_get_tx_scale_tab[tx_size]};
      const LvMapCoeffCost *rcost=&ctx->md_rate_est_ctx->coeff_fac_bits[get_txsize_entropy_ctx_tab[tx_size]][plane];
      const LvMapEobCost *ecost=&ctx->md_rate_est_ctx->eob_frac_bits[txsize_log2_minus4[tx_size]][plane];
      int rc=1;
      if(n>0&&n<=1024&&before<=n){
        TranLow q1[1024],d1[1024];uint16_t e1=before;
        memcpy(q1,qcoeff_ptr,n*sizeof(TranLow));memcpy(d1,dqcoeff_ptr,n*sizeof(TranLow));
        rc=r9_rdoq_call(&j,coeff_ptr,q1,d1,&e1,av1_scan_orders[tx_size][tx_type].scan,p->dequant_qtx,rcost,sizeof(*rcost),ecost,sizeof(*ecost));
        if(rc==0){
          if(r9_rdoq_verify){
            r9_original_optimize_b(ctx,txb_skip_context,dc_sign_context,coeff_ptr,p,qcoeff_ptr,dqcoeff_ptr,eob,qparam,tx_size,tx_type,is_inter,use_sharpness,delta_q_present,picture_qp,lambda,plane);
            if(*eob!=e1||memcmp(qcoeff_ptr,q1,n*sizeof(TranLow))||memcmp(dqcoeff_ptr,d1,n*sizeof(TranLow))){fprintf(stderr,"R9 RDOQ mismatch tx=%d type=%d plane=%d\n",tx_size,tx_type,plane);abort();}
            atomic_fetch_add(&r9_rdoq_checked,1);
          }
          memcpy(qcoeff_ptr,q1,n*sizeof(TranLow));memcpy(dqcoeff_ptr,d1,n*sizeof(TranLow));*eob=e1;
          atomic_fetch_add(&r9_rdoq_used,1);atomic_fetch_add(&r9_rdoq_coeff_count,n);atomic_fetch_add(&r9_rdoq_eob_changed,e1!=before);
          return;
        }
      }
      if(rc!=1){fprintf(stderr,"R9 RDOQ explicit backend error\n");abort();}
      atomic_fetch_add(&r9_rdoq_fallback,1);
    }
'''
s=s.replace(a,b+'\n'+a);p.write_text(s);print("R9_LIVE_RDOQ_PATCH_OK")
