#!/usr/bin/env python3
"""Add live arena view to native group owner; no persistent pointer leases."""
from pathlib import Path
import sys
d=Path(sys.argv[1])/'Source/Lib/Codec'
p=d/'motion_estimation.c';s=p.read_text()
assert 'R9HmeGroup' in s and 'r9_arena_scope' not in s
a='#include "me_native_abi.h"';assert s.count(a)==1;s=s.replace(a,a+'\n#include "me_native_arena.h"')
a='static int (*r9_hme_batch_call)(const R9HmeV1*,uint32_t,R9HmeOutV1*,int32_t*);'
assert s.count(a)==1;s=s.replace(a,a+'\nstatic int (*r9_mapped_call)(const R9HmeArenaGroupV1*,const R9HmeV1*,uint32_t,R9HmeOutV1*,int32_t*);')
a='  if(!r9_hme_batch_call){fprintf(stderr,"R9 HME batch ABI missing\\n");abort();}'
assert s.count(a)==1;s=s.replace(a,a+'''
  const char*m=getenv("R9_ME_MAP");if(m&&strcmp(m,"1")==0){
   r9_mapped_call=(int(*)(const R9HmeArenaGroupV1*,const R9HmeV1*,uint32_t,R9HmeOutV1*,int32_t*))dlsym(h,"r9_me_hme_mapped_v1");
   if(!r9_mapped_call){fprintf(stderr,"R9 mapped ABI missing\\n");abort();}
  }
''')
a='typedef struct {unsigned count;R9HmePending pending[16];} R9HmeGroup;'
assert s.count(a)==1
s=s.replace(a,a.replace('unsigned count;','R9HmeArenaGroupV1 arena;unsigned count;')+'''
typedef struct {EbPictureBufferDesc*src[3];uint64_t picture;uint32_t segment,b64;int active;} R9ArenaScope;
static _Thread_local R9ArenaScope r9_arena_scope;
void r9_native_arena_begin(EbPictureBufferDesc*full,EbPictureBufferDesc*half,EbPictureBufferDesc*quarter,uint64_t picture,uint32_t segment,uint32_t b64){
 r9_arena_scope=(R9ArenaScope){{quarter,half,full},picture,segment,b64,1};
}
void r9_native_arena_end(void){r9_arena_scope=(R9ArenaScope){0};}
static R9ArenaV1 r9_arena_view(EbPictureBufferDesc*p,uint64_t pic,unsigned scale){
 if(!p)return (R9ArenaV1){0};
 return (R9ArenaV1){p->buffer_y,p->luma_size,pic,(uintptr_t)p,p->stride_y,p->width,p->height,scale,p->bit_depth,p->packed_flag};
}
static void r9_group_arena(R9HmeGroup*g,EbPictureBufferDesc*ref,uint64_t picture,unsigned level,unsigned list,unsigned ri){
 if(!r9_arena_scope.active)return;
 R9ArenaScope*o=&r9_arena_scope;unsigned scale=4u>>level;
 g->arena=(R9HmeArenaGroupV1){r9_arena_view(o->src[level],o->picture,scale),r9_arena_view(ref,picture,scale),o->picture,o->segment,o->b64,list,ri};
}
''')
a=' if(r9_hme_batch_call(jobs,n,out,status)!=0)'
assert s.count(a)==1;s=s.replace(a,' if((r9_mapped_call?r9_mapped_call(&g->arena,jobs,n,out,status):r9_hme_batch_call(jobs,n,out,status))!=0)')
# Bind each per-reference group to actual descriptor and picture identity.
a='R9HmeGroup r9_group={0};';assert s.count(a)==3
for level,name in enumerate(('sixteenth_ref_pic','quarter_ref_pic','ref_pic')):
 s=s.replace(a,a.replace('r9_group={0}','r9_group = {0}')+f'\n                r9_group_arena(&r9_group,{name},me_ctx->me_ds_ref_array[list_index][ref_pic_index].picture_number,{level},list_index,ref_pic_index);',1)
p.write_text(s)
p=d/'me_process.c';s=p.read_text()
a='#include "motion_estimation.h"';assert s.count(a)==1;s=s.replace(a,a+'\nextern void r9_native_arena_begin(EbPictureBufferDesc*,EbPictureBufferDesc*,EbPictureBufferDesc*,uint64_t,uint32_t,uint32_t);\nextern void r9_native_arena_end(void);')
a='                            svt_aom_motion_estimation_b64(pcs,'
assert s.count(a)==1
s=s.replace(a,'                            r9_native_arena_begin(input_padded_pic,quarter_picture_ptr,sixteenth_picture_ptr,pcs->picture_number,segment_index,b64_index);\n'+a)
a='                                input_pic);\n\n                            if ((in_results_ptr->task_type'
assert s.count(a)==1;s=s.replace(a,'                                input_pic);\n                            r9_native_arena_end();\n\n                            if ((in_results_ptr->task_type')
p.write_text(s)
print('R9_NATIVE_ARENA_PATCH_OK')
