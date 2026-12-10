"""Actual C02 multi-picture integration: fixed B05 Q208 + B06 filter
physical route, and separate C01 variable-Q CPU selected transactions.
"""
import argparse,json,os,struct,subprocess,sys,contextlib
from pathlib import Path
from hashlib import sha256
def need(b,m):
    if not b:raise RuntimeError(m)
def sha(b):return sha256(b).hexdigest()
def main():
    p=argparse.ArgumentParser()
    for n in ("repo","input","out","build","control"):p.add_argument("--"+n,type=Path,required=True)
    p.add_argument("--frames",type=int,choices=(8,18),required=True)
    p.add_argument("--route",choices=("cpu","sm70","rate"),required=True)
    p.add_argument("--assets",type=Path);p.add_argument("--filter-cubin",type=Path);p.add_argument("--inject",type=int)
    a=p.parse_args();need(os.sched_getaffinity(0)=={0},"CPU0 scope");a.out.mkdir()
    sys.path.insert(0,str(a.repo/"research/g06i"))
    from encode_cli import NativeCPU,build
    from codec_aligned import codec
    from adaptive_gpu import AdaptiveGPU
    from filter_boundary import FilterBoundary,ORDER
    from rolling_refs import RollingReferences,selected_header
    from selected_rate import Entropy,Rate
    from rolling_projection import encode_inter
    from native_rank import NativeRank
    from region_graph import RegionGraph
    import adaptive_partition as ap,ac_wire as ac,deblock
    g=(640,384);f=368640;levels=deblock.config(32,24,2);cdef=(4,8,2,6,1);lr=8
    lib=a.build/"native.so";need(lib.is_file(),"pinned native build")
    entropy=Entropy(a.control/"libr5_entropy.so",ac)
    device=a.route=="sm70";variable=a.route=="rate"
    batch=graph=None
    if not variable:
        need(a.assets is not None,"B05 assets")
        batch=NativeRank(a.assets/"b05-mode.so");graph=RegionGraph(a.assets/"graph-build/libr5_region_graph.so")
    if device:
        need(a.filter_cubin and a.filter_cubin.is_file(),"explicit filter module")
        os.environ["GPU_AV1_EXPERIMENTAL_LOOP_FILTERS"]="1";os.environ["GPU_AV1_EXPERIMENTAL_FILTER_CHAIN"]="1"
    seq,_=codec.prior.seq(g,True,True);chain=RollingReferences(max_gop=12)
    records=[];packets=[];recon=[];cut=6 if a.frames==8 else 12
    need(a.input.stat().st_size==a.frames*f,"fixed source extent")
    rate=Rate(a.control/"libr5_control.so",300000) if variable else contextlib.nullcontext(None)
    with rate as controller,a.input.open("rb") as source:
        previous=None;raw=source.read(f);future=source.read(f)
        for i in range(a.frames):
            plan=chain.begin(i,raw,previous,future or None,cut=i==cut,diagnostic_oldest=i==3)
            def trial(q):
                need(chain.active is plan and chain.next_index==i,"trial reference identity")
                nat=NativeCPU(lib,g,max_frames=4,qindex=q)
                metrics=None
                def encode():
                    if plan.key:return (*ap.encode_frame(raw,0,nat,g,restoration=lr),None)
                    ref=chain.get(i,plan.generation)
                    if variable:return (*ap.encode_frame(raw,1,nat,g,reference=ref,rd_zero=True,restoration=lr),None)
                    return encode_inter(raw,ref,nat,batch,graph,a.assets/"b04-build/libr5_proposal_bridge.so",
                        cubin=a.assets/"resident-projection.cubin" if device else None,
                        resident=a.assets/"graph-build/libr5_resident_projection.so" if device else None,
                        handoff_lib=a.assets/"graph-build/libr5_frame_handoff.so" if device else None,
                        rewritten=i%2==0,inject=i==a.inject,restoration=lr)
                (tile,y,l,projection),ent=entropy.encode(encode)
                if plan.key:hdr,_=codec.prior.header(q,levels,cdef,lr,False)
                else:
                    need(l["reference_sha256"]==sha(plan.reference),"selected reference identity")
                    hdr,_=selected_header(plan,q,levels,cdef,lr)
                gpu=AdaptiveGPU(a.filter_cubin.read_bytes(),nat) if device else None
                boundary=FilterBoundary(nat,ORDER,gpu)
                # Separate frame-local filter transaction (not a codec key flag).
                # RollingReferences is the sole normative picture/slot owner.
                try:
                    boundary.begin_frame(0,True,None);boundary.begin_filter_chain(0,y,g,ORDER)
                    y=boundary.deblock(y,g,[b["split"] for b in l["blocks"]],32,24,2,l.get("tx_splits"),l.get("tx_grid"))
                    pre=y;y=boundary.cdef(y,g,l["skip_grid"],cdef);y=boundary.restoration(y,g,lr,pre)
                    boundary.finish_filter_chain(0,y);boundary.publish_frame(0,y)
                except BaseException as e:
                    if gpu:gpu.close(e)
                    raise
                if gpu:
                    metrics=gpu.close();m=metrics["loop_filters"]
                    need(metrics["context_destroyed"] and not metrics["cleanup_errors"] and metrics["ac"]==0 and m["calls"]==dict(deblock=1,cdef=1,restoration=1) and not m["publication_pending"],"actual filter terminal")
                packet=codec.prior.obu(2,b"")+(seq if i==0 else b"")+hdr+tile
                need(len(packet)<=12500 and len(y)==f,"packet and recon extent")
                return packet,y,dict(q=q,entropy=ent,stages=boundary.records[0]["chain"],projection=projection,filter_device=metrics)
            try:
                if controller:
                    before=controller.state()
                    complexity=128 if plan.key else max(1,min(1024,32+sum(abs(x-y) for x,y in zip(raw[:245760:16],previous[:245760:16]))//1920))
                    (packet,y,proof),decision,trials=controller.select(complexity,trial)
                    need(chain.next_index==i and chain.active is plan,"speculation unpublished")
                    if i==a.inject:
                        need(controller.abort(controller.handle,controller.token)==0,"abort actual rate trial")
                        controller.token=None;need(controller.state()==before,"rate unchanged after abort")
                        raise RuntimeError("selected-rate-precommit")
                    rate_state=controller.accept(decision)
                    need(rate_state["frames"]==i+1 and rate_state["bits"]==8*(sum(map(len,packets))+len(packet)),"selected rate ledger")
                else:
                    packet,y,proof=trial(208);trials=[];rate_state=None
                slots=chain.publish_selected(plan,y)
                packets.append(packet);recon.append(y)
                row=dict(index=i,key=plan.key,reason=plan.reason,generation=chain.generation,selected_slot=plan.selected_slot,selected_index=plan.selected_index,refresh_slot=plan.refresh_slot,reference_sha256=sha(plan.reference) if plan.reference is not None else None,slots=slots,recon_sha256=sha(y),packet_sha256=sha(packet),bits=8*len(packet),trials=trials,rate=rate_state,**proof)
                records.append(row);print("C02_INTEGRATED_FRAME",i,plan.key,plan.selected_index,proof["q"],len(packet),flush=True)
            except BaseException as e:
                chain.abort()
                if i==a.inject and str(e) in ("injected after actual RD selection","selected-rate-precommit"):
                    need(chain.next_index==i and chain.failed and not list(a.out.glob("*.ivf")),"failed publication")
                    (a.out/"fault.json").write_text(json.dumps(dict(route=a.route,frame=i,prior_commits=i,failed=True,no_partial_stream=True,reason=str(e)))+"\n")
                    print("C02_INTEGRATED_FAULT",a.route,i,flush=True);return
                raise
            previous=raw;raw=future;future=source.read(f)
    keys=[r["index"] for r in records if r["key"]]
    need(keys[0]==0 and cut in keys and any(not r["key"] and r["selected_index"]<r["index"]-1 for r in records),"actual long and older ref")
    need(all(r["key"] or r["reference_sha256"]==records[r["selected_index"]]["recon_sha256"] for r in records),"actual filtered reference hashes")
    data=struct.pack("<4sHH4sHHIIII",b"DKIF",0,32,b"AV01",640,384,30,1,a.frames,0)+b"".join(struct.pack("<IQ",len(x),i)+x for i,x in enumerate(packets))
    expected=b"".join(recon);candidate=a.out/"candidate.ivf";candidate.write_bytes(data)
    for dec in ("libdav1d","libaom-av1"):
        got=subprocess.check_output(["ffmpeg","-nostdin","-v","error","-threads","1","-c:v",dec,"-i",str(candidate),"-pix_fmt","yuv420p","-f","rawvideo","-"],timeout=30)
        need(got==expected,"actual decoder "+dec)
    info=json.loads(subprocess.check_output(["ffprobe","-v","error","-select_streams","v:0","-show_packets","-show_entries","packet=pts,flags","-of","json",str(candidate)],timeout=15))
    need([int(x["pts"]) for x in info["packets"]]==list(range(a.frames)) and [i for i,x in enumerate(info["packets"]) if "K" in x["flags"]]==keys,"exact key flags and PTS")
    candidate.rename(a.out/"selected.ivf")
    report=dict(route=a.route,frames=records,keys=keys,ivf_sha256=sha(data),recon_sha256=sha(expected),dual_decoder_exact=True,packet_pts=list(range(a.frames)),product_qualified=False)
    (a.out/"report.json").write_text(json.dumps(report,sort_keys=True,indent=2)+"\n");print("C02_INTEGRATED_PASS",a.route,a.frames,keys,flush=True)
if __name__=="__main__":main()
