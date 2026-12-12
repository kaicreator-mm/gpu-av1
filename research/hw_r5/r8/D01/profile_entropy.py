"""Profile the actual inherited native entropy route on a real fixed GOP.
CPU driver fixture only; capture selected ordered syntax for isolated replay.
"""
import argparse,io,json,os,hashlib,time
from pathlib import Path
from contextlib import nullcontext
from ordered_syntax import ordered_scope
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
from combined_stream_probe import StreamFixture
from packed_anchor_adapter import packed_scope
from persistent_cost import cost_scope
from persistent_entropy import entropy_scope
from schedule_portfolio import need
import adaptive_partition as ap

def sha(b):return hashlib.sha256(b).hexdigest()
def run(a):
    with open(a.source,"rb") as s:prefix=s.read(2*1920*1080*3//2)
    need(sha(prefix)=="bc5e64847c906dfea8cd4734c8a0d1b26c03ffe3a871a028511d4f67fe3bd3b9","source")
    need(sha(Path(a.native).read_bytes())=="3894789a975f48ff914d85ab224814a969fe97ee08d03e0e45373d7c7605cafe","native")
    m=json.loads(Path(a.manifest).read_text());pp=json.loads(Path(a.legacy).read_text())["packed"]
    root=Path(a.out);root.mkdir(mode=0o700)
    g=(1920,1088);owner=wide_owner(120,fixed=True);epoch=rolling_epoch_type(FrameEpoch)(owner,2);sf=SourceFrame(g)
    enc=private_module(ap,"r8_d01_profile_partition").encode_frame
    with patch.dict(os.environ,{"GPU_AV1_CPU_PROJECTION":"avx2"}):
        n=NativeCPU(Path(a.native),g,max_frames=4,qindex=208,lane_cpu=a.cpu)
    n.d01_byte_pixels=True;dev=StreamFixture(n,sf,owner,epoch)
    dev.d01_leaf_metadata=dict(predictions=0,pixel_predictions=0,selected_predictions=0,selected_hashes=0,prefix_checks=0,dense_positions_avoided=0)
    sink=StreamOutput(root/"stream",width=1920,height=1080,fps=30,frames=2,packet_cap=50000,context={"cpu_driver_fixture":True})
    samples=[];profiles=[]
    try:
        with packed_scope(n,enc.__globals__["ac"],pp["path"],pp["sha256"]) as anchor,cost_scope(m["cost_pin"],enc,dev) as cost,entropy_scope(m["entropy_pin"],enc) as entropy:
            original=entropy.encode;fn=entropy.fn;native_ns=0
            def timed_fn(*args):
                nonlocal native_ns
                t=time.perf_counter_ns()
                try:return fn(*args)
                finally:native_ns+=time.perf_counter_ns()-t
            def capture(rows,*args,**kw):
                nonlocal native_ns
                # Snapshot outside measured native entropy call, no selected-row changes.
                saved=[(dict(r),tuple(c)) for r,c in rows]
                native_ns=0;t=time.perf_counter_ns()
                tile,ledger=original(rows,*args,**kw)
                elapsed=time.perf_counter_ns()-t
                samples.append(dict(rows=saved,args=args,kwargs=kw,tile_sha256=sha(tile),ledger_sha256=sha(json.dumps(ledger,sort_keys=True,separators=(",",":")).encode())))
                profiles.append(dict(symbols=len(rows),cdf_tables=len({tuple(c) for _,c in rows}),total_ns=elapsed,native_ns=native_ns,marshal_and_ledger_ns=elapsed-native_ns))
                return tile,ledger
            entropy.fn=timed_fn
            with ordered_scope(enc,entropy,2) if a.ordered else nullcontext() as gate:
                original=enc.__globals__["ac"].entropy
                with patch.object(enc.__globals__["ac"],"entropy",capture):
                    result=encode_stream(io.BytesIO(prefix),sink,frames=2,native=dev,owner=owner,prior=codec.prior,selected_header=selected_header,encode_frame=enc,edge_pad=edge_pad,visible_pixels=visible_pixels,device=dev,expected_source_sha256=sha(prefix))
                syntax_gate=gate.finish() if gate is not None else None
            cost.finish();anchor.finish();e=entropy.finish(2)
        r=sink.seal(timeout=60)
        need(r["ivf_sha256"]=="f315d7b3eadbbfffb851aa7383832cc228ba62e3ae18fbcab44a84e2ad0e5da0" and r["dual_decoder_exact"],"actual selected parity")
        with (root/"syntax.json").open("x") as f:json.dump(samples,f,separators=(",",":"))
        report=dict(status="ACTUAL_NATIVE_ENTROPY_PROFILE",frames=profiles,stream_wall_ns=result["wall_ns"],ivf=r["ivf_sha256"],recon=r["recon_sha256"],ledger=r["ledger_sha256"],entropy=e,ordered_syntax=syntax_gate,syntax_sha256=sha((root/"syntax.json").read_bytes()),formal_authority=False,scope="real two-frame CPU-emulated resident driver; entropy actual native function, capture outside measured stage")
        with (root/"report.json").open("x") as f:json.dump(report,f,sort_keys=True)
        print(json.dumps(report,sort_keys=True),flush=True)
    except BaseException:
        if not sink.sealed:sink.abort()
        raise

if __name__=="__main__":
    p=argparse.ArgumentParser()
    for k in ("source","native","manifest","legacy","out"):p.add_argument("--"+k,required=True)
    p.add_argument("--ordered",action="store_true");p.add_argument("--cpu",type=int,required=True);run(p.parse_args())
