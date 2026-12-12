"""Exercise inherited prepared resident transaction + actual native inter encoder.
CPU-emulated driver; no CUDA calls, no physical qualification.
"""
import argparse,hashlib,json,os,struct,subprocess,time
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
from codec_aligned import NativeCPU,edge_pad
import adaptive_partition as ap
import ac_wire as ac
from test_inter_lookahead import CPU,sha
from test_prepared_resident import Device
from driver import D,V
from motion_frontier import MOTION,prepare
from resource_contract import FrameEpoch,BufferTransaction
from score_scheduler import ScoreWave
from resident_source import SourceFrame
from wide_reference import wide_owner
from wide_epoch import rolling_epoch_type
from wide_frontier_binding import RollingWaveBinding
from resident_dispatch import bind_deferred
from resident_lookahead import ResidentLookahead
from packed_anchor_adapter import packed_scope
from persistent_cost import cost_scope
from persistent_entropy import entropy_scope
from adaptive_gpu import AdaptiveGPU
from schedule_portfolio import need

class Driver(Device):
    def __init__(self,g,ptrs):
        super().__init__(ptrs)
        self.g=g;self.raw=None;self.fenced=False
        self.calls_io=[]
        self.buffers=[(ptrs[0],MOTION.layout.max_input),(ptrs[1],MOTION.layout.max_output),(ptrs[2],g.source_frame.capacity)]
    def upload(self,p,raw):
        need(p is self.g.ps[0],"descriptor upload")
        self.raw=raw;self.fenced=False;self.calls_io.append("upload")
    def memset(self,p,v,n):need(p is self.g.ps[1] and v==255,"sentinel")
    def record(self,event,stream):
        need(event is self.g.done and stream is self.g.stream,"event identity")
        self.fenced=True
    def event_sync(self,event):need(event is self.g.done and self.fenced,"result fence")
    def download(self,p,length):
        g=self.g
        need(p is g.ps[1] and self.fenced,"download ownership")
        _,tx,batch,variant,sizes,start=g.provider.pending
        raw,n,tickets=batch.packed;need(raw==self.raw and n==length and tx==g.transaction.active,"driver transaction")
        out=bytearray(length);i=0
        for r in batch.requests:
            values=g.n.candidates([dict(size=r.size,qindex=r.qindex,ordinal=r.ordinal,coeff=list(v),prediction=list(r.pred)) for v in r.vectors])
            for z in values:
                t=tickets[i];need(t.request is r and z["status"]=="OK","native numeric result")
                struct.pack_into("<iii",out,t.offset,i,0,g.n.byte_sse(r.size,r.src,z["recon"]))
                out[t.offset+12:t.offset+12+r.size*r.size]=bytes(z["recon"]);i+=1
        need(i==len(tickets),"ticket extent");self.calls_io.append("download")
        return bytes(out)

class Fixture(CPU):
    def __init__(self,n,sf,owner,epoch):
        super().__init__(n,sf);self.native=n;self.source_frame=sf;self.epoch=epoch
        self.mixed_enabled=True;self.closed=self.failed=False;self.small_kernels={}
        self.stage_ns=None;self.ps=[D(10),D(20)];self.source_ptr=D(30)
        self.stream=V(40);self.resident_kernel=V(50);self.done=V(60)
        self.transaction=BufferTransaction((MOTION.layout.max_input,MOTION.layout.max_output),0,128*1024**2)
        self.wave=ScoreWave("cuda_frontier",ac.scan_for,ac.validate_coeff,resident=sf,motion_prepare=prepare)
        self.d=Driver(self,[*self.ps,self.source_ptr])
        self.metrics=dict.fromkeys("batches ac compact_batches compact_ac frontier_batches frontier_groups frontier_ac frontier_saved_launches upload_bytes download_bytes wall_ms".split(),0)
        self.metrics["by_size"]={16:0,32:0,64:0}
        self.provider=bind_deferred(self,prepared=True)
        self.binding=RollingWaveBinding(self,owner)
        self.submit_score_wave=self.binding.submit;self.consume_score_wave=self.binding.consume
    def _score_variant(self,variant,kernel,sizes):return variant,kernel
    def _count_small(self,*args):pass
    def decode_frontier(self,*args):return AdaptiveGPU.decode_frontier(self,*args)

def run(a):
    f=1920*1080*3//2
    with open(a.source,"rb") as s:prefix=s.read(2*f)
    need(sha(prefix)=="bc5e64847c906dfea8cd4734c8a0d1b26c03ffe3a871a028511d4f67fe3bd3b9","source")
    need(sha(Path(a.ivf).read_bytes())=="f315d7b3eadbbfffb851aa7383832cc228ba62e3ae18fbcab44a84e2ad0e5da0","reference IVF")
    ref=subprocess.check_output(["ffmpeg","-nostdin","-v","error","-threads","1","-c:v","libdav1d","-i",a.ivf,"-frames:v","1","-f","rawvideo","-pix_fmt","yuv420p","pipe:1"],timeout=30)
    g=(1920,1088);raw=edge_pad(prefix[f:],(1920,1080));reference=edge_pad(ref,(1920,1080))
    need(sha(Path(a.native).read_bytes())=="3894789a975f48ff914d85ab224814a969fe97ee08d03e0e45373d7c7605cafe","native")
    manifest=json.loads(Path(a.manifest).read_text());old=json.loads(Path(a.legacy).read_text());pp=old["packed"]
    # Two prior frames with identical reconstructed reference; actual rolling
    # owner chooses the older slot through its existing diagnostic route.
    rows=[];keys=[]
    for candidate in (False,True):
        owner=wide_owner(120,fixed=True);epoch=rolling_epoch_type(FrameEpoch)(owner,4);sf=SourceFrame(g)
        for i in range(2):
            plan=owner.begin(i,reference,None if i==0 else reference)
            epoch.begin(i,plan.key,plan.reference);sf.begin(i,reference,lambda _:None)
            epoch.publish(i,reference);sf.finish(i);owner.publish_selected(plan,reference)
        p=owner.begin(2,raw,reference,diagnostic_oldest=True);need(p.selected_index==0,"non-last reference")
        epoch.begin(2,False,p.reference);sf.begin(2,raw,lambda _:None)
        with patch.dict(os.environ,{"GPU_AV1_CPU_PROJECTION":"avx2"}):
            n=NativeCPU(Path(a.native),g,max_frames=4,qindex=208,lane_cpu=a.cpu)
        n.d01_byte_pixels=True
        gpu=Fixture(n,sf,owner,epoch)
        gpu.d01_leaf_metadata=dict(predictions=0,pixel_predictions=0,selected_predictions=0,selected_hashes=0,prefix_checks=0,dense_positions_avoided=0)
        with packed_scope(n,ap.ac,pp["path"],pp["sha256"]) as anchor, cost_scope(manifest["cost_pin"],ap.encode_frame,gpu) as cost:
            adapter=ResidentLookahead(ap.encode_frame,gpu,owner,gpu.binding,gpu.provider) if candidate else None
            from contextlib import nullcontext
            t=time.perf_counter_ns()
            with patch.dict(ap.encode_frame.__globals__,{"choose_sb":adapter.choose}) if candidate else nullcontext():
                tile,recon,ledger=ap.encode_frame(raw,2,gpu,g,reference=p.reference,rd_zero=True,partition_motion=True,radius=16,half=True,visible_height=1080)
            elapsed=time.perf_counter_ns()-t
            stats=adapter.finish() if candidate else None
            cost_stats=cost.finish();anchor_stats=anchor.finish()
        epoch.publish(2,recon);sf.finish(2);owner.publish_selected(p,recon)
        er=epoch.report();binding=gpu.binding.finish(dict(gpu.metrics,frame_epoch=er))
        w=gpu.wave.report();pr=gpu.provider.prepared.report()
        need(w["waves"]==w["enqueued"]==w["collected"]==gpu.metrics["frontier_batches"]==pr["launches"]==gpu.d.launches
             and w["groups"]==binding["groups"]==er["admitted_frontier_groups"]==gpu.metrics["frontier_groups"]
             and w["candidates"]==gpu.metrics["frontier_ac"] and gpu.provider.pending is None
             and gpu.transaction.state=="ready" and sf.frame is None and er["active"] is None
             and binding["remapped_groups"]==binding["groups"],"actual provider accounting")
        key=(sha(tile),sha(recon),sha(json.dumps(ledger,sort_keys=True,separators=(",",":")).encode()));keys.append(key)
        row=dict(candidate=candidate,wall_ns=elapsed,tile=key[0],recon=key[1],ledger=key[2],wave=w,binding=binding,prepared=pr,epoch=er,anchor_calls=anchor_stats["calls"],cost_calls=cost_stats["cost_calls"],aggregation=stats)
        rows.append(row);print(json.dumps(row,sort_keys=True),flush=True)
    need(keys[0]==keys[1] and all(rows[0][k]==rows[1][k] for k in ("anchor_calls","cost_calls")) and rows[0]["binding"]==rows[1]["binding"] and rows[0]["wave"]["candidates"]==rows[1]["wave"]["candidates"],"same-work exact output")
    result=dict(status="RESIDENT_PROVIDER_CPU_DRIVER_FIXTURE",rows=rows,batch_reduction=1-rows[1]["wave"]["waves"]/rows[0]["wave"]["waves"],formal_authority=False,scope="actual rolling owner, native packed anchor/cost, prepared resident dispatcher and original contextual consumer; emulated CUDA driver, no physical launch or timing claim")
    with open(a.out,"x") as f:json.dump(result,f,sort_keys=True)
    print(json.dumps(result,sort_keys=True),flush=True)
if __name__=="__main__":
    p=argparse.ArgumentParser()
    for k in ("source","ivf","native","manifest","legacy","out"):p.add_argument("--"+k,required=True)
    p.add_argument("--cpu",type=int,required=True);run(p.parse_args())
