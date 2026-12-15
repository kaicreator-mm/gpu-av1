#!/usr/bin/env python3
"""Trace exact SVT 2.3.0 on a private source tree, not the delivered A01 tree.
Bounded metadata + sampled input/output snapshots; native dispatch remains unchanged.
"""
import sys
from pathlib import Path
root=Path(sys.argv[1])/"Source/Lib/Codec"
common=r'''
#include <stdatomic.h>
#include <pthread.h>
#include <time.h>
#include <stdio.h>
#include <stdlib.h>
#include <stdint.h>
#include <string.h>
#include <inttypes.h>
static _Atomic uint64_t r9_seq=0, r9_threads=0;
static _Thread_local uint64_t r9_tid;
static pthread_once_t r9_once=PTHREAD_ONCE_INIT;
static FILE *r9_meta,*r9_snap;
static void r9_init(void){
    const char *dir=getenv("R9_TRACE_DIR");if(!dir)return;
    char p[4096];
    if(snprintf(p,sizeof(p),"%s/%s.csv",dir,R9_TAG)>=(int)sizeof(p))abort();
    r9_meta=fopen(p,"wx");if(!r9_meta)abort();
    if(snprintf(p,sizeof(p),"%s/%s.bin",dir,R9_TAG)>=(int)sizeof(p))abort();
    r9_snap=fopen(p,"wbx");if(!r9_snap)abort();
}
static uint64_t r9_now(void){struct timespec t;clock_gettime(CLOCK_MONOTONIC,&t);return (uint64_t)t.tv_sec*1000000000u+t.tv_nsec;}
static uint64_t r9_id(void){pthread_once(&r9_once,r9_init);if(!r9_tid)r9_tid=atomic_fetch_add(&r9_threads,1)+1;return atomic_fetch_add(&r9_seq,1);}
static int r9_sample(uint64_t id){return id<32 || (id%128==0 && id/128<224);}
static void r9_put(const void *p,size_t n){if(n && fwrite(p,1,n,r9_snap)!=n)abort();}
__attribute__((destructor)) static void r9_finish(void){
    if(r9_meta){fprintf(r9_meta,"TOTAL,%" PRIu64 ",%" PRIu64 "\n",atomic_load(&r9_seq),atomic_load(&r9_threads));if(fclose(r9_meta)||fclose(r9_snap))abort();}
}
'''
me=r'''
static void r9_sad(int site,uint8_t *src,uint32_t ss,uint8_t *ref,uint32_t rs,uint32_t bh,uint32_t bw,uint64_t *sad,int16_t *x,int16_t *y,uint32_t raw,uint8_t skip,int16_t sw,int16_t sh){
    uint64_t id=r9_id();uint8_t *s=NULL,*r=NULL;
    uint32_t sn=0,rn=0;int16_t xi=*x,yi=*y;
    if(r9_snap && r9_sample(id) && bw>0 && bw<=64 && bh>0 && bh<=64 && sw>0 && sw<=512 && sh>0 && sh<=512 && ss>=bw && raw>=bw+(uint32_t)sw-1 && rs>=bw+(uint32_t)sw-1 && ss<=32768 && rs<=32768 && raw<=32768){
        sn=(bh-1)*ss+bw+64;rn=(sh-1)*raw+(bh-1)*rs+sw+bw-1+64;
        if(sn<=4194304 && rn<=4194304){
            s=calloc(1,sn);r=calloc(1,rn);if(!s||!r)abort();
            for(uint32_t a=0;a<bh;a++)memcpy(s+a*ss,src+a*ss,bw);
            for(int b=0;b<sh;b++)for(uint32_t a=0;a<bh;a++)memcpy(r+b*raw+a*rs,ref+b*raw+a*rs,sw+bw-1);
        }
    }
    uint64_t t=r9_now();svt_sad_loop_kernel(src,ss,ref,rs,bh,bw,sad,x,y,raw,skip,sw,sh);uint64_t e=r9_now();
    if(r9_meta && id<500000){
        fprintf(r9_meta,"ME,%" PRIu64 ",%" PRIu64 ",%d,%" PRIu64 ",%" PRIu64 ",%u,%u,%u,%u,%u,%d,%d,%u,%" PRIu64 ",%d,%d,%d\n",id,r9_tid,site,t,e,bw,bh,ss,rs,raw,sw,sh,skip,*sad,*x,*y,s!=NULL);
    }
    if(s){
        uint32_t h[]={0x4d453931u,1,site,ss,rs,raw,bw,bh,(uint32_t)sw,(uint32_t)sh,skip,sn,rn,(uint32_t)(int32_t)xi,(uint32_t)(int32_t)yi,(uint32_t)(int32_t)*x,(uint32_t)(int32_t)*y};
        flockfile(r9_snap);r9_put(&id,sizeof(id));r9_put(h,sizeof(h));r9_put(sad,sizeof(*sad));r9_put(s,sn);r9_put(r,rn);funlockfile(r9_snap);
        free(s);free(r);
    }
}
#define svt_sad_loop_kernel(...) r9_sad(__LINE__,__VA_ARGS__)
'''
for file,tag,anchor in [("motion_estimation.c","me","resize.h"),("pd_process.c","pd","pic_operators.h")]:
 p=root/file;s=p.read_text();a=f'#include "{anchor}"'
 assert s.count(a)==1 and "r9_sad" not in s
 s=s.replace(a,a+'\n#define R9_TAG "'+tag+'"\n'+common+me);p.write_text(s)
p=root/"full_loop.c";s=p.read_text()
assert s.count("static void svt_av1_optimize_b(")==1
start=s.index("static void svt_av1_optimize_b(")
a=s.index("{",start)
sig=s[start:a].strip()
s=s[:start]+s[start:].replace("static void svt_av1_optimize_b(","static void r9_original_optimize_b(",1)
anchor="static INLINE void set_dc_sign("
assert s.count(anchor)==1
wrapper=r'''
{
    uint64_t id=r9_id();
    uint32_t n=av1_get_max_eob(tx_size);
    uint16_t before=*eob;
    int fast=(ctx->rdoq_ctrls.eob_fast_y_inter&&is_inter&&!plane)||(ctx->rdoq_ctrls.eob_fast_y_intra&&!is_inter&&!plane)||(ctx->rdoq_ctrls.eob_fast_uv_inter&&is_inter&&plane)||(ctx->rdoq_ctrls.eob_fast_uv_intra&&!is_inter&&plane);
    int capture=r9_snap&&r9_sample(id)&&n>0&&n<=1024&&before<=n;
    TranLow q0[1024],d0[1024],c0[1024];
    int16_t scan0[1024],dq[2];
    QmVal iq[1024];
    LvMapCoeffCost costs;LvMapEobCost eobcost;
    uint32_t h[]={0x54583931u,1,n,before,0,tx_size,tx_type,(uint32_t)plane,is_inter,(uint32_t)fast,use_sharpness,delta_q_present,picture_qp,lambda,(uint32_t)(int32_t)txb_skip_context,(uint32_t)(int32_t)dc_sign_context,ctx->blk_geom->sq_size,ctx->rdoq_ctrls.early_exit_th,ctx->sb_ptr->qindex,qparam->iqmatrix!=NULL,ctx->rdoq_ctrls.eob_fast_y_inter,ctx->rdoq_ctrls.eob_fast_y_intra,ctx->rdoq_ctrls.eob_fast_uv_inter,ctx->rdoq_ctrls.eob_fast_uv_intra,(uint32_t)sizeof(costs),(uint32_t)sizeof(eobcost),av1_get_tx_scale_tab[tx_size]};
    if(capture){
      memcpy(c0,coeff_ptr,n*sizeof(TranLow));memcpy(q0,qcoeff_ptr,n*sizeof(TranLow));memcpy(d0,dqcoeff_ptr,n*sizeof(TranLow));
      memcpy(scan0,av1_scan_orders[tx_size][tx_type].scan,n*sizeof(int16_t));memcpy(dq,p->dequant_qtx,sizeof(dq));
      if(qparam->iqmatrix)memcpy(iq,qparam->iqmatrix,n*sizeof(QmVal));else memset(iq,0,n*sizeof(QmVal));
      costs=ctx->md_rate_est_ctx->coeff_fac_bits[get_txsize_entropy_ctx_tab[tx_size]][plane];
      eobcost=ctx->md_rate_est_ctx->eob_frac_bits[txsize_log2_minus4[tx_size]][plane];
    }
    uint64_t t=r9_now();
    r9_original_optimize_b(ctx,txb_skip_context,dc_sign_context,coeff_ptr,p,qcoeff_ptr,dqcoeff_ptr,eob,qparam,tx_size,tx_type,is_inter,use_sharpness,delta_q_present,picture_qp,lambda,plane);
    uint64_t e=r9_now();
    if(r9_meta && id<500000)fprintf(r9_meta,"TXB,%" PRIu64 ",%" PRIu64 ",%" PRIu64 ",%" PRIu64 ",%u,%u,%u,%u,%d,%d,%d,%u,%d\n",id,r9_tid,t,e,n,before,*eob,tx_size,tx_type,plane,fast,lambda,capture);
    if(capture){
      h[4]=*eob;flockfile(r9_snap);r9_put(&id,sizeof(id));r9_put(h,sizeof(h));r9_put(c0,n*sizeof(TranLow));r9_put(q0,n*sizeof(TranLow));r9_put(d0,n*sizeof(TranLow));r9_put(scan0,n*sizeof(int16_t));r9_put(dq,sizeof(dq));r9_put(iq,n*sizeof(QmVal));r9_put(&costs,sizeof(costs));r9_put(&eobcost,sizeof(eobcost));r9_put(qcoeff_ptr,n*sizeof(TranLow));r9_put(dqcoeff_ptr,n*sizeof(TranLow));funlockfile(r9_snap);
    }
}
'''
# Insert after original body, so all upstream static helper declarations are visible.
s=s.replace(anchor,'#define R9_TAG "txb"\n'+common+'\n'+sig+'\n'+wrapper+'\n'+anchor)
p.write_text(s)
print("R9_TRACE_PATCH_OK 3 translation units")
