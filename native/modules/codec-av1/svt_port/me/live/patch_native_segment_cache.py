#!/usr/bin/env python3
"""Diagnostic native segment-scoped residency. Requires live device patch."""
from pathlib import Path
import sys
d=Path(sys.argv[1])/"Source/Lib/Codec"
p=d/"motion_estimation.c";s=p.read_text()
a="static int (*r9_device_call)(const R9HmeArenaGroupV1*,const R9HmeV1*,uint32_t,R9HmeOutV1*,int32_t*);"
assert s.count(a)==1
s=s.replace(a,'''static int (*r9_device_call)(uint64_t,const R9HmeArenaGroupV1*,const R9HmeV1*,uint32_t,R9HmeOutV1*,int32_t*);
static int (*r9_device_end)(uint64_t);
static _Atomic uint64_t r9_scope_seq;
static _Thread_local uint64_t r9_segment_scope;
static _Thread_local int r9_segment_used;
void r9_native_segment_begin(void){
 if(r9_segment_scope)abort();
 r9_segment_scope=atomic_fetch_add(&r9_scope_seq,1)+1;if(!r9_segment_scope)abort();
 r9_segment_used=0;
}
void r9_native_segment_end(void){
 if(r9_segment_used&&(!r9_device_end||r9_device_end(r9_segment_scope)!=0))abort();
 r9_segment_scope=0;r9_segment_used=0;
}
''')
a='    r9_device_call=(int(*)(const R9HmeArenaGroupV1*,const R9HmeV1*,uint32_t,R9HmeOutV1*,int32_t*))dlsym(h,"r9_me_hme_device_v1");'
assert s.count(a)==1
s=s.replace(a,'''    r9_device_call=(int(*)(uint64_t,const R9HmeArenaGroupV1*,const R9HmeV1*,uint32_t,R9HmeOutV1*,int32_t*))dlsym(h,"r9_me_hme_device_scoped_v1");
    r9_device_end=(int(*)(uint64_t))dlsym(h,"r9_me_device_end_scope_v1");
    if(!r9_device_end)abort();''')
a=' int rc=r9_device_call?r9_device_call(&g->arena,jobs,n,out,status):1;'
assert s.count(a)==1
s=s.replace(a,''' int rc=r9_device_call&&r9_segment_scope?r9_device_call(r9_segment_scope,&g->arena,jobs,n,out,status):1;
 if(rc==0)r9_segment_used=1;''')
p.write_text(s)
p=d/"me_process.c";s=p.read_text()
a="extern void r9_native_arena_end(void);";assert s.count(a)==1;s=s.replace(a,a+"\nextern void r9_native_segment_begin(void);\nextern void r9_native_segment_end(void);")
a="                    // 64x64 Block Loop";assert s.count(a)==1;s=s.replace(a,"                    r9_native_segment_begin();\n"+a)
a="                }\n\n                if (scs->in_loop_ois == 0";assert s.count(a)==1;s=s.replace(a,"                    r9_native_segment_end();\n"+a)
p.write_text(s)
print("R9_NATIVE_SEGMENT_CACHE_PATCH_OK")
