"""Actual native-call-path adapter test; CPU-only, no encode invocation."""
import argparse, hashlib, random, json
from pathlib import Path
from backend import NativeCPU
import ac_wire as ac
from persistent_anchor import Anchor
from packed_anchor_adapter import PackedAnchor,packed_scope
def main():
    p=argparse.ArgumentParser();p.add_argument("--native",type=Path,required=True);p.add_argument("--packed",type=Path,required=True);p.add_argument("--packed-sha",required=True);args=p.parse_args()
    rng=random.Random(208);total=0;inter=0
    for q in (128,144,160,176,192,208,224,240):
        n=NativeCPU(args.native,(640,384),max_frames=8,qindex=q,hardware_mode="reference",lane_cpu=15)
        n.d01_byte_pixels=True
        old=Anchor(n,ac)
        cases=[]
        for size in (16,32,64):
            levels=sorted(old.tables[size][3])
            for j in range(24):
                src=rng.randbytes(size*size)
                pred=rng.randbytes(size*size) if j%2 else j
                pairs=set(rng.sample(levels,5))|{(0,0)} if j%2 else None
                cases.append((size,src,pred,pairs,0))
        ref=[old(*c) for c in cases]
        with packed_scope(n,ac,args.packed,args.packed_sha) as fast:
            got=[n.adaptive_anchor(*c) for c in cases]
            if ref!=got:raise AssertionError("native adapter parity")
            stats=fast.finish();inter+=stats["packed_inter_calls"];total+=stats["calls"]
        if not fast.closed or fast.plans:raise AssertionError("release")
        try:fast(*cases[0])
        except RuntimeError:pass
        else:raise AssertionError("closed")
    try:PackedAnchor(n,ac,args.packed,"0"*64)
    except ValueError:pass
    else:raise AssertionError("identity")
    print(json.dumps(dict(actual_adapter_exact=total,packed_inter=inter,closed_plans=True,identity_rejected=True,physical_encode=False)))
if __name__=="__main__":main()
