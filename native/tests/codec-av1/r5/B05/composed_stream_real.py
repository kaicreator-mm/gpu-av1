"""B05 actual B03+B04 bounded host-mediated changed-policy I/P witness."""
import argparse,copy,hashlib,json,struct,subprocess,sys,time
from pathlib import Path
from unittest.mock import patch
from regional_mode import MotionPool,rank,need,ZERO,BUDGETS
from native_rank import NativeRank
from projection_portfolio import Portfolio
from region_graph import RegionGraph
from frame_handoff import handoff
def sha(b):return hashlib.sha256(b).hexdigest()
def main():
    p=argparse.ArgumentParser()
    for k in ("repo","input","shortlist","out"):p.add_argument("--"+k,type=Path,required=True)
    p.add_argument("--native",type=Path,required=True);p.add_argument("--bridge",type=Path,required=True);p.add_argument("--cubin",type=Path);p.add_argument("--graph",type=Path);p.add_argument("--inject-rd",action="store_true");p.add_argument("--frame-handoff",type=Path);p.add_argument("--resident-provider",type=Path);a=p.parse_args();need(not a.resident_provider or (a.cubin and a.graph and a.frame_handoff),"explicit resident provider scope");need(not a.inject_rd or a.graph,"fault requires graph");need(not a.frame_handoff or (a.cubin and a.graph),"explicit physical handoff route");a.out.mkdir();batch=NativeRank(a.native);graph=RegionGraph(a.graph) if a.graph else None
    sys.path.insert(0,str(a.repo/"research/g06i"))
    from encode_cli import NativeCPU,build
    from codec_aligned import codec,timing
    import adaptive_partition as ap,partition_mv as pm,subpel,deblock,ac_wire as ac
    w,h=640,384;g=(w,h);f=w*h*3//2;q=208
    raw=a.input.read_bytes();wire=a.shortlist.read_bytes()
    need(len(raw)==2*f,"pair extent");pool=MotionPool(wire,w,h)
    lib,_,cubin=build(a.out/"legacy-build",False,False);need(cubin is None,"CPU route")
    levels=deblock.config(0,0,0);seq,_=codec.prior.seq(g,False,False)
    key,recon,_=ap.encode_frame(raw[:f],0,NativeCPU(lib,g,qindex=q,max_frames=4),g,intra_tx=True)
    hdr,_=codec.prior.header(q,levels,None,None,True);first=codec.prior.obu(2,b"")+seq+hdr+key
    chain=codec.inter.ReferenceChain(g);chain.publish(0,True,recon);committed=chain.get(1,chain.generation)
    need(committed==recon and sha(committed)!=sha(raw[:f]),"committed LAST")
    source=raw[f:];ref=committed;handoff_stats=None
    if a.frame_handoff:
        source,ref,handoff_stats=handoff(a.frame_handoff,source,committed)
        need(ref==committed and source==raw[f:],"actual committed handoff")
        print("B05_FRAME_HANDOFF",json.dumps(handoff_stats,sort_keys=True),flush=True)
    original_leaf=ap.leaf
    rows=[]
    # All K values fixed by JIT before experiment; K4 replay is same-policy proof.
    for k,tag in [(4,"k4"),(4,"k4-replay")]:
        native=NativeCPU(lib,g,qindex=q,max_frames=4)
        counts=dict(regions=0,pool=0,evaluated=0,nonzero_trials=0)
        def staged(t,src,nat,x,y,size,reference=None,rd_zero=False,search_raw=None,radius=16,half=False,tx_select=False,intra_tx=False):
            need(nat is native and reference is ref and search_raw==source and rd_zero and half and not tx_select and not intra_tx and radius==16,"actual inter readiness/profile")
            candidates=pool.region(x,y,size,pm.legal)
            def pack(v):
                sources=[];predictions=[]
                for p in range(3):
                    scale=1 if p==0 else 2;n=size//scale;pw=w//scale
                    px=x*32//scale;py=y*32//scale
                    s=b"".join(src[p][(py+j)*pw+px:(py+j)*pw+px+n] for j in range(n))
                    pred=nat.predict_partition(ref,g,p,x,y,size,v) if any(z%16 for z in v) else ap.reference_prediction(ref,g,p,px,py,n,v)
                    sources.append(s);predictions.append(bytes(pred))
                return b"".join(sources),b"".join(predictions)
            packed=[pack(v) for v in candidates]
            source_block=packed[0][0];need(all(a==source_block for a,b in packed),"source identity")
            def cheap(v):
                a,b=packed[candidates.index(v)];off=0;total=0
                for n in (size,size//2,size//2):
                    total+=sum(abs(a[off+j*n+i]-b[off+j*n+i]) for j in range(0,n,4) for i in range(0,n,4));off+=n*n
                return total
            shortlist,scores=batch.rank(size,source_block,[b for a,b in packed],candidates,k)
            need((shortlist,scores)==rank(candidates,cheap,k,reference_ready=True),"native scalar parity")
            counts["regions"]+=1;counts["pool"]+=len(candidates);counts["evaluated"]+=len(shortlist)
            selected_blocks=[packed[candidates.index(v)] for v in shortlist]
            portfolio.vectors=shortlist
            trials=[]
            def select():
                for v in shortlist:
                    trial=copy.copy(t);trial.local=dict(t.local);trial.rows=list(t.rows);trial.leaves=list(t.leaves)
                    trial.planes=[bytearray(p) for p in t.planes]
                    need(trial.cells is t.cells and trial.out is t.out,"committed context identity")
                    before=len(trial.rows);sse0=trial.sse
                    def search(raw_arg,ref_arg,rx,ry,sz,r):
                        need(raw_arg==source and ref_arg is ref and (rx,ry,sz,r)==(x,y,size,16),"search identity")
                        return (v if all(z%16==0 for z in v) else ZERO),0
                    def refine(n,raw_arg,ref_arg,geometry,rx,ry,sz,seed,r,*args):
                        need(n is nat and raw_arg==source and ref_arg is ref and geometry==g and (rx,ry,sz,r)==(x,y,size,16),"refine identity")
                        return v
                    with patch.object(nat,"partition_search",search),patch.object(subpel,"refine_partition",refine):
                        original_leaf(trial,src,nat,x,y,size,reference,rd_zero,search_raw,radius,half,tx_select,intra_tx)
                    bits=ap.rate(trial.rows[before:]);sse=trial.sse-sse0
                    chosen=tuple(trial.leaves[-1]["mv"])
                    need(chosen in (ZERO,v),"selected outside trial")
                    counts["nonzero_trials"]+=int(chosen!=ZERO)
                    trials.append(((sse+nat.rd_lambda*bits,bits,sse,chosen,v),trial))
                return min(range(len(trials)),key=lambda j:trials[j][0])
            def commit(j):
                best=trials[j][1]
                t.local,t.rows,t.leaves,t.planes,t.sse=best.local,best.rows,best.leaves,best.planes,best.sse
            if graph:
                stats=graph.execute(portfolio,x,y,size,selected_blocks,select,commit,rewritten=(tag=="k4-replay"),inject=a.inject_rd)
                for name,value in stats.items():
                    if name=="resident_bytes":counts["graph_peak_resident_bytes"]=max(counts.get("graph_peak_resident_bytes",0),value)
                    else:counts["graph_"+name]=counts.get("graph_"+name,0)+value
            else:
                portfolio.prepare(x,y,size,selected_blocks)
                commit(select())
        try:
            started=time.perf_counter_ns()
            with Portfolio(a.bridge,a.cubin,q,ap,ac,resident=a.resident_provider,source=source,reference=ref) as portfolio:
                with patch.object(ap,"leaf",staged),patch.object(ap,"candidates",portfolio.augment):
                    tile,y,ledger=ap.encode_frame(source,1,native,g,reference=ref,rd_zero=True,partition_motion=True,half=True)
                counts.update(portfolio.stats);counts.update(portfolio.selected(ledger,y,ref,native,g))
            wall_ns=time.perf_counter_ns()-started
        except RuntimeError as e:
            if not a.inject_rd or str(e)!="injected after actual RD selection":raise
            need(not list(a.out.glob("*.ivf")) and counts["regions"]==1 and portfolio.stats["waves"]==1,"no partial GOP")
            (a.out/"fault.json").write_text(json.dumps(dict(fault="post-RD-precommit",backend="sm70_resident" if a.resident_provider else "sm70" if a.cubin else "cpu_projection",no_commit=True,no_partial_gop=True,provider_closed=True,actual_waves=1))+"\n")
            print("B05_ACTUAL_RD_FAULT_PASS",flush=True);return
        need(not a.inject_rd,"fault unexpectedly completed")
        need(ledger["reference_sha256"]==sha(ref),"reference ledger")
        need(counts["regions"]==300 and counts["evaluated"]<=counts["regions"]*k and counts["evaluated"]<=counts["pool"],"bounded work")
        leaves=[leaf for b in ledger["blocks"] for leaf in b["leaves"]]
        for leaf in leaves:
            v=tuple(leaf["mv"]);need(v in pool.region(leaf["x"]//32,leaf["y"]//32,leaf["size"],pm.legal),"selected proposal")
        hdr2,_=codec.inter.inter_header(q,levels,False,None,None);second=codec.prior.obu(2,b"")+hdr2+tile
        timing(g,[first,second],[len(hdr)+len(key),len(hdr2)+len(tile)],[True,False])
        data=struct.pack("<4sHH4sHHIIII",b"DKIF",0,32,b"AV01",w,h,30,1,2,0)+b"".join(struct.pack("<IQ",len(z),i)+z for i,z in enumerate((first,second)))
        out=a.out/(tag+".ivf");out.write_bytes(data)
        for dec in ("libdav1d","libaom-av1"):
            got=subprocess.check_output(["ffmpeg","-v","error","-threads","1","-c:v",dec,"-i",str(out),"-frames:v","2","-pix_fmt","yuv420p","-f","rawvideo","-"],timeout=20)
            need(got==ref+y,"dual decoder "+tag+" "+dec)
        row=dict(tag=tag,k=k,**counts,projection_sha256=portfolio.digest.hexdigest(),provider_wall_ns=wall_ns,device=portfolio.device_stats,leaves=len(leaves),nonzero=sum(leaf["mv"]!=[0,0] for leaf in leaves),inter_bits=len(second)*8,sse=ledger["sse"],ivf_sha256=sha(data),recon_sha256=sha(ref+y),dual_decoder_exact=True)
        rows.append(row);print("B05_COMPOSED",json.dumps(row),flush=True)
    need({k:v for k,v in rows[0].items() if k not in ("tag","graph_executed_rewrite","provider_wall_ns")}=={k:v for k,v in rows[-1].items() if k not in ("tag","graph_executed_rewrite","provider_wall_ns")},"same-policy replay")
    report=dict(status="LOCAL_DIAGNOSTIC_ONLY",backend="sm70_resident" if a.resident_provider else "sm70" if a.cubin else "cpu_projection",input_sha256=sha(raw),shortlist_sha256=sha(wire),committed_reference_sha256=sha(ref),frame_handoff=handoff_stats,runs=rows,product_qualified=False)
    (a.out/"report.json").write_text(json.dumps(report,sort_keys=True,indent=2)+"\n")
    print("B05_COMPOSED_PASS",len(rows),flush=True)
if __name__=="__main__":main()
