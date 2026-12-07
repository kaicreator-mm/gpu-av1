"""Explicit bounded fixed inter lookahead layout, not a default ScoreWave."""
from resource_contract import Layout,ScoreVariant,need
from candidate_frontier import validate_wave,pack_validated
import ac_wire as ac

MAX_GROUPS=32
MAX_AC=64
WIDE=ScoreVariant("cuda.sm70.wide_fixed","adaptive_frontier",
    Layout("wide-fixed-sparse16-v1",16*MAX_AC+MAX_GROUPS*(8+128+8192),MAX_AC*(12+4096),MAX_GROUPS,MAX_AC),64,("sm70",),"host_candidate")

def pack_wide(waves,geometry):
    need(type(waves) is tuple and waves and all(type(w) is tuple and w for w in waves),"wide waves")
    w,h=geometry;first=waves[0][0];allreq=[];seen=set();sbs=set()
    for wave in waves:
        validate_wave(wave,ac.scan_for,ac.validate_coeff)
        for r in wave:
            need(r.frame>0 and (r.frame,r.reference_epoch,r.qindex)==(first.frame,first.frame-1,first.qindex),"wide epoch")
            if r.child:
                root=r.child[2];x,y=r.x//2,r.y//2
                need(r.x%2==r.y%2==0 and r.trial==((root,(0,0)),(None,)*4) and r.size==root//2,"wide mandatory coarse child")
            else:
                root=r.trial[0];x,y=r.x,r.y
                need(root in (32,64) and r.trial==(root,(0,0)) and r.size==(root//2 if r.plane else root),"wide mandatory root")
            need(0<=x<w//32 and 0<=y<h//32 and (root==32 or x%2==y%2==0),"wide root geometry")
            sb=(y//2)*(w//64)+x//2;sbs.add(sb)
            need(r.ordinal==r.frame*(w//64)*(h//64)*3+sb*3+r.plane,"wide ordinal")
            identity=(r.frame,r.x,r.y,r.plane,r.ordinal,r.trial,r.child)
            need(identity not in seen,"duplicate wide consumer");seen.add(identity);allreq.append(r)
    count=sum(len(r.vectors) for r in allreq)
    need(len(sbs)<=4 and max(sbs)-min(sbs)<4 and 1<=len(allreq)<=MAX_GROUPS and 1<=count<=MAX_AC,"wide bounds")
    requests=tuple(allreq)
    return requests,pack_validated(requests,ac.scan_for,count,WIDE.layout.max_input,WIDE.layout.max_output)
