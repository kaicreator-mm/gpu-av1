"""S09 existing fixed search and fractional BatchMotion; A variants disabled."""
import argparse,json,os,signal
from pathlib import Path
from unittest.mock import patch
from physical_hw_r2 import FLAGS,isolated_environment,git_identity,decoder_identity,decode,need,sha,CAP
from encode_cli import NativeCPU,execute,build,bounded_gpu,guard,cuda_source
from physical_frontier_check import idle
from test_hw_r2_integration import changing_frames
from test_cdef import G
from resident_motion import ResidentMotion

def validate(m,half,profile):
    d=m["device"];r=d["reference_residency"];e=r["epoch"]
    need(profile["physical"] is True and "sm70" in profile["capabilities"],"real SM70")
    need(d["context_destroyed"] and not d["cleanup_errors"] and d["device_plus_scratch"]<=CAP,"resource retirement")
    need(d["motion_variant"]=="reference" and r["managed"] and r["retired"] and r["active"] is None,"managed motion")
    need(e["published"]==4 and e["last_epoch"]==3 and e["active"] is None,"four frame epochs")
    need(r["source_uploads"]==r["reference_uploads"]==r["consumed_pairs"]==2,"two actual pairs")
    c=m["codec_operations"]["counts"];need(c["av1.motion.search:cuda.motion"]==2,"actual motion dispatch")
    if half:
        need(d["prediction_variant"]=="reference" and c["av1.motion.batch:cuda.batch"]==2,"actual batch dispatch")
        need(len(d["residual"])==2 and all(len(x["chunks"])==2 and sum(y["lanes"] for y in x["chunks"])==360 and all(y["prediction_ms"]>0 and y["bytes"]==y["lanes"]*3*4172 for y in x["chunks"]) for x in d["residual"]),"prediction/residual consumers")
        need(d["launches"]==18,"two radius32 motion + two prediction/residual chunks per P")
    else:need(d["launches"]==4 and "residual" not in d,"fixed motion launches")

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--out",required=True,type=Path);p.add_argument("--expected-head",required=True)
    p.add_argument("--bin-dir",required=True,type=Path);p.add_argument("--decoder-sha256",required=True,nargs=2)
    p.add_argument("--host-only",action="store_true")
    a=p.parse_args();identity=git_identity(a.expected_head);decoders=decoder_identity(a.bin_dir,a.decoder_sha256)
    need(os.sched_getaffinity(0)=={0},"CPU0 affinity")
    out=a.out.resolve();out.mkdir(parents=True,exist_ok=False)
    scope=None;before=None
    try:
        if not a.host_only:scope=bounded_gpu();before=idle()
        config=dict(FLAGS,GPU_AV1_EXPERIMENTAL_CODEC_OPERATIONS="1")
        with patch.dict(os.environ,isolated_environment(os.environ,config),clear=True):
            lib,motion,cubin=build(out/"build",not a.host_only,True)
        raw=changing_frames();keys=(0,2);runs=[]
        prior=json.loads((Path(__file__).parent/"results/hw-r2-slice09-smoke/report.json").read_text())["motion"]
        for label,half,radius in (("fixed",False,16),("batch_half",True,32)):
            expected=None
            for mode in (("cpu",) if a.host_only else ("cpu","cuda")):
                gpu=mode=="cuda";profile=[]
                if gpu:idle()
                orig=ResidentMotion.close
                def capture(self,primary=None):
                    if self.d is not None:profile.append(dict(self.d.hardware_profile))
                    return orig(self,primary)
                with patch.dict(os.environ,isolated_environment(os.environ,config),clear=True),patch.object(ResidentMotion,"close",capture):
                    n=NativeCPU(lib,G,max_frames=8,qindex=176,hardware_mode="reference")
                    v,y,l,m=execute(raw,keys,n,motion,cubin if gpu else None,rd_zero=True,half=half,radius=radius,batch=gpu and half)
                hashes=dict(ivf_sha256=sha(v),recon_sha256=sha(y),ledger_sha256=sha(json.dumps(l,sort_keys=True,separators=(",",":")).encode()))
                if not gpu:expected=(v,y,l)
                else:
                    need(expected==(v,y,l),"CPU/physical exact motion codec")
                    need(len(profile)==1,"actual device profile");validate(m,half,profile[0])
                if not half:need(all(hashes[k]==prior[k] for k in hashes),"prior fixed motion parity")
                need([f["generation"] for f in l["frames"]]==[1,1,2,2],"two GOP generations")
                fraction=sum(any(x%16 for x in b["mv"]) for f in l["frames"] if not f["key"] for b in f["blocks"])
                if half:need(fraction>0,"actual fractional decisions")
                runs.append(dict(label=label,mode=mode,bytes=len(v),fractional_blocks=fraction,profile=profile[0] if gpu else None,metrics=m,**hashes))
                print("RUN",label,mode,len(v),fraction,m["wall_ms"],flush=True)
            dest=out/label;dest.mkdir();decode(guard,decoders,dest,v,y)
        need(git_identity(a.expected_head)==identity,"source changed")
        r=dict(schema="hw-r2.motion-lifecycle.v1",physical_cuda=not a.host_only,source=identity,scope=scope,before=before,
            after=guard.gpu_snapshot(require_idle=False) if not a.host_only else None,geometry=G,frames=4,keys=keys,qindex=176,
            input_sha256=sha(raw),cuda_source_sha256=sha(cuda_source(True)),cubin_sha256=sha(cubin) if cubin else None,
            decoders=decoders,runs=runs,dual_decoder_exact=True,promotion=False)
        tmp=out/"report.json.tmp";tmp.write_text(json.dumps(r,indent=2,sort_keys=True)+"\n");tmp.replace(out/"report.json")
        print("LIFECYCLE_PASS",flush=True)
    finally:
        if scope is not None:signal.setitimer(signal.ITIMER_REAL,0)
if __name__=="__main__":main()
