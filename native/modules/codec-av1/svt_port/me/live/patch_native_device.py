#!/usr/bin/env python3
"""Private SVT test-only live device API seam; never defaults to device."""
from pathlib import Path
import sys
p=Path(sys.argv[1])/"Source/Lib/Codec/motion_estimation.c";s=p.read_text()
a="static int (*r9_mapped_call)(const R9HmeArenaGroupV1*,const R9HmeV1*,uint32_t,R9HmeOutV1*,int32_t*);"
assert s.count(a)==1 and "r9_device_call" not in s
s=s.replace(a,a+"\n"+a.replace("r9_mapped_call","r9_device_call"))
a='   if(!r9_mapped_call){fprintf(stderr,"R9 mapped ABI missing\\n");abort();}'
assert s.count(a)==1
s=s.replace(a,a+'''
   const char*d=getenv("R9_ME_DEVICE_TEST_LIMIT");if(d&&*d){
    r9_device_call=(int(*)(const R9HmeArenaGroupV1*,const R9HmeV1*,uint32_t,R9HmeOutV1*,int32_t*))dlsym(h,"r9_me_hme_device_v1");
    if(!r9_device_call){fprintf(stderr,"R9 device test ABI missing\\n");abort();}
   }
''')
a=' if((r9_mapped_call?r9_mapped_call(&g->arena,jobs,n,out,status):r9_hme_batch_call(jobs,n,out,status))!=0)'
assert s.count(a)==1
s=s.replace(a,''' int rc=r9_device_call?r9_device_call(&g->arena,jobs,n,out,status):1;
 if(rc==1)rc=r9_mapped_call?r9_mapped_call(&g->arena,jobs,n,out,status):r9_hme_batch_call(jobs,n,out,status);
 if(rc!=0)''')
p.write_text(s);print("R9_NATIVE_DEVICE_TEST_PATCH_OK")
