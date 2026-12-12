"""Exact real-input benchmark against active packed Anchor + native portfolio."""
import argparse,hashlib,json,math,os,random,statistics,subprocess,time,unittest
from pathlib import Path
from bisect import bisect_left
from unittest.mock import patch
from contextlib import nullcontext
from codec_aligned import NativeCPU,edge_pad
import adaptive_partition as ap
from packed_anchor_adapter import packed_scope
from persistent_cost import cost_scope
from byte_score_bridge import ByteScore
from dc_prepare import PairTable,candidate_scope,module
from schedule_portfolio import need
import _r8_dc_threshold as ext
def sha(b):return hashlib.sha256(b).hexdigest()
class Tests(unittest.TestCase):
    def test_threshold(self):
        rng=random.Random(208)
        for n in (16,32,64):
            for a,b in [(bytes(n*n),bytes([255])*n*n),(bytes([255])*n*n,bytes(n*n)),(bytes([1])+bytes(n*n-1),bytes(n*n)),(bytes(n*n),bytes([1])+bytes(n*n-1))]+[(rng.randbytes(n*n),rng.randbytes(n*n)) for _ in range(100)]:
                expected=math.ceil((sum(a)-sum(b))/len(a))
                self.assertEqual(ext.scalar(a,b),expected)
                if ext.has_avx2():self.assertEqual(ext.avx2(a,b),expected)
    def test_invalid(self):
        for a,b in [(b"x",b"x"),(bytes(256),bytes(1024)),(bytearray(256),bytes(256))]:
            with self.assertRaises(ValueError):ext.scalar(a,b)

def run(a):
    f=1920*1080*3//2
    with open(a.source,"rb") as s:prefix=s.read(2*f)
    need(sha(prefix)=="bc5e64847c906dfea8cd4734c8a0d1b26c03ffe3a871a028511d4f67fe3bd3b9","source")
    need(sha(Path(a.ivf).read_bytes())=="f315d7b3eadbbfffb851aa7383832cc228ba62e3ae18fbcab44a84e2ad0e5da0","retained IVF")
    ref=subprocess.check_output(["ffmpeg","-nostdin","-v","error","-threads","1","-c:v","libdav1d","-i",a.ivf,"-frames:v","1","-f","rawvideo","-pix_fmt","yuv420p","pipe:1"],timeout=30)
    g=(1920,1088);raw=edge_pad(prefix[f:],(1920,1080));reference=edge_pad(ref,(1920,1080))
    need(sha(Path(a.native).read_bytes())=="3894789a975f48ff914d85ab224814a969fe97ee08d03e0e45373d7c7605cafe","native identity")
    manifest=json.loads(Path(a.manifest).read_text());pp=json.loads(Path(a.legacy).read_text())["packed"]
    pin=dict(path=str(Path(ext.__file__).resolve()),sha256=sha(Path(ext.__file__).read_bytes()))
    rows=[];keys=[];samples=[]
    original=ap.prepare_candidates
    for variant in ("baseline","scalar","avx2"):
        with patch.dict(os.environ,{"GPU_AV1_CPU_PROJECTION":"avx2"}):
            n=NativeCPU(Path(a.native),g,max_frames=4,qindex=208,lane_cpu=a.cpu)
        n.d01_byte_pixels=True;n.score_candidates=ByteScore(n)
        with packed_scope(n,ap.ac,pp["path"],pp["sha256"]) as anchor,cost_scope(manifest["cost_pin"],ap.encode_frame) as cost:
            lookup=PairTable(n,module(pin),variant if variant!="baseline" else "scalar")
            if variant=="baseline":
                # Real source blocks and predictions from active preparation.
                def capture(owner,src,pred,size,*args,**kw):
                    if type(pred) is not int and len(samples)<2048:
                        pred=bytes(pred);lev=n.inter_table(size);j=bisect_left(lev,((sum(src)-sum(pred))/len(src),-10000))
                        expected=set(lev[max(0,j-2):j+3]+[(0,0)])
                        samples.append((size,src,pred,expected))
                    return original(owner,src,pred,size,*args,**kw)
                # Capture in separate run to avoid contaminating timing.
                with patch.dict(ap.encode_frame.__globals__,{"prepare_candidates":capture}):
                    ap.encode_frame(raw,1,n,g,reference=reference,rd_zero=True,partition_motion=True,radius=16,half=True,visible_height=1080)
                # Benchmark exact pair construction on retained actual requests.
                def old(s,p,b):
                    lev=n.inter_table(s);j=bisect_left(lev,((sum(p)-sum(b))/len(p),-10000));return set(lev[max(0,j-2):j+3]+[(0,0)])
                tables={k:PairTable(n,module(pin),k) for k in ("scalar","avx2")}
                for size,src,pred,expected in samples:
                    need(old(size,src,pred)==expected and all(t.pairs(size,src,pred)==expected for t in tables.values()),"real pairs exact")
                timings={k:[] for k in ("baseline","scalar","avx2")}
                for round in range(7):
                    order=list(timings) if round%2==0 else list(reversed(timings))
                    for k in order:
                        fn=old if k=="baseline" else tables[k].pairs
                        t=time.perf_counter_ns()
                        for _ in range(5):
                            for size,src,pred,_ in samples:fn(size,src,pred)
                        timings[k].append((time.perf_counter_ns()-t)/(5*len(samples)))
                print("PAIR_TIMINGS",json.dumps({k:statistics.median(v) for k,v in timings.items()}),flush=True)
                # Capture run used actual provider; do not reuse mutable encoder session.
                capture_stats=cost.finish();anchor.finish()
            else:
                with candidate_scope(ap.encode_frame,n,pin,variant) as selected:
                    t=time.perf_counter_ns()
                    tile,recon,ledger=ap.encode_frame(raw,1,n,g,reference=reference,rd_zero=True,partition_motion=True,radius=16,half=True,visible_height=1080)
                    elapsed=time.perf_counter_ns()-t;stat=selected.finish()
                c=cost.finish();h=anchor.finish()
                key=(sha(tile),sha(recon),sha(json.dumps(ledger,sort_keys=True,separators=(",",":")).encode()));keys.append(key)
                rows.append(dict(variant=variant,wall_ns=elapsed,pair=stat,anchor=h,cost_calls=c["cost_calls"],expanded=c["expanded_calls"],tile=key[0],recon=key[1],ledger=key[2]))
                print(json.dumps(rows[-1],sort_keys=True),flush=True)
    # Fresh actual baseline, no capture or instrumentation in timed region.
    with patch.dict(os.environ,{"GPU_AV1_CPU_PROJECTION":"avx2"}):
        n=NativeCPU(Path(a.native),g,max_frames=4,qindex=208,lane_cpu=a.cpu)
    n.d01_byte_pixels=True;n.score_candidates=ByteScore(n)
    with packed_scope(n,ap.ac,pp["path"],pp["sha256"]) as anchor,cost_scope(manifest["cost_pin"],ap.encode_frame) as cost:
        t=time.perf_counter_ns()
        tile,recon,ledger=ap.encode_frame(raw,1,n,g,reference=reference,rd_zero=True,partition_motion=True,radius=16,half=True,visible_height=1080)
        elapsed=time.perf_counter_ns()-t;c=cost.finish();h=anchor.finish()
    key=(sha(tile),sha(recon),sha(json.dumps(ledger,sort_keys=True,separators=(",",":")).encode()));need(all(x==key for x in keys),"actual output equality")
    rows.insert(0,dict(variant="baseline",wall_ns=elapsed,anchor=h,cost_calls=c["cost_calls"],expanded=c["expanded_calls"],tile=key[0],recon=key[1],ledger=key[2]))
    need(all(r["anchor"]["calls"]==h["calls"] and r["cost_calls"]==c["cost_calls"] and r["expanded"]==c["expanded_calls"] for r in rows),"same work")
    report=dict(status="ACTUAL_NATIVE_CPU_PREPARATION",rows=rows,samples=len(samples),pair_timings=timings,medians={k:statistics.median(v) for k,v in timings.items()},formal_authority=False,scope="real 1080p inter picture with active packed Anchor/native portfolio; CPU score bridge, no physical GPU or full stream performance claim")
    with open(a.out,"x") as f:json.dump(report,f,sort_keys=True)
    print(json.dumps(report,sort_keys=True),flush=True)
if __name__=="__main__":
    p=argparse.ArgumentParser()
    for k in ("source","ivf","native","manifest","legacy","out"):p.add_argument("--"+k,required=True)
    p.add_argument("--cpu",type=int,required=True);run(p.parse_args())
