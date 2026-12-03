#!/usr/bin/env python3
"""Developer H03 design checks; no actual AV1 wire or implementation admission."""
import json
from mv_contract import stack,mode_symbols,component,legal,ZERO
G="GLOBALMV";N="NEWMV"
def ck(v,msg):
    if not v:raise AssertionError(msg)
def values(rows):return [(r["field"],r["value"]) for r in rows]
def decode_component(rows):
    s=rows[0]["value"];cls=rows[1]["value"]
    if cls==0:
        d=rows[2]["value"];fr=rows[3]["value"]
        mag=((d<<3)|(fr<<1)|1)+1
    else:
        d=sum(rows[2+i]["value"]<<i for i in range(cls));fr=rows[2+cls]["value"]
        mag=(2<<(cls+2))+(((d<<3)|(fr<<1)|1)+1)
    return -mag if s else mag
def main():
    checks=0
    for delta in range(-256,257,16):
        if not delta:continue
        for axis in (0,1):
            rows=component(delta,axis)
            ck(decode_component(rows)==delta,"normative read_mv_component inverse")
            ck(rows[-1]["value"]==3 and all(r["context"][1]==axis for r in rows),"integer fr/axis")
            checks+=1
    a=stack({},0,0)
    ck(a["num"]==0 and a["pred"]==ZERO and a["new_ctx"]==0,"initial/reset")
    ck(values(mode_symbols(a,(16,16)))==[
        ("new_mv",0),("mv_joint",3),("mv_sign",0),("mv_class",0),("mv_class0_bit",1),("mv_class0_fr",3),
        ("mv_sign",0),("mv_class",0),("mv_class0_bit",1),("mv_class0_fr",3)],"initial symbols")
    first={(0,0):(N,(16,16))}
    b=stack(first,1,0)
    ck((b["num"],b["new_ctx"],b["weights"],b["pred"])==(1,2,[736],(16,16)),"left-only NEWMV")
    ck(values(mode_symbols(b,(16,16)))==[("new_mv",0),("mv_joint",0)],"same nonzero predictor, joint zero no DRL")
    prefix={(0,0):(G,ZERO),(1,0):(N,(16,16)),(2,0):(G,ZERO),(0,1):(N,(16,0))}
    c=stack(prefix,1,1)
    ck((c["num"],c["new_ctx"],c["weights"],c["stack"],c["drl"])==
       (3,4,[736,736,648],[(16,16),(16,0),ZERO],[0,0,0]),"stable equal weight and top-right")
    ck(values(mode_symbols(c,(-16,32)))==[
        ("new_mv",0),("drl_mode",0),("mv_joint",3),
        ("mv_sign",1),("mv_class",1),("mv_bit",1),("mv_fr",3),
        ("mv_sign",0),("mv_class",0),("mv_class0_bit",1),("mv_class0_fr",3)],"signed delta and joint")
    ck(values(mode_symbols(c,ZERO))==[("new_mv",1),("zero_mv",0)],"GLOBALMV ignores stack predictor")
    prefix={(0,0):(N,(16,16)),(1,0):(G,ZERO),(2,0):(G,ZERO),(0,1):(G,ZERO)}
    d=stack(prefix,1,1)
    ck((d["num"],d["nearest"],d["new_ctx"],d["weights"],d["stack"],d["drl"])==
       (2,1,5,[836,4],[ZERO,(16,16)],[1,0]),"far top-left unique and DRL1")
    ck(mode_symbols(d,(16,16))[1]["context"]==1,"DRL CDF1")
    # Raster prefix spanning 10x6 at 640x384, all identity; no NEWMV wire.
    p={(i%10,i//10):(G,ZERO) for i in range(59)}
    e=stack(p,9,5,(640,384))
    ck((e["num"],e["new_ctx"],e["weights"])==(1,5,[836]),"last block no top-right")
    for fn in (lambda:stack({},1,0),lambda:mode_symbols(a,(-16,0)),lambda:component(8,0)):
        try:fn()
        except ValueError:pass
        else:raise AssertionError("invalid domain accepted")
    print(json.dumps(dict(schema="gpu-av1-h03-design-check-v1",component_roundtrips=checks,
        expected_context_cases=5,invalid_controls=3,scope="preparation model only, no actual entropy or decoder wire",
        cases=[dict(name=name,info=info) for name,info in zip(("initial","left_only","tie","far","large_last"),(a,b,c,d,e))]),sort_keys=True))
if __name__=="__main__":main()
