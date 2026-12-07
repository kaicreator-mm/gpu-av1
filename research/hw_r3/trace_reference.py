"""Observe the actual existing reference path; no production or GPU claims."""
import argparse,sys,json,hashlib
from pathlib import Path
from collections import Counter
from unittest.mock import patch
from contextlib import ExitStack
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"g06i"))
from encode_cli import NativeCPU,execute
import adaptive_partition as ap
from dependency import frame_graph,Readiness

def digest(b):return hashlib.sha256(b).hexdigest()

def main():
    p=argparse.ArgumentParser();p.add_argument("--input",type=Path,required=True);p.add_argument("--input-sha256",required=True);p.add_argument("--native",type=Path,required=True);p.add_argument("--motion",type=Path,required=True);p.add_argument("--out",type=Path,required=True);a=p.parse_args()
    g=(640,384);raw=a.input.read_bytes();assert digest(raw)==a.input_sha256 and len(raw)==2*g[0]*g[1]*3//2
    assert not a.out.exists()
    def encode():
        n=NativeCPU(a.native,g,qindex=208,max_frames=4)
        return execute(raw,(0,),n,a.motion,adaptive=True,adaptive_inter=True,rd_zero=True,partition_motion=True,half=True,intra_tx=True,tx_select=2)
    counts=Counter();samples=[];active=None;committed={}
    choose=ap.choose_sb;commit=ap.Trial.commit;prepare=ap.prepare_candidates
    def observed_choose(src,out,cells,geometry,bx,by,index,native,reference=None,*args,**kw):
        nonlocal active
        sb=by*(geometry[0]//64)+bx
        assert active is None and committed.get(index,0)==sb
        active=(index,sb,reference is not None)
        counts[f"{index}:choose"]+=1
        try:return choose(src,out,cells,geometry,bx,by,index,native,reference,*args,**kw)
        finally:active=None
    def observed_prepare(native,src,pred,n,p,x,y,index,ordinal,prof,rd_zero=False):
        assert active is not None and active[0]==index
        q=prepare(native,src,pred,n,p,x,y,index,ordinal,prof,rd_zero)
        counts[f"{index}:numeric"]+=1;counts[f"{index}:ac_candidates"]+=len(q["vectors"])
        counts[f"{index}:numeric_input_payload_bytes"]+=2*n*n
        if active[1] in (0,1) and sum(s["frame"]==index and s["sb"]==active[1] for s in samples)<4:
            # Numeric outputs must not depend on probability profile. Compare
            # the same actual input with profile removed (diagnostic only).
            other=prepare(native,src,pred,n,p,x,y,index,ordinal,None,rd_zero)
            assert all(q[k]==other[k] for k in ("anchor","base","vectors","err","q","prediction"))
            samples.append(dict(frame=index,sb=active[1],inter=active[2],x=x,y=y,plane=p,tx=n,ordinal=ordinal,src_sha256=digest(bytes(src)),prediction_sha256=digest(bytes(q["prediction"])),ac_candidates=len(q["vectors"]),numeric_profile_independent=True))
        return q
    def observed_commit(t):
        sb=t.by*(t.g[0]//64)+t.bx
        assert active is None and committed.get(t.index,0)==sb
        commit(t);committed[t.index]=sb+1;counts[f"{t.index}:commit"]+=1
    v,y,l,_=encode()
    with ExitStack() as s:
        for obj,name,fn in ((ap,"choose_sb",observed_choose),(ap,"prepare_candidates",observed_prepare),(ap.Trial,"commit",observed_commit)):
            s.enter_context(patch.object(obj,name,fn))
        v2,y2,l2,_=encode()
    assert (v,y,l)==(v2,y2,l2) and committed=={0:60,1:60}
    graphs=[]
    for i in range(2):
        nodes=frame_graph(i,i-1 if i else None,10,6)
        r=Readiness(nodes,i-1 if i else None)
        for name in (("source","reference","motion") if i else ("source",)):
            r.complete(f"{i}:{name}",frame=i,reference=i-1 if i else None)
        graphs.append(dict(frame=i,model_initial_numeric_ready=sum(n.kind=="fixed_prediction_numeric" for n in r.ready()),model_nodes=len(nodes)))
    a.out.write_text(json.dumps(dict(schema="hw-r3.b02.reference-trace.v1",scope="actual resized real 640x384 2-frame CPU reference; observed ordered SB commits and numeric preparation; model readiness is inferred, not physical parallel execution; input payload is logical bytes not bus traffic",input_sha256=digest(raw),native_sha256=digest(a.native.read_bytes()),motion_sha256=digest(a.motion.read_bytes()),geometry=g,frames=2,qindex=208,ivf_sha256=digest(v),recon_sha256=digest(y),ledger_sha256=digest(json.dumps(l,sort_keys=True,separators=(",",":")).encode()),exact_instrumentation=True,counts=dict(counts),samples=samples,graphs=graphs),indent=2,sort_keys=True)+"\n")
    print("B02 trace exact",counts,graphs,flush=True)
if __name__=="__main__":main()
