"""Private diagnostic for native per-reference quadrant readiness.
No new admission, queue wait, or retained native frame references.
"""
from pathlib import Path
import sys

def once(s,a,b):
    if s.count(a)!=1:
        raise ValueError('anchor count: '+a)
    return s.replace(a,b,1)
p=Path(sys.argv[1]); out=Path(sys.argv[2]); s=p.read_text()
s=once(s,'static int r9_direct_fallback;', 'static FILE *r9_ready_audit;\nstatic int r9_direct_fallback;')
s=once(s,'static void r9_me_live_init(void){','''static void r9_me_live_init(void){
 const char*trace=getenv("R9_ME_READY_AUDIT");
 if(trace&&*trace){r9_ready_audit=fopen(trace,"wx");if(!r9_ready_audit)abort();
  fprintf(r9_ready_audit,"scope,picture,segment,b64,list,ref_idx,src_picture,ref_picture,src_desc,ref_desc,scale,src_bytes,ref_bytes,jobs,large_jobs,candidates,begin,end\\n");}
''')
s=once(s,' int rc=r9_device_call&&r9_segment_scope?', ''' uint64_t audit_begin=r9_ready_audit?r9_now():0;
 int rc=r9_device_call&&r9_segment_scope?''')
s=once(s,' g->count=0;\n}', ''' if(r9_ready_audit){
  uint64_t end=r9_now(),candidates=0;unsigned large=0;
  for(unsigned i=0;i<n;++i){uint64_t work=(uint64_t)jobs[i].sw*jobs[i].sh;candidates+=work;large+=work>64;}
  const R9HmeArenaGroupV1*a=&g->arena;
  if(fprintf(r9_ready_audit,"%" PRIu64 ",%" PRIu64 ",%u,%u,%u,%u,%" PRIu64 ",%" PRIu64 ",%" PRIuPTR ",%" PRIuPTR ",%u,%" PRIu64 ",%" PRIu64 ",%u,%u,%" PRIu64 ",%" PRIu64 ",%" PRIu64 "\\n",
   r9_segment_scope,a->owner_picture,a->segment,a->b64,a->list,a->reference,a->src.picture,a->ref.picture,a->src.descriptor,a->ref.descriptor,a->src.scale,a->src.bytes,a->ref.bytes,n,large,candidates,audit_begin,end)<0)abort();
 }
 g->count=0;
}''')
s=once(s,'__attribute__((destructor))static void r9_group_report(void){','''__attribute__((destructor))static void r9_group_report(void){
 if(r9_ready_audit&&fclose(r9_ready_audit))abort();
''')
out.write_text(s)
