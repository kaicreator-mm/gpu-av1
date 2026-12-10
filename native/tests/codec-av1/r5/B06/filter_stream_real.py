"""Actual B06 filter and immutable LAST witness using existing codec."""
import argparse,json,os,subprocess,sys
from pathlib import Path
from hashlib import sha256

def need(ok,why):
    if not ok:raise RuntimeError(why)
def digest(x):return sha256(x).hexdigest()
def main():
    p=argparse.ArgumentParser()
    for n in ("repo","input","out","build"):p.add_argument("--"+n,type=Path,required=True)
    p.add_argument("--route",choices=("cpu","sm70"),required=True)
    p.add_argument("--expected",type=Path)
    p.add_argument("--cubin",type=Path)
    a=p.parse_args();a.out.mkdir()
    sys.path.insert(0,str(a.repo/"research/g06i"))
    from encode_cli import NativeCPU,build,cuda_source,guard
    from codec_aligned import encode,MotionEncoder
    from adaptive_gpu import AdaptiveGPU
    from filter_boundary import FilterBoundary,ORDER
    g=(640,384);f=368640;raw=a.input.read_bytes();need(len(raw)==2*f,"pair extent")
    if a.route=="cpu":
        lib,motion,_=build(a.build,False,False)
        cubin=None
    else:
        lib,motion=a.build/"native.so",a.build/"motion.so"
        os.environ["GPU_AV1_EXPERIMENTAL_LOOP_FILTERS"]="1"
        os.environ["GPU_AV1_EXPERIMENTAL_FILTER_CHAIN"]="1"
        need(a.cubin is not None,"explicit pinned compiled SM70 input")
        cubin=a.cubin.read_bytes()
        (a.out/"filter.cubin").write_bytes(cubin)
    rows=[]
    for tag,stages in ([("all",ORDER),("omitted",())] if cubin is None else [("all",ORDER)]):
        nat=NativeCPU(lib,g,max_frames=4,qindex=160)
        device=AdaptiveGPU(cubin,nat) if cubin else None
        boundary=FilterBoundary(nat,stages,device)
        options=dict(adaptive=True,adaptive_inter=True,partition_motion=True)
        if stages:options.update(deblock_level=32,deblock_chroma=24,deblock_sharpness=2,cdef_params=(4,8,2,6,1),restoration=8)
        try:
            v,y,l=encode(raw,(0,),boundary,MotionEncoder(motion,fast_anchor=True,compact=True,radius=16,rd_zero=True),**options)
        except BaseException as e:
            if device:device.close(e)
            raise
        metrics=device.close() if device else None
        r=boundary.records
        need(len(r)==2 and boundary.epoch.active is None and boundary.epoch.published==1,"ordered epoch")
        need(r[1]["reference_sha256"]==r[0]["filtered_sha256"]==l["frames"][1]["reference_sha256"],"actual filtered LAST")
        need(all(x["filtered_sha256"]==digest(y[i*f:(i+1)*f]) for i,x in enumerate(r)),"selected recon")
        if stages:
            need(any(x["chain"][0]["input_sha256"]!=x["filtered_sha256"] for x in r),"nontrivial filter")
            for x in r:need(tuple(s["stage"] for s in x["chain"])==ORDER and all(u["output_sha256"]==w["input_sha256"] for u,w in zip(x["chain"],x["chain"][1:])),"filter order")
        else:need(all(x["omitted"]==list(ORDER) and not x["chain"] for x in r),"explicit omission")
        if metrics:
            m=metrics["loop_filters"]
            need(metrics["context_destroyed"] and not metrics["cleanup_errors"] and metrics["ac"]==0 and metrics["device_plus_scratch"]<=128*1024*1024,"physical release and filter-only scope")
            need(m["calls"]==dict(deblock=2,cdef=2,restoration=2) and m["chain_frames"]==2 and not m["chain_active"] and not m["publication_pending"],"physical stages")
        path=a.out/(tag+".ivf");path.write_bytes(v)
        for dec in ("libdav1d","libaom-av1"):
            got=subprocess.check_output(["ffmpeg","-v","error","-threads","1","-c:v",dec,"-i",str(path),"-frames:v","2","-pix_fmt","yuv420p","-f","rawvideo","-"],timeout=30)
            need(got==y,"dual decoder "+dec)
        row=dict(tag=tag,ivf_sha256=digest(v),recon_sha256=digest(y),records=r,dual_decoder_exact=True,device=metrics)
        if a.expected:
            expected=json.loads((a.expected/"report.json").read_text())["runs"][0]
            need(v==(a.expected/"all.ivf").read_bytes() and {k:v for k,v in row.items() if k!="device"}=={k:v for k,v in expected.items() if k!="device"},"paired route exact")
        rows.append(row);print("B06_STREAM",a.route,tag,row["ivf_sha256"],flush=True)
    # Fail closed on invalid stage after actual first filter; no frame publication.
    nat=NativeCPU(lib,g,max_frames=4,qindex=160)
    device=AdaptiveGPU(cubin,nat) if cubin else None
    bad=FilterBoundary(nat,ORDER,device)
    bad.begin_frame(0,True,None);pixels=raw[:f];bad.begin_filter_chain(0,pixels,g,ORDER)
    post=bad.deblock(pixels,g,None,32,24,2)
    try:bad.restoration(post,g,8,post)
    except ValueError as e:
        need(bad.failed,"failure latch")
        try:bad.publish_frame(0,post)
        except ValueError:pass
        else:raise AssertionError("invalid publication")
        need(bad.epoch.published==-1,"no invalid reference")
        if device:
            try:device.close(e)
            except ValueError:pass
            need(device.d.context_destroyed,"failure context retired")
    else:raise AssertionError("out of order accepted")
    (a.out/"report.json").write_text(json.dumps(dict(route=a.route,input_sha256=digest(raw),runs=rows,failure_blocked=True,product_qualified=False),sort_keys=True,indent=2)+"\n")
    print("B06_PASS",a.route,len(rows),flush=True)
if __name__=="__main__":main()
