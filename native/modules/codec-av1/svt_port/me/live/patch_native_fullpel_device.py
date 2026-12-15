#!/usr/bin/env python3
"""Fullpel live mapped physical lane. Requires prior physical HME patch."""
from pathlib import Path
import sys
p=Path(sys.argv[1])/"Source/Lib/Codec/motion_estimation.c";s=p.read_text()
a="static int (*r9_device_end)(uint64_t);";assert s.count(a)==1
s=s.replace(a,a+"\nstatic int (*r9_full_device_call)(uint64_t,const R9HmeArenaGroupV1*,const R9FullpelV1*,const R9BestV1*,R9BestV1*);")
a="    if(!r9_device_end)abort();";assert s.count(a)==1
s=s.replace(a,a+'''
    const char*fl=getenv("R9_ME_FULLPEL_LIMIT");if(fl&&*fl){
     r9_full_device_call=(int(*)(uint64_t,const R9HmeArenaGroupV1*,const R9FullpelV1*,const R9BestV1*,R9BestV1*))dlsym(h,"r9_me_fullpel_device_scoped_v1");
     if(!r9_full_device_call)abort();
    }
''')
a="static void open_loop_me_fullpel_search_sblock(MeContext *m,uint32_t li";assert s.count(a)==1
s=s.replace(a,"static void open_loop_me_fullpel_search_sblock(MeContext *m,EbPictureBufferDesc*ref_pic,uint32_t li")
a="open_loop_me_fullpel_search_sblock(me_ctx,";assert s.count(a)==2;s=s.replace(a,"open_loop_me_fullpel_search_sblock(me_ctx,ref_pic_ptr,")
a="  int rc=r9_full_call(&j,prior,out);";assert s.count(a)==1
s=s.replace(a,'''  int rc=1;
  if(r9_full_device_call&&r9_segment_scope){
   R9HmeGroup group={0};
   r9_group_arena(&group,ref_pic,m->me_ds_ref_array[li][ri].picture_number,2,li,ri);
   rc=r9_full_device_call(r9_segment_scope,&group.arena,&j,prior,out);
   if(rc==0)r9_segment_used=1;
  }
  if(rc==1)rc=r9_full_call(&j,prior,out);''')
p.write_text(s);print("R9_FULLPEL_PHYSICAL_PATCH_OK")
