"""Diagnostic-only instrumentation of the original and extracted optimize_b.
Internal accu_dist is a partial decision accumulator, not final distortion.
"""
from pathlib import Path
import sys
def once(s,a,b):
    if s.count(a)!=1: raise ValueError('anchor count: '+a[:80])
    return s.replace(a,b,1)
def instrument(s,name,emit):
    a=s.index(name); b=s.index('{',a); i=b+1; depth=1
    while depth:
        depth+=(s[i]=='{')-(s[i]=='}'); i+=1
    f=s[a:i]
    f=once(f,'if (skip_cost < non_skip_cost) {\n            return;','if (skip_cost < non_skip_cost) {\n            '+emit(1)+';\n            return;')
    f=once(f,'        if (*eob == 0)\n            return;','        if (*eob == 0) { '+emit(2)+'; return; }')
    f=f[:-1]+'    '+emit(3)+';\n}'
    return s[:a]+f+s[i:]
mode=sys.argv[1]; p=Path(sys.argv[2]); out=Path(sys.argv[3]); s=p.read_text()
if mode=='native':
    name='static void r9_original_optimize_b('
    emit=lambda k: 'r9_rd_audit=(R9RdAudit){'+str(k)+(','+('accu_rate,accu_dist,rdmult' if k==3 else 'eob_cost,0,0'))+'}'
    s=instrument(s,name,emit)
    s=once(s,name,'typedef struct { int phase,rate; int64_t partial_dist,rdmult; } R9RdAudit;\nstatic _Thread_local R9RdAudit r9_rd_audit;\n'+name)
    a='h[4]=*eob;flockfile(r9_snap);'
    s=once(s,a,'h[4]=*eob;flockfile(r9_snap);')
    a='r9_put(dqcoeff_ptr,n*sizeof(TranLow));funlockfile(r9_snap);'
    s=once(s,a,'r9_put(dqcoeff_ptr,n*sizeof(TranLow));r9_put(&r9_rd_audit.phase,4);r9_put(&r9_rd_audit.rate,4);r9_put(&r9_rd_audit.partial_dist,8);r9_put(&r9_rd_audit.rdmult,8);uint8_t cul=svt_av1_compute_cul_level(av1_scan_orders[tx_size][tx_type].scan,qcoeff_ptr,eob);r9_put(&cul,1);funlockfile(r9_snap);')
    s=once(s,'0x54583931u,1,n,before','0x54583931u,2,n,before')
elif mode=='extracted':
    name='R9_FN void optimize('
    emit=lambda k:'*audit=RdAudit{'+str(k)+','+('accu_rate,accu_dist,rdmult' if k==3 else 'eob_cost,0,0')+'}'
    s=instrument(s,name,emit)
    s=once(s,name,'struct RdAudit{int phase,rate;int64_t partial_dist,rdmult;};\n'+name)
    s=once(s,'const LvMapEobCost*txb_eob_costs){','const LvMapEobCost*txb_eob_costs,RdAudit*audit){')
else: raise ValueError(mode)
out.write_text(s)
