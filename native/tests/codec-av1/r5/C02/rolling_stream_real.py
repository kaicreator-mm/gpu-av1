"""Actual C02 closed GOP CPU syntax witness; selected older slot, fixed filters."""
import argparse,json,os,struct,subprocess,sys
from pathlib import Path
from hashlib import sha256
def need(b,m):
    if not b:raise RuntimeError(m)
def sha(b):return sha256(b).hexdigest()
def main():
    p=argparse.ArgumentParser()
    for n in ("repo","input","out","build"):p.add_argument("--"+n,type=Path,required=True)
    p.add_argument("--frames",type=int,choices=(8,18),required=True)
    p.add_argument("--inject",type=int)
    a=p.parse_args();need(os.sched_getaffinity(0)=={0},"CPU0 only");a.out.mkdir()
    sys.path.insert(0,str(a.repo/"research/g06i"))
    from encode_cli import NativeCPU,build
    from codec_aligned import codec
    from adaptive_partition import encode_frame
    from rolling_refs import RollingReferences,selected_header
    import deblock
    g=(640,384);f=368640;q=208
    levels=deblock.config(32,24,2);cdef=(4,8,2,6,1);lr=8
    lib,_,_=build(a.build,False,False)
    seq,_=codec.prior.seq(g,True,True)
    kh,_=codec.prior.header(q,levels,cdef,lr,False)
    chain=RollingReferences(max_gop=12);packets=[];recon=[];records=[]
    cut=6 if a.frames==8 else 12
    need(a.input.stat().st_size==a.frames*f,"fixed source extent")
    with a.input.open("rb") as source:
        previous=None;raw=source.read(f);future=source.read(f)
        for i in range(a.frames):
            plan=chain.begin(i,raw,previous,future or None,cut=i==cut,diagnostic_oldest=i==3)
            try:
                native=NativeCPU(lib,g,max_frames=4,qindex=q)
                if plan.key:
                    tile,y,l=encode_frame(raw,0,native,g,restoration=lr);hdr=kh;fields=[]
                else:
                    reference=chain.get(i,plan.generation)
                    tile,y,l=encode_frame(raw,1,native,g,reference=reference,rd_zero=True,restoration=lr)
                    need(l["reference_sha256"]==sha(reference),"actual selected LAST")
                    hdr,fields=selected_header(plan,q,levels,cdef,lr)
                stages=[]
                def stage(name,z):
                    nonlocal y
                    stages.append(dict(stage=name,input_sha256=sha(y),output_sha256=sha(z)))
                    y=z
                stage("deblock",native.deblock(y,g,[b["split"] for b in l["blocks"]],32,24,2,l.get("tx_splits"),l.get("tx_grid")))
                pre_cdef=y
                stage("cdef",native.cdef(y,g,l["skip_grid"],cdef))
                stage("restoration",native.restoration(y,g,lr,pre_cdef))
                packet=codec.prior.obu(2,b"")+(seq if i==0 else b"")+hdr+tile
                need(len(packet)<=12500,"fixed level packet cap")
                if i==a.inject:raise RuntimeError("injected after complete filter before publication")
                slots=chain.publish_selected(plan,y)
                packets.append(packet);recon.append(y)
                live=len({s[0] for s in chain.slots[:3]})
                need(live<=3 and (not plan.key or len(set(slots))==1),"bounded slot and reset")
                row=dict(index=i,key=plan.key,reason=plan.reason,generation=chain.generation,selected_slot=plan.selected_slot,selected_index=plan.selected_index,refresh_slot=plan.refresh_slot,reference_sha256=sha(plan.reference) if plan.reference is not None else None,scores=plan.scores,slots=slots,selected_header=fields,active_slots=live,stages=stages,recon_sha256=sha(y),packet_sha256=sha(packet),bits=len(packet)*8)
                records.append(row);print("C02_FRAME",i,plan.key,plan.reason,plan.selected_index,plan.selected_slot,plan.refresh_slot,len(packet),flush=True)
            except BaseException as e:
                chain.abort()
                if i==a.inject and str(e)=="injected after complete filter before publication":
                    need(chain.next_index==i and chain.failed and not list(a.out.glob("*.ivf")),"failed transaction")
                    (a.out/"fault.json").write_text(json.dumps(dict(no_partial_stream=True,committed_frames=i,failed_frame=i,terminal_latch=True))+"\n")
                    print("C02_FAULT_PASS",i,flush=True);return
                raise
            previous=raw;raw=future;future=source.read(f)
        need(not raw and not future,"source exhausted")
    keys=[r["index"] for r in records if r["key"]]
    need(keys[0]==0 and cut in keys and any(not r["key"] and r["selected_index"]<r["index"]-1 and r["selected_slot"]!=0 for r in records),"actual older slot and reset")
    data=struct.pack("<4sHH4sHHIIII",b"DKIF",0,32,b"AV01",640,384,30,1,a.frames,0)+b"".join(struct.pack("<IQ",len(x),i)+x for i,x in enumerate(packets))
    expected=b"".join(recon)
    candidate=a.out/"candidate.ivf";candidate.write_bytes(data)
    for dec in ("libdav1d","libaom-av1"):
        got=subprocess.check_output(["ffmpeg","-nostdin","-v","error","-threads","1","-c:v",dec,"-i",str(candidate),"-pix_fmt","yuv420p","-f","rawvideo","-"],timeout=30)
        need(got==expected,"actual decoder mismatch "+dec)
    info=json.loads(subprocess.check_output(["ffprobe","-v","error","-select_streams","v:0","-show_packets","-show_entries","packet=pts,flags","-of","json",str(candidate)],timeout=15))
    need([int(x["pts"]) for x in info["packets"]]==list(range(a.frames)),"exact packet PTS")
    need([i for i,x in enumerate(info["packets"]) if "K" in x["flags"]]==keys,"actual key flags")
    candidate.rename(a.out/"selected.ivf")
    report=dict(scope="fixed CPU selected-single-reference/whole-frame filters diagnostic; no GPU or rate/product qualification",input_sha256=sha(a.input.read_bytes()),frames=records,keys=keys,ivf_sha256=sha(data),recon_sha256=sha(expected),dual_decoder_exact=True,packet_pts=list(range(a.frames)))
    (a.out/"report.json").write_text(json.dumps(report,sort_keys=True,indent=2)+"\n")
    print("C02_CPU_PASS",a.frames,keys,sum(not r["key"] and r["selected_index"]<r["index"]-1 for r in records),flush=True)
if __name__=="__main__":main()
