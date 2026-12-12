"""Real two-picture native stream using inherited CPU-emulated resident driver.
No GPU context; actual native cost, packed anchor and entropy, fresh dual decode.
"""
import argparse,io,json,os,hashlib,time
from contextlib import nullcontext
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
from codec_aligned import NativeCPU,edge_pad,visible_pixels,codec
from wide_quantizer import private_module
from wide_persistent import encode_stream
from wide_reference import wide_owner
from wide_epoch import rolling_epoch_type
from resource_contract import FrameEpoch
from resident_source import SourceFrame
from rolling_refs import selected_header
from stream_output import StreamOutput
from resident_cpu_probe import Fixture
from resident_lookahead import ResidentLookahead
from combined_resident import preparation
from packed_anchor_adapter import packed_scope
from persistent_cost import cost_scope
from persistent_entropy import entropy_scope
from schedule_portfolio import need
import adaptive_partition as ap
import _r8_dc_threshold as ext

def sha(x):return hashlib.sha256(x).hexdigest()

class StreamFixture(Fixture):
    def begin_frame(self,i,key,ref):self.epoch.begin(i,key,ref)
    def stage_source(self,i,raw):self.source_frame.begin(i,raw,lambda _:None)
    def publish_frame(self,i,raw):
        self.epoch.publish(i,raw);self.source_frame.finish(i)

def run(a):
    f=1920*1080*3//2
    with open(a.source,"rb") as s:prefix=s.read(2*f)
    need(sha(prefix)=="bc5e64847c906dfea8cd4734c8a0d1b26c03ffe3a871a028511d4f67fe3bd3b9","source")
    need(sha(Path(a.native).read_bytes())=="3894789a975f48ff914d85ab224814a969fe97ee08d03e0e45373d7c7605cafe","native")
    m=json.loads(Path(a.manifest).read_text());pp=json.loads(Path(a.legacy).read_text())["packed"]
    p=Path(ext.__file__).resolve();pin=dict(path=str(p),sha256=sha(p.read_bytes()))
    root=Path(a.out);root.mkdir(mode=0o700)
    rows=[]
    for candidate in (False,True):
        g=(1920,1088);owner=wide_owner(120,fixed=True)
        epoch=rolling_epoch_type(FrameEpoch)(owner,2);sf=SourceFrame(g)
        # The actual production byte path uses private module globals.
        enc=private_module(ap,"r8_c01_private_partition").encode_frame
        with patch.dict(os.environ,{"GPU_AV1_CPU_PROJECTION":"avx2"}):
            n=NativeCPU(Path(a.native),g,max_frames=4,qindex=208,lane_cpu=a.cpu)
        n.d01_byte_pixels=True
        dev=StreamFixture(n,sf,owner,epoch)
        dev.d01_leaf_metadata=dict(predictions=0,pixel_predictions=0,selected_predictions=0,selected_hashes=0,prefix_checks=0,dense_positions_avoided=0)
        sink=StreamOutput(root/("B" if candidate else "A"),width=1920,height=1080,fps=30,frames=2,packet_cap=50000,context={"cpu_driver_fixture":True})
        try:
            with packed_scope(n,enc.__globals__["ac"],pp["path"],pp["sha256"]) as anchor,cost_scope(m["cost_pin"],enc,dev) as cost,entropy_scope(m["entropy_pin"],enc) as entropy:
                with preparation(enc,dev,pin,"auto") if candidate else nullcontext() as lookup:
                    adapter=ResidentLookahead(enc,dev,owner,dev.binding,dev.provider) if candidate else None
                    t=time.perf_counter_ns()
                    with patch.dict(enc.__globals__,{"choose_sb":adapter.choose}) if candidate else nullcontext():
                        receipt=encode_stream(io.BytesIO(prefix),sink,frames=2,native=dev,owner=owner,prior=codec.prior,selected_header=selected_header,encode_frame=enc,edge_pad=edge_pad,visible_pixels=visible_pixels,device=dev,expected_source_sha256=sha(prefix))
                    elapsed=time.perf_counter_ns()-t
                    dc=lookup.finish() if candidate else None
                    agg=adapter.finish() if candidate else None
                    if candidate:need(dc["pairs"]==agg["lookahead"]["prepared"]==agg["lookahead"]["prepared_consumed"],"combined retirement")
                c=cost.finish();h=anchor.finish();e=entropy.finish(2)
            er=epoch.report();b=dev.binding.finish(dict(dev.metrics,frame_epoch=er));w=dev.wave.report()
            need(w["groups"]==b["groups"]==er["admitted_frontier_groups"]==dev.metrics["frontier_groups"] and w["waves"]==dev.d.launches==dev.metrics["frontier_batches"]==w["collected"]==w["enqueued"] and w["candidates"]==dev.metrics["frontier_ac"] and dev.provider.pending is None and dev.transaction.state=="ready" and sf.frame is None and er["active"] is None,"stream provider retirement")
            report=sink.seal(timeout=60)
            row=dict(candidate=candidate,elapsed_ns=elapsed,stream=receipt,ivf=report["ivf_sha256"],recon=report["recon_sha256"],ledger=report["ledger_sha256"],dual=report["dual_decoder_exact"],binding=b,wave=w,anchor_calls=h["calls"],cost_calls=c["cost_calls"],entropy_symbols=e["symbols"],entropy_frames=e["frames"],dc=dc,aggregate=agg)
            rows.append(row);print(json.dumps(row,sort_keys=True),flush=True)
        except BaseException:
            if not sink.sealed:sink.abort()
            raise
    x,y=rows
    need(all(x[k]==y[k] for k in ("ivf","recon","ledger","binding","anchor_calls","cost_calls","entropy_symbols","entropy_frames")) and x["dual"] and y["dual"] and x["wave"]["candidates"]==y["wave"]["candidates"],"combined same-work stream parity")
    r=dict(status="COMBINED_CPU_DRIVER_STREAM_EXACT",rows=rows,submission_reduction=1-y["wave"]["waves"]/x["wave"]["waves"],formal_authority=False,scope="real two-frame 1080p Q208 fixed GOP, native entropy and dual decode, inherited resident transaction with CPU-emulated driver; no actual CUDA or throughput qualification")
    with (root/"report.json").open("x") as f:json.dump(r,f,sort_keys=True)
    print("SUMMARY",json.dumps({k:v for k,v in r.items() if k!="rows"}),flush=True)

if __name__=="__main__":
    p=argparse.ArgumentParser()
    for k in ("source","native","manifest","legacy","out"):p.add_argument("--"+k,required=True)
    p.add_argument("--cpu",type=int,required=True);run(p.parse_args())
