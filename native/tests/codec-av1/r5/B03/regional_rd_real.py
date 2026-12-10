"""Actual normative legacy RD consumer on fixed B02 input, no product timing."""
import argparse,copy,hashlib,json,sys
from pathlib import Path
from unittest.mock import patch
from regional_mode import *
def sha(b):return hashlib.sha256(b).hexdigest()
def main():
    p=argparse.ArgumentParser()
    for k in ("repo","input","shortlist","out"):p.add_argument("--"+k,type=Path,required=True)
    a=p.parse_args();a.out.mkdir()
    sys.path.insert(0,str(a.repo/"research/g06i"))
    from encode_cli import NativeCPU,build
    import adaptive_partition as ap,partition_mv as pm,subpel
    w,h=640,384;g=(w,h);f=w*h*3//2;q=208
    raw=a.input.read_bytes();need(len(raw)==2*f,"source pair")
    wire=a.shortlist.read_bytes();pool=MotionPool(wire,w,h)
    lib,_,cubin=build(a.out/"legacy-build",False,False);need(cubin is None,"CPU evaluator")
    native=NativeCPU(lib,g,qindex=q,max_frames=4)
    _,ref,_=ap.encode_frame(raw[:f],0,native,g,intra_tx=True)
    need(sha(ref)!=sha(raw[:f]),"actual reconstructed LAST")
    src=raw[f:];planes=(src[:w*h],src[w*h:w*h*5//4],src[w*h*5//4:])
    out=[bytearray(len(s)) for s in planes];cells={};records=[]
    native=NativeCPU(lib,g,qindex=q,max_frames=4)
    # Fixed first two superblocks, top row; preceding SB is committed before next.
    for bx in (0,1):
        by=0;x=bx*2;y=0;trials=[]
        for split in (False,True):
            t=ap.Trial(out,cells,g,bx,by,1);t.partition(x,y,64,3 if split else 0)
            regions=[(x,y,64)] if not split else [(x+i,y+j,32) for j in range(2) for i in range(2)]
            for xx,yy,size in regions:
                if split:t.partition(xx,yy,32,0)
                candidates=pool.region(xx,yy,size,pm.legal)
                def cheap(v):
                    total=0
                    for p in range(3):
                        scale=1 if not p else 2;n=size//scale;pw=w//scale
                        px=xx*32//scale;py=yy*32//scale
                        s=b"".join(planes[p][(py+j)*pw+px:(py+j)*pw+px+n] for j in range(n))
                        pred=native.predict_partition(ref,g,p,xx,yy,size,v) if any(z%16 for z in v) else ap.reference_prediction(ref,g,p,px,py,n,v)
                        total+=sum(abs(s[j*n+i]-pred[j*n+i]) for j in range(0,n,4) for i in range(0,n,4))
                    return total
                ordered,_=rank(candidates,cheap,16,reference_ready=True)
                evaluated={}
                def evaluate(v):
                    # Trial isolation: all alternatives observe identical already committed causal cells.
                    trial=copy.copy(t)
                    trial.local=dict(t.local);trial.rows=list(t.rows);trial.leaves=list(t.leaves)
                    trial.planes=[bytearray(p) for p in t.planes]
                    need(trial.out is out and trial.cells is cells,"committed context identity")
                    before=len(trial.rows);sse0=trial.sse
                    def search(raw_arg,ref_arg,rx,ry,sz,radius):
                        need(raw_arg==src and ref_arg==ref and (rx,ry,sz)==(xx,yy,size),"reference/region")
                        return (v if all(z%16==0 for z in v) else ZERO),0
                    def refine(nat,raw_arg,ref_arg,geometry,rx,ry,sz,seed,radius,*args):
                        need(nat is native and ref_arg==ref and raw_arg==src and geometry==g,"refine identity")
                        return v
                    with patch.object(native,"partition_search",search),patch.object(subpel,"refine_partition",refine):
                        ap.leaf(trial,planes,native,xx,yy,size,ref,True,src,16,True)
                    bits=ap.rate(trial.rows[before:]);sse=trial.sse-sse0
                    selected=tuple(trial.leaves[-1]["mv"])
                    evaluated[v]=trial
                    return (sse+native.rd_lambda*bits,bits,sse,selected)
                rows,results,best=compare(candidates,ordered,evaluate,reference_ready=True)
                # Full bounded-pool oracle sets the causal context for the next diagnostic.
                t=evaluated[best]
                records.append(dict(x=xx,y=yy,size=size,pool=len(candidates),best=list(best),budgets=rows))
            bits=ap.rate(t.rows);trials.append(((t.sse+native.rd_lambda*bits,bits,t.sse,int(split)),t))
        min(trials,key=lambda r:r[0])[1].commit()
        need(len(cells)==4*(bx+1),"ordered SB commit")
    # Intra is a separate legal key-frame profile; no mixed intra/inter P syntax claim.
    intra=NativeCPU(lib,g,qindex=q,max_frames=4)
    iout=[bytearray(len(s)) for s in planes];icells={}
    it,icost=ap.choose_sb(planes,iout,icells,g,0,0,0,intra,intra_tx=True)
    it.commit()
    result=dict(status="B03_LOCAL_RD_DIAGNOSTIC_ONLY",input_sha256=sha(raw),shortlist_sha256=sha(wire),
      reconstructed_reference_sha256=sha(ref),records=records,
      intra_profile=dict(trials=len(icost),selected_leaves=len(it.leaves)),product_qualified=False)
    (a.out/"report.json").write_text(json.dumps(result,sort_keys=True,indent=2)+"\n")
    print("B03_LOCAL_RD",json.dumps(dict(regions=len(records),pool_evaluations=sum(r["pool"] for r in records),
      budgets=[dict(k=k,recall=sum(r["budgets"][i]["recall"] for r in records),
         equal=sum(r["budgets"][i]["decision_equal"] for r in records),
         regret=sum(r["budgets"][i]["rd_regret"] for r in records),
         evaluated=sum(r["budgets"][i]["evaluated"] for r in records)) for i,k in enumerate(BUDGETS)])),flush=True)
if __name__=="__main__":main()
