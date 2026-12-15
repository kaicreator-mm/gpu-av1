#!/usr/bin/env python3
"""Opt-in native CPU fallback rather than scalar diagnostic replacement."""
from pathlib import Path
import sys
d=Path(sys.argv[1])/"Source/Lib/Codec"
p=d/"motion_estimation.c";s=p.read_text()
a="static void r9_me_live_init(void){";assert s.count(a)==1
s=s.replace(a,"static int r9_direct_fallback;\n"+a+'\n const char*df=getenv("R9_NATIVE_FALLBACK");r9_direct_fallback=df&&strcmp(df,"1")==0;')
a="if(!r9_hme_call||type!=ME_OPEN_LOOP)";assert s.count(a)==1;s=s.replace(a,"if(!r9_hme_call||r9_direct_fallback||type!=ME_OPEN_LOOP)")
a="if(rc==1)rc=r9_mapped_call?";assert s.count(a)==1;s=s.replace(a,"if(rc==1&&r9_direct_fallback){for(unsigned i=0;i<n;i++)status[i]=1;rc=0;}\n else "+a)
a="if(rc==1)rc=r9_full_call(&j,prior,out);";assert s.count(a)==1;s=s.replace(a,"if(rc==1&&!r9_direct_fallback)rc=r9_full_call(&j,prior,out);")
p.write_text(s)
p=d/"full_loop.c";s=p.read_text()
a="static void r9_rdoq_live_init(void){" 
if a not in s:
 # exact loader name in pinned source
 a="static void r9_rdoq_init(void){"
assert s.count(a)==1
s=s.replace(a,"static int r9_rdoq_direct_fallback;\n"+a+'\n const char*df=getenv("R9_NATIVE_FALLBACK");r9_rdoq_direct_fallback=df&&strcmp(df,"1")==0;')
a="if(rc==1)rc=r9_rdoq_call(";assert s.count(a)==1;s=s.replace(a,"if(rc==1&&!r9_rdoq_direct_fallback)rc=r9_rdoq_call(")
p.write_text(s)
print("R9_NATIVE_FALLBACK_PATCH_OK")
