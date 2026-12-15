#!/usr/bin/env python3
"""Explicit bounded physical RDOQ seam using the same ME device DSO/session."""
from pathlib import Path
import sys
p=Path(sys.argv[1])/"Source/Lib/Codec/full_loop.c";s=p.read_text()
a="static int (*r9_rdoq_call)(const R9TxbV1*,const int32_t*,int32_t*,int32_t*,uint16_t*,const int16_t*,const int16_t*,const void*,uint32_t,const void*,uint32_t);"
assert s.count(a)==1
s=s.replace(a,a+"\n"+a.replace("r9_rdoq_call","r9_rdoq_device_call"))
a=' if(!version||version()!=1||!r9_rdoq_call){fprintf(stderr,"R9 RDOQ ABI mismatch\\n");abort();}';assert s.count(a)==1
s=s.replace(a,a+'''
 const char*d=getenv("R9_RDOQ_DEVICE_LIMIT");if(d&&*d){
  r9_rdoq_device_call=(int(*)(const R9TxbV1*,const int32_t*,int32_t*,int32_t*,uint16_t*,const int16_t*,const int16_t*,const void*,uint32_t,const void*,uint32_t))dlsym(h,"r9_rdoq_device_v1");
  if(!r9_rdoq_device_call)abort();
 }
''')
a='        rc=r9_rdoq_call(&j,coeff_ptr,q1,d1,&e1,av1_scan_orders[tx_size][tx_type].scan,p->dequant_qtx,rcost,sizeof(*rcost),ecost,sizeof(*ecost));';assert s.count(a)==1
s=s.replace(a,a.replace('rc=r9_rdoq_call','rc=r9_rdoq_device_call?r9_rdoq_device_call').replace('sizeof(*ecost));','sizeof(*ecost)):1;')+'\n        if(rc==1)'+a.strip())
p.write_text(s);print("R9_RDOQ_PHYSICAL_PATCH_OK")
