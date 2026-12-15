#!/usr/bin/env python3
"""A02 delta on the private A02 trace tree; stage/ownership events only."""
from pathlib import Path
import sys
root=Path(sys.argv[1])/"Source/Lib/Codec"
header=r'''
#ifndef R9_STAGE_TRACE_H
#define R9_STAGE_TRACE_H
#include <stdio.h>
#include <stdint.h>
#include <inttypes.h>
#include <stdlib.h>
#include <time.h>
#include <pthread.h>
#include <stdatomic.h>
static FILE *r9_stage_file;
static pthread_once_t r9_stage_once=PTHREAD_ONCE_INIT;
static _Atomic uint64_t r9_stage_count;
static void r9_stage_open(void){
    const char *dir=getenv("R9_STAGE_DIR");if(!dir)return;
    char p[4096];if(snprintf(p,sizeof(p),"%s/%s.csv",dir,R9_STAGE_TAG)>=(int)sizeof(p))abort();
    r9_stage_file=fopen(p,"wx");if(!r9_stage_file)abort();
}
static uint64_t r9_stage_now(void){struct timespec t;clock_gettime(CLOCK_MONOTONIC,&t);return (uint64_t)t.tv_sec*1000000000u+t.tv_nsec;}
static void r9_stage_at(const char *event,uint64_t t,uint64_t pic,uint64_t a,uint64_t b,uint64_t c,uint64_t d,uint64_t e){
    pthread_once(&r9_stage_once,r9_stage_open);if(!r9_stage_file)return;
    uint64_t id=atomic_fetch_add(&r9_stage_count,1);
    if(id<500000)fprintf(r9_stage_file,"%s,%" PRIu64 ",%" PRIu64 ",%" PRIu64 ",%" PRIu64 ",%" PRIu64 ",%" PRIu64 ",%" PRIu64 ",%" PRIu64 "\n",event,id,t,pic,a,b,c,d,e);
}
#define R9_STAGE(ev,p,a,b,c,d,e) r9_stage_at(ev,r9_stage_now(),p,a,b,c,d,e)
__attribute__((destructor)) static void r9_stage_finish(void){if(r9_stage_file){fprintf(r9_stage_file,"TOTAL,%" PRIu64 "\n",atomic_load(&r9_stage_count));if(fclose(r9_stage_file))abort();}}
#endif
'''
assert not (root/"r9_stage_trace.h").exists()
(root/"r9_stage_trace.h").write_text(header)
def edit(name,tag,anchor,changes):
 p=root/name;s=p.read_text()
 assert s.count(anchor)==1
 s=s.replace(anchor,anchor+'\n#define R9_STAGE_TAG "'+tag+'"\n#include "r9_stage_trace.h"\n')
 for a,b,n in changes:
  assert s.count(a)==n,(name,a,s.count(a),n)
  s=s.replace(a,b)
 p.write_text(s)
edit("pd_process.c","pd_stage",'#include "pic_operators.h"',[
 ("svt_post_full_object(out_results_wrp);",'R9_STAGE("POST",src_pcs->picture_number,out_results->segment_index,out_results->task_type,0,0,0);\n        svt_post_full_object(out_results_wrp);',1),
 ("svt_post_full_object(out_results_wrapper);",'R9_STAGE("POST",pcs->picture_number,out_results->segment_index,out_results->task_type,0,0,0);\n                svt_post_full_object(out_results_wrapper);',2),
 ("pcs->ref_pic_poc_array[list_idx][ref_idx] = ref_poc;",'pcs->ref_pic_poc_array[list_idx][ref_idx] = ref_poc;\n                R9_STAGE("REF_ACQUIRE",pcs->picture_number,list_idx,ref_idx,ref_poc,0,0);',1)
])
edit("me_process.c","me_stage",'#include "enc_mode_config.h"',[
 ("        EB_GET_FULL_OBJECT(me_context_ptr->picture_decision_results_input_fifo_ptr,", "        uint64_t r9_get_start=r9_stage_now();\n        EB_GET_FULL_OBJECT(me_context_ptr->picture_decision_results_input_fifo_ptr,",1),
 ("        SequenceControlSet *scs = pcs->scs;",'        uint64_t r9_got=r9_stage_now(),r9_pic=pcs->picture_number;\n        uint32_t r9_seg=in_results_ptr->segment_index,r9_type=in_results_ptr->task_type;\n        r9_stage_at("GET",r9_got,r9_pic,r9_seg,r9_type,r9_get_start,0,0);\n        SequenceControlSet *scs = pcs->scs;',1),
 ("            svt_release_object(in_results_wrapper_ptr);",'            R9_STAGE("RELEASE_INPUT",r9_pic,r9_seg,r9_type,0,0,0);\n            svt_release_object(in_results_wrapper_ptr);',3),
 ("            svt_post_full_object(out_results_wrapper);",'            R9_STAGE("POST_RESULT",r9_pic,r9_seg,r9_type,0,0,0);\n            svt_post_full_object(out_results_wrapper);',1)
])
edit("motion_estimation.c","sb_stage",'#include "resize.h"',[
 ("    hme_b64(pcs, b64_origin_x, b64_origin_y, me_ctx, input_ptr);",'    uint64_t r9_p=pcs->picture_number,r9_s=r9_stage_now();\n    hme_b64(pcs, b64_origin_x, b64_origin_y, me_ctx, input_ptr);\n    r9_stage_at("HME",r9_stage_now(),r9_p,b64_index,me_ctx->me_type,r9_s,b64_origin_x,b64_origin_y);',1),
 ("    integer_search_b64(pcs, b64_index, b64_origin_x, b64_origin_y, me_ctx, input_ptr);",'    r9_s=r9_stage_now();\n    integer_search_b64(pcs, b64_index, b64_origin_x, b64_origin_y, me_ctx, input_ptr);\n    r9_stage_at("FULLPEL",r9_stage_now(),r9_p,b64_index,me_ctx->me_type,r9_s,b64_origin_x,b64_origin_y);',1),
 ("    return ref_pic_ptr;\n}",'    R9_STAGE("REF_USE",pcs->picture_number,list_index,ref_pic_index,me_ctx->me_ds_ref_array[list_index][ref_pic_index].picture_number,level,me_ctx->me_type);\n    return ref_pic_ptr;\n}',1)
])
edit("reference_object.c","ref_stage",'#include "enc_mode_config.h"',[
 ("                    svt_release_object(pcs->ref_pa_pic_ptr_array[list_index][ref_pic_index]);",'                    R9_STAGE("REF_RELEASE",pcs->picture_number,list_index,ref_pic_index,pcs->ref_pic_poc_array[list_index][ref_pic_index],0,0);\n                    svt_release_object(pcs->ref_pa_pic_ptr_array[list_index][ref_pic_index]);',1),
 ("        svt_release_object(pcs->pa_ref_pic_wrapper);",'        R9_STAGE("OWN_RELEASE",pcs->picture_number,0,0,0,0,0);\n        svt_release_object(pcs->pa_ref_pic_wrapper);',1)
])
# Record the TXB owner at the actual call rather than treating unrelated candidate
# blocks as simultaneously ready. The trace captures owner index and stage kind.
edit("full_loop.c","txb_owner",'#define R9_TAG "txb"',[
 ("        svt_av1_optimize_b(ctx,",'        R9_STAGE("TXB_OWNER",pcs->picture_number,ctx->sb_ptr->index,txsize,tx_type,component_type,is_encode_pass);\n        svt_av1_optimize_b(ctx,',1)
])
print("A02_STAGE_PATCH_OK 5 TUs")
