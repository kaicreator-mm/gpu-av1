"""CPU-only real-input check of mandatory zero-motion numerical readiness.
Use the actual pinned inherited native CPU and retained decoded reference.
Not a claim that the complete rolling motion leaf waves are ready together.
"""
import argparse,hashlib,json,os,struct,subprocess
from pathlib import Path
from types import SimpleNamespace
from contextlib import ExitStack
from unittest.mock import patch
from schedule_portfolio import need
from candidate_frontier import Request
from ready_aggregate import groups,pack,split
from motion_frontier import prepare
from resident_source import SourceFrame
from codec_aligned import NativeCPU,edge_pad
from adaptive_gpu import AdaptiveGPU
import adaptive_partition as ap
import ac_wire as ac
from persistent_anchor import anchor_scope

def sha(b):return hashlib.sha256(b).hexdigest()
def read(p,h):
    b=Path(p).read_bytes();need(sha(b)==h,"asset identity");return b

def evaluate(native,requests):
    out=[]
    for r in requests:
        desc=[dict(size=r.size,qindex=r.qindex,ordinal=r.ordinal,coeff=list(v),prediction=list(r.pred)) for v in r.vectors]
        values=native.candidates(desc)
        for v in values:
            if v["status"]=="OK":v["sse"]=native.byte_sse(r.size,r.src,v["recon"])
        out.append(values)
    return tuple(out)

def run(args):
    source=Path(args.source);frame=1920*1080*3//2
    with source.open("rb") as f:prefix=f.read(2*frame)
    need(len(prefix)==2*frame and sha(prefix)=="bc5e64847c906dfea8cd4734c8a0d1b26c03ffe3a871a028511d4f67fe3bd3b9","retained source prefix")
    read(args.ivf,"f315d7b3eadbbfffb851aa7383832cc228ba62e3ae18fbcab44a84e2ad0e5da0")
    ref=subprocess.check_output(["ffmpeg","-nostdin","-v","error","-xerror","-threads","1","-c:v","libdav1d","-i",args.ivf,"-frames:v","1","-f","rawvideo","-pix_fmt","yuv420p","pipe:1"],timeout=30)
    need(len(ref)==frame,"retained first reconstruction extent")
    pixels=edge_pad(prefix[frame:],(1920,1080));reference=edge_pad(ref,(1920,1080))
    read(args.native,"3894789a975f48ff914d85ab224814a969fe97ee08d03e0e45373d7c7605cafe")
    with patch.dict(os.environ,{"GPU_AV1_CPU_PROJECTION":"avx2"}):
        n=NativeCPU(Path(args.native),(1920,1088),max_frames=4,qindex=208,lane_cpu=args.cpu)
    n.d01_byte_pixels=True
    sf=SourceFrame((1920,1088));sf.begin(0,edge_pad(prefix[:frame],(1920,1080)),lambda _:None);sf.finish(0);sf.begin(1,pixels,lambda _:None)
    w,h=1920,1088;planes=(pixels[:w*h],pixels[w*h:w*h*5//4],pixels[w*h*5//4:])
    waves=[];leaves=0
    # Four separated SBs across the retained picture, root and all split leaves.
    # All predictions are explicit ZERO from the same published reference;
    # actual mode/context selection and other motion trials are deliberately absent.
    with anchor_scope(True,n,ap.encode_frame) as anchor:
        for bx,by in ((0,0),(5,3),(14,8),(28,14)):
            ordinal=n.blocks_per_frame+(by*(w//64)+bx)*3
            for x,y,size in [(2*bx,2*by,64)]+[(2*bx+i,2*by+j,32) for j in range(2) for i in range(2)]:
                wave=[];leaves+=1
                for p,sz in enumerate((size,size//2,size//2)):
                    pw=w if p==0 else w//2;px=x*(32 if p==0 else 16);py=y*(32 if p==0 else 16)
                    raw=b"".join(planes[p][(py+j)*pw+px:(py+j)*pw+px+sz] for j in range(sz))
                    pred=ap.reference_prediction(reference,(w,h),p,px,py,sz,(0,0),byte_pixels=True)
                    a=ap.prepare_candidates(n,raw,pred,sz,p,x,y,1,ordinal+p,None,True)
                    if a["vectors"]:
                        wave.append(Request(1,x,y,p,ordinal+p,sz,208,raw,bytes(pred),tuple(tuple(v) for v in a["vectors"]),trial=(size,(0,0),0),reference_epoch=0))
                if wave:waves.append(tuple(wave))
        anchor.finish()
    ws=tuple(waves);need(ws,"real numerical work")
    batches=tuple(groups(ws));total_groups=sum(map(len,ws));total_candidates=sum(len(r.vectors) for wave in ws for r in wave)
    baseline=tuple(evaluate(n,wave) for wave in ws)
    decoded=[];input_bytes=output_bytes=0
    for logical in batches:
        batch=pack(logical,ac.scan_for,ac.validate_coeff,sf)
        raw,length,ts=batch.packed;input_bytes+=len(raw);output_bytes+=length
        values=evaluate(n,batch.requests)
        data=bytearray(length)
        for i,t in enumerate(ts):
            # Emulate output encoding with actual native CPU numeric result.
            # Nonconforming arithmetic is not silently mapped; this probe
            # refuses it rather than manufacturing a device error encoding.
            k=next(k for k,r in enumerate(batch.requests) if r is t.request)
            z=values[k][t.local];need(z["status"]=="OK","real numerical status")
            struct.pack_into("<iii",data,t.offset,i,0,z["sse"])
            data[t.offset+12:t.offset+12+t.request.size*t.request.size]=bytes(z["recon"])
        g=SimpleNamespace(metrics={"by_size":{16:0,32:0,64:0}})
        decoded.extend(split(batch,AdaptiveGPU.decode_frontier(g,batch.requests,batch.packed,data)))
    def canon(items):
        return [[[(z["ordinal"],z["status"],z["sse"],sha(bytes(z["recon"]))) for z in group] for group in wave] for wave in items]
    need(canon(decoded)==canon(baseline),"real aggregate numerical identity")
    report=dict(status="CPU_REAL_INPUT_NUMERICAL_PROOF",leaves=leaves,logical_waves=len(ws),aggregate_batches=len(batches),groups=total_groups,candidates=total_candidates,avoided_submissions=len(ws)-len(batches),input_bytes=input_bytes,output_bytes=output_bytes,reference_sha256=sha(ref),source_sha256=sha(prefix),same_numeric_results=True,scope="mandatory ZERO inter numerical alternatives on four sampled SBs; no actual rolling-motion producer integration, CUDA or throughput claim",formal_authority=False)
    with open(args.out,"x") as f:json.dump(report,f,sort_keys=True)
    print(json.dumps(report,sort_keys=True),flush=True)
if __name__=="__main__":
    p=argparse.ArgumentParser()
    for name in ("source","ivf","native","out"):p.add_argument("--"+name,required=True)
    p.add_argument("--cpu",type=int,required=True);run(p.parse_args())
