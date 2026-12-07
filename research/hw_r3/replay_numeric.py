"""Bounded real-reference differential replay of admitted inter numerics.

Capture fixed prediction inputs from a serial encode. Recompute sampled
numeric preparation in reverse cross-SB order, consume during a second
real encode in the original causal order. No claim of live lookahead or
parallel execution: captured admission is known from the first encode.
"""
import argparse,sys,json,pickle
from pathlib import Path
from unittest.mock import patch
from hashlib import sha256
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"g06i"))
from encode_cli import NativeCPU,execute
import adaptive_partition as ap
from numeric_contract import NumericKey,Consumer,Arena,digest

def main():
    p=argparse.ArgumentParser();p.add_argument("--input",type=Path,required=True);p.add_argument("--input-sha256",required=True);p.add_argument("--native",type=Path,required=True);p.add_argument("--motion",type=Path,required=True);p.add_argument("--out",type=Path,required=True);a=p.parse_args()
    raw=a.input.read_bytes();g=(640,384)
    assert digest(raw)==a.input_sha256 and len(raw)==2*g[0]*g[1]*3//2 and not a.out.exists()
    assert digest(a.native.read_bytes())=="3894789a975f48ff914d85ab224814a969fe97ee08d03e0e45373d7c7605cafe"
    assert digest(a.motion.read_bytes())=="2534360932f30a6975b1edae6aeab59941e96c9b4fc6f80951bf2f4beebc5248"
    def make():return NativeCPU(a.native,g,qindex=208,max_frames=4)
    def run():return execute(raw,(0,),make(),a.motion,adaptive=True,adaptive_inter=True,rd_zero=True,partition_motion=True,half=True,intra_tx=True,tx_select=2)
    prepare=ap.prepare_candidates;choose=ap.choose_sb;active=None;sequence=0;mode="capture";captured={};seen=set();consumed=[]
    # Each selected result is bounded by a deliberately conservative local
    # diagnostic serialization budget, not a production memory prediction.
    arena=Arena(1,0,24,24*65536)
    def wrap_choose(src,out,cells,geometry,bx,by,index,native,reference=None,*args,**kw):
        nonlocal active,sequence
        assert active is None
        active=(index,by*(geometry[0]//64)+bx);sequence=0
        try:return choose(src,out,cells,geometry,bx,by,index,native,reference,*args,**kw)
        finally:active=None
    def wrap_prepare(native,src,pred,n,p,x,y,index,ordinal,prof,rd_zero=False):
        nonlocal sequence
        assert active is not None and active[0]==index
        sequence+=1;sb=active[1];tag=(sb,sequence)
        if index==1 and sb in (0,1):
            assert type(pred) is not int
            key=NumericKey.make(index,index-1,native.qindex,n,bytes(src),bytes(pred),bool(rd_zero))
            c=Consumer(index,sb,sequence,x,y,p,n,ordinal)
            if mode=="replay" and tag in captured:
                saved=captured[tag];assert (key,c)==(saved["key"],saved["consumer"])
                # Only self-generated, in-memory payloads; no external pickle input.
                q=pickle.loads(arena.acquire(saved["handle"],c))
                q["prof"]=prof
                arena.complete(saved["handle"],c);arena.release(saved["handle"]);consumed.append(tag)
                return q
            if mode=="capture" and key not in seen and sum(t[0]==sb for t in captured)<12:
                q=prepare(native,src,pred,n,p,x,y,index,ordinal,prof,rd_zero)
                frozen=dict(q,prof=None)
                data=pickle.dumps(frozen,protocol=5)
                assert len(data)<=65536
                h=arena.admit(key,c,65536);seen.add(key)
                captured[tag]=dict(key=key,consumer=c,handle=h,source=list(src),prediction=list(pred),zero=rd_zero,expected=frozen)
                return q
        return prepare(native,src,pred,n,p,x,y,index,ordinal,prof,rd_zero)
    with patch.object(ap,"choose_sb",wrap_choose),patch.object(ap,"prepare_candidates",wrap_prepare):
        v,y,l,_=run()
        assert len(captured)==24 and len({k[0] for k in captured})==2
        reverse_order=list(reversed(captured));n=make();candidate_checks=0;payload_bytes=0
        for tag in reverse_order:
            z=captured[tag];c=z["consumer"];h=z["handle"];arena.begin(h)
            q=prepare(n,z["source"],z["prediction"],c.size,c.plane,c.x,c.y,c.frame,c.ordinal,None,z["zero"])
            assert q==z["expected"]
            # Direct actual AC numerical reconstruction, repeated on an
            # independent native backend, also in the reversed request order.
            desc=[dict(size=c.size,qindex=208,ordinal=c.ordinal,coeff=v,prediction=q["prediction"]) for v in q["vectors"]]
            if desc:
                first=n.candidates(desc);second=make().candidates(desc)
                assert first==second;candidate_checks+=len(desc)
            data=pickle.dumps(q,protocol=5);arena.publish(h,data);payload_bytes+=len(data)
        mode="replay"
        v2,y2,l2,_=run()
    assert (v,y,l)==(v2,y2,l2) and consumed==list(captured) and reverse_order!=consumed and arena.used==0
    arena.close()
    result=dict(schema="hw-r3.b02.numeric-replay.v1",geometry=g,frames=2,qindex=208,input_sha256=digest(raw),ivf_sha256=digest(v),recon_sha256=digest(y),ledger_sha256=digest(json.dumps(l,sort_keys=True,separators=(",",":")).encode()),exact=True,requests=len(captured),cross_sb=2,ac_candidate_checks=candidate_checks,reverse_order=reverse_order,causal_consumption=consumed,peak_reserved_bytes=arena.peak,payload_bytes=payload_bytes,arena_retired=arena.closed,scope="actual serial CPU encoding before/after replay; 24 previously admitted fixed inter numeric preparations, reverse-order recomputation then actual original-order encoder consumption; direct AC duplicate backend comparisons separate; not live pre-admission, physical concurrency or GPU traffic evidence")
    a.out.write_text(json.dumps(result,indent=2,sort_keys=True)+"\n");print(json.dumps(result,sort_keys=True),flush=True)
if __name__=="__main__":main()
