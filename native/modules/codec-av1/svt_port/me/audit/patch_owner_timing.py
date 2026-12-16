"""Private diagnostic timing of the actual native owner bridge.
CPU caller wait and worker service overlap; do not sum as elapsed time.
"""
from pathlib import Path
import sys
def once(s,a,b):
    if s.count(a)!=1: raise ValueError('anchor count: '+a[:80])
    return s.replace(a,b,1)
p=Path(sys.argv[1]);out=Path(sys.argv[2]);s=p.read_text()
s=once(s,'struct Service{','''struct Service{
 using Clock=std::chrono::steady_clock;
 static uint64_t ns(Clock::time_point start){return std::chrono::duration_cast<std::chrono::nanoseconds>(Clock::now()-start).count();}
 uint64_t audit_upload_prepare_ns=0,audit_upload_submit_wait_ns=0,audit_upload_publish_ns=0,
 audit_me_prepare_ns=0,audit_rd_prepare_ns=0,audit_wave_ns=0,audit_publish_ns=0,
 audit_rd_wait_ns=0,audit_hme_wait_ns=0,audit_full_wait_ns=0,audit_retire_wait_ns=0,
 audit_rd_wait_count=0,audit_hme_wait_count=0,audit_full_wait_count=0,audit_retire_wait_count=0;
''')
s=once(s,'  if(arrival_trace){','''  if(limit)std::fprintf(stderr,"R9_OWNER_TIMING upload_prepare_ns=%llu upload_submit_wait_ns=%llu upload_publish_ns=%llu me_prepare_ns=%llu rd_prepare_ns=%llu wave_ns=%llu caller_publish_ns=%llu rd_wait_ns=%llu rd_wait_count=%llu hme_wait_ns=%llu hme_wait_count=%llu full_wait_ns=%llu full_wait_count=%llu retire_wait_ns=%llu retire_wait_count=%llu\\n",
   (unsigned long long)audit_upload_prepare_ns,(unsigned long long)audit_upload_submit_wait_ns,(unsigned long long)audit_upload_publish_ns,(unsigned long long)audit_me_prepare_ns,(unsigned long long)audit_rd_prepare_ns,(unsigned long long)audit_wave_ns,(unsigned long long)audit_publish_ns,(unsigned long long)audit_rd_wait_ns,(unsigned long long)audit_rd_wait_count,(unsigned long long)audit_hme_wait_ns,(unsigned long long)audit_hme_wait_count,(unsigned long long)audit_full_wait_ns,(unsigned long long)audit_full_wait_count,(unsigned long long)audit_retire_wait_ns,(unsigned long long)audit_retire_wait_count);
  if(arrival_trace){''')
s=once(s,'    ++epoch;','    auto audit_start=Clock::now();\n    ++epoch;')
s=once(s,'auto ev=resident->submit(op);','audit_upload_prepare_ns+=ns(audit_start);audit_start=Clock::now();auto ev=resident->submit(op);')
s=once(s,'    auto proof=ev->proof();','    audit_upload_submit_wait_ns+=ns(audit_start);audit_start=Clock::now();\n    auto proof=ev->proof();')
s=once(s,'++uploads;bytes+=a.bytes;','++uploads;bytes+=a.bytes;audit_upload_publish_ns+=ns(audit_start);')
s=once(s,'     std::vector<ReadyMeBatch> me;','     auto audit_me_start=Clock::now();uint64_t audit_upload_before=audit_upload_prepare_ns+audit_upload_submit_wait_ns+audit_upload_publish_ns;\n     std::vector<ReadyMeBatch> me;')
s=once(s,'     auto start=std::chrono::steady_clock::now();','     auto start=Clock::now();\n     if(r&&r->g){auto elapsed=ns(audit_me_start),up=audit_upload_prepare_ns+audit_upload_submit_wait_ns+audit_upload_publish_ns-audit_upload_before;audit_me_prepare_ns+=elapsed>up?elapsed-up:0;}')
s=once(s,'     if(!me.empty()||rd){','     if(count)audit_rd_prepare_ns+=ns(start);\n     auto audit_wave_start=Clock::now();\n     if(!me.empty()||rd){')
s=once(s,'     launches+=me.size();','     if(!me.empty()||rd)audit_wave_ns+=ns(audit_wave_start);\n     launches+=me.size();')
for typ in ['residual','coefficient']:
    a='       need(out.'+('c.size()==n' if typ=='residual' else 'q.size()==n')
    s=once(s,a,'       auto audit_publish_start=Clock::now();\n'+a)
    a='off+=k;}\n      },&'+('res_layout' if typ=='residual' else 'packed')+'));'
    s=once(s,a,'off+=k;}\n       audit_publish_ns+=ns(audit_publish_start);\n      },&'+('res_layout' if typ=='residual' else 'packed')+'));')
for a,kind in [('rd_pending[rd_count++]=&r;','rd'),('++full_selected;accepted(fp_arr);current=&r;','full'),('++selected;accepted(me_arr);current=&r;','hme')]:
    a+='cv.notify_all();cv.wait(l,[&]{return r.done;});return r.rc;'
    s=once(s,a,a.replace('cv.notify_all();','auto t=Clock::now();cv.notify_all();').replace('return r.rc;',f'audit_{kind}_wait_ns+=ns(t);++audit_{kind}_wait_count;return r.rc;'))
s=once(s,'  ++ending;cv.wait','  auto t=Clock::now();++ending;cv.wait')
s=once(s,'--ending;cv.notify_all();return r.rc;','--ending;cv.notify_all();audit_retire_wait_ns+=ns(t);++audit_retire_wait_count;return r.rc;')
out.write_text(s)
