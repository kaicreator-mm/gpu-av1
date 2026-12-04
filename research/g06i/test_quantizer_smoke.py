#!/usr/bin/env python3
"""Minimal integration-development smoke; full quality/GPU matrix deferred."""
import argparse,json,subprocess
from pathlib import Path
from encode_cli import build,execute,NativeCPU,sha
from test_aligned import texture
from stream_cli import stream
from rate_control import RateControl
import check_wire,inter_wire
G=(640,384)
def main():
    p=argparse.ArgumentParser()
    p.add_argument("--out",type=Path,required=True);p.add_argument("--dav1d",type=Path,required=True)
    a=p.parse_args();a.out.mkdir(parents=True,exist_ok=False)
    lib,motion,_=build(a.out/"build");n=NativeCPU(lib,G,max_frames=8)
    assert n.inter_levels==inter_wire.LEVELS
    raw=b"".join(texture(*G,t) for t in range(2))
    prior=json.loads((Path(__file__).resolve().parent/"results/directional/cpu-report.json").read_text())["rows"][2]["variants"]["baseline"]
    rows=[]
    def decode(v,y,name):
        f=a.out/(name+".ivf");f.write_bytes(v);out=a.out/(name+".yuv")
        subprocess.run([str(a.dav1d),"-q","--threads","1","--strict","1","--muxer","yuv","-i",str(f),"-o",str(out)],check=True,timeout=30)
        assert out.read_bytes()==y
    for q in (128,160):
        n.set_quantizer(q);v,y,l,m=execute(raw,(0,),n,motion)
        if q==128:assert (sha(v),sha(y))==(prior["ivf_sha256"],prior["recon_sha256"])
        else:
            rec,fs,limits=check_wire.parse(v,"motion",lambda b:n.candidates([b])[0],G,max_frames=8,qindex=q)
            assert rec==y
            decode(v,y,"q160")
        rows.append(dict(qindex=q,bytes=len(v),sse=sum((x-z)**2 for x,z in zip(raw,y)),ivf_sha256=sha(v),recon_sha256=sha(y)))
    # One two-GOP fixture to ensure qindex changes are actually emitted and
    # consumed by the file stream, not merely selected by an isolated controller.
    n.set_quantizer(128);src=a.out/"input.yuv";src.write_bytes(b"".join(texture(*G,t) for t in range(6)))
    result=stream(src,a.out/"stream",G,3,n,motion,target_bps=10000)
    groups=[json.loads(s) for s in (a.out/"stream/groups.jsonl").read_text().splitlines()]
    assert [g["qindex"] for g in groups]==[128,144]
    assert all(g["rate_control"]["actual_bits"]>0 for g in groups)
    decode((a.out/"stream/output.ivf").read_bytes(),(a.out/"stream/recon.yuv").read_bytes(),"stream-feedback")
    report=dict(scope="CPU development smoke only, qctx3 fixed 128/160, two GOP feedback 128/144, dav1d exact, no full GPU or quality matrix",
        fixed=rows,stream=result,feedback=[g["rate_control"] for g in groups])
    (a.out/"report.json").write_text(json.dumps(report,sort_keys=True,indent=2)+"\n")
    print("REPORT",json.dumps(report),flush=True)
if __name__=="__main__":main()
