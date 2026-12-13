"""Real native CPU encode of one inter picture, original leaf vs lookahead.
No CUDA context or new GPU start. Crop a real retained source/reference pair.
"""
import argparse,json,hashlib,os,subprocess,time,struct
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
from contextlib import nullcontext
from codec_aligned import NativeCPU,edge_pad
import adaptive_partition as ap
import ac_wire as ac
from persistent_anchor import anchor_scope
from persistent_cost import cost_scope
from resident_source import SourceFrame
from motion_frontier import prepare
from adaptive_gpu import AdaptiveGPU
from inter_lookahead import Lookahead
from schedule_portfolio import need

def sha(b):return hashlib.sha256(b).hexdigest()
def crop(b):
    out=[];off=0
    for s in (1,2,2):
        w,h=1920//s,1080//s
        out.extend(b[off+(j+320//s)*w+640//s:off+(j+320//s)*w+1280//s] for j in range(384//s))
        off+=w*h
    return b"".join(out)
class CPU:
    frontier_enabled=True
    motion_trials=True
    d01_byte_pixels=True
    d01_motion_dedup=None
    d01_leaf_metadata=None
    def __init__(self,n,sf):
        self.n=n;self.sf=sf;self.d01_leaf_reuse=dict(leaves=0,snapshots=0,plane_consumers=0,avoided_extractions=0,header_reuses=0)
        self.pending=None;self.generation=0;self.batches=0;self.groups=0;self.candidates_count=0
    def __getattr__(self,k):return getattr(self.n,k)
    def dispatch(self,batch):
        raw,length,tickets=batch.packed;data=bytearray(length);i=0
        for r in batch.requests:
            results=self.n.candidates([dict(size=r.size,qindex=r.qindex,ordinal=r.ordinal,coeff=list(v),prediction=list(r.pred)) for v in r.vectors])
            for v in results:
                need(v["status"]=="OK","numeric result scope")
                t=tickets[i];need(t.request is r,"ticket identity")
                sse=self.n.byte_sse(r.size,r.src,v["recon"])
                struct.pack_into("<iii",data,t.offset,i,0,sse)
                data[t.offset+12:t.offset+12+r.size*r.size]=bytes(v["recon"]);i+=1
        g=SimpleNamespace(metrics={"by_size":{16:0,32:0,64:0}})
        self.batches+=1;self.groups+=len(batch.requests);self.candidates_count+=i
        return AdaptiveGPU.decode_frontier(g,batch.requests,batch.packed,data)
    def submit_score_wave(self,rs):
        need(self.pending is None,"CPU wave credit")
        packed=prepare(rs,ac.scan_for,ac.validate_coeff,self.sf)
        self.generation+=1
        self.pending=(rs,self.dispatch(SimpleNamespace(requests=rs,packed=packed)),0)
        return self.generation
    def consume_score_wave(self,t,r):
        rs,values,i=self.pending;need(t==self.generation and r is rs[i],"CPU consume")
        self.pending=None if i+1==len(rs) else (rs,values,i+1)
        return values[i]
def run(a):
    with open(a.source,"rb") as f:prefix=f.read(2*1920*1080*3//2)
    need(sha(prefix)=="bc5e64847c906dfea8cd4734c8a0d1b26c03ffe3a871a028511d4f67fe3bd3b9","source prefix")
    need(sha(Path(a.ivf).read_bytes())=="f315d7b3eadbbfffb851aa7383832cc228ba62e3ae18fbcab44a84e2ad0e5da0","retained IVF")
    ref=subprocess.check_output(["ffmpeg","-nostdin","-v","error","-threads","1","-c:v","libdav1d","-i",a.ivf,"-frames:v","1","-f","rawvideo","-pix_fmt","yuv420p","pipe:1"],timeout=30)
    if a.full:
        g=(1920,1088);raw=edge_pad(prefix[len(prefix)//2:],(1920,1080));reference=edge_pad(ref,(1920,1080));visible=1080
    else:
        g=(640,384);raw=crop(prefix[len(prefix)//2:]);reference=crop(ref);visible=None
    need(sha(Path(a.native).read_bytes())=="3894789a975f48ff914d85ab224814a969fe97ee08d03e0e45373d7c7605cafe","native identity")
    manifest=json.loads(Path(a.manifest).read_text());pin=manifest["cost_pin"]
    reports=[];expected=None
    for mode in (("baseline","group") if a.full else ("baseline","wave","group")):
        enabled=mode!="baseline"
        sf=SourceFrame(g);sf.begin(0,reference,lambda _:None);sf.finish(0);sf.begin(1,raw,lambda _:None)
        with patch.dict(os.environ,{"GPU_AV1_CPU_PROJECTION":"avx2"}):
            n=NativeCPU(Path(a.native),g,max_frames=4,qindex=208,lane_cpu=a.cpu)
        n.d01_byte_pixels=True
        cpu=CPU(n,sf)
        with anchor_scope(True,n,ap.encode_frame) as anchor, cost_scope(pin,ap.encode_frame) as cost:
            # CPU wrapper delegates anchor to the actual native instance.
            l=Lookahead(ap.encode_frame,cpu,sf,cpu.dispatch,lambda i:i-1,group_fill=mode=="group") if enabled else None
            t=time.perf_counter_ns()
            with patch.dict(ap.encode_frame.__globals__,{"choose_sb":l.choose}) if enabled else nullcontext():
                tile,recon,ledger=ap.encode_frame(raw,1,cpu,g,reference=reference,rd_zero=True,partition_motion=True,radius=16,half=True,visible_height=visible)
            elapsed=time.perf_counter_ns()-t
            anchor_stats=anchor.finish();print("native_cost_pre_finish",cost.stats,flush=True);cost_stats=cost.finish()
        key=(sha(tile),sha(recon),sha(json.dumps(ledger,sort_keys=True,separators=(",",":")).encode()))
        if expected is None:expected=key
        else:need(key==expected,"full contextual output drift")
        r=dict(mode=mode,lookahead=enabled,wall_ns=elapsed,batches=cpu.batches,groups=cpu.groups,candidates=cpu.candidates_count,tile=key[0],recon=key[1],ledger=key[2],anchor_calls=anchor_stats["calls"],cost_calls=cost_stats["cost_calls"])
        if enabled:r["lookahead_stats"]=l.finish()
        reports.append(r);print(json.dumps(r,sort_keys=True),flush=True)
    a0,b=reports[0],reports[-1];need(all(a0[k]==row[k] for row in reports[1:] for k in ("groups","candidates","anchor_calls","cost_calls")),"same numerical/context work")
    report=dict(status="REAL_INTER_CPU_SAME_WORK",arms=reports,ratio=a0["wall_ns"]/b["wall_ns"],batch_reduction=1-b["batches"]/a0["batches"],formal_authority=False,scope=("real 1920x1080 native edge" if a.full else "real 640x384 cropped")+" inter picture, original contextual RD and entropy, CPU numeric transport emulation, no CUDA or full stream qualification")
    with open(a.out,"x") as f:json.dump(report,f,sort_keys=True)
    print(json.dumps(report,sort_keys=True),flush=True)
if __name__=="__main__":
    p=argparse.ArgumentParser()
    for k in ("source","ivf","native","manifest","out"):p.add_argument("--"+k,required=True)
    p.add_argument("--full",action="store_true");p.add_argument("--cpu",type=int,required=True);run(p.parse_args())
