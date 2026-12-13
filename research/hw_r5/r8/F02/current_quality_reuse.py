"""Reuse exact native GOP40 output quality across CPU/GPU implementations.
No encoder invocation, paired performance qualification or holdout access.
"""
import hashlib,json,sys
from pathlib import Path
def need(ok,msg):
    if not ok:raise RuntimeError(msg)
def sha(p):
    with Path(p).open("rb") as f:return hashlib.file_digest(f,"sha256").hexdigest()
def run(plan_path,pin):
    need(sha(plan_path)==pin,"plan identity")
    p=json.loads(Path(plan_path).read_text())
    need(p["formal54"]==0 and p["source_head"]=="0ce092905bab24a23075b478e308cb220e0e50d0","scope")
    def asset(k):
        r=p[k];f=Path(r["path"]);need(f.resolve()==f and sha(f)==r["sha256"],k);return f
    need(asset("runner")==Path(__file__).resolve(),"runner")
    cpu=json.loads(asset("cpu_report").read_text())["reports"]
    gpu=json.loads(asset("gpu_report").read_text())
    b=cpu["BBB"]["candidate"]
    for k in ("ivf_sha256","recon_sha256"):
        need(b[k]==gpu[k] and sha(asset("gpu_"+k.split("_")[0]))==b[k] and sha(asset("cpu_"+k.split("_")[0]))==b[k],"same output "+k)
    need(gpu["dual_decode_exact"] and b["dual_decode_exact"] and gpu["frames"]==b["frames"]==120 and gpu["gop"]==b["gop"]==40 and gpu["lanes"]==3,"same strategy")
    other=cpu["Bigora"]["candidate"]
    need(sha(asset("bigora_ivf"))==other["ivf_sha256"] and sha(asset("bigora_recon"))==other["recon_sha256"] and other["dual_decode_exact"],"retained Bigora comparator")
    r={"status":"BBB_EXACT_QUALITY_REUSE_BIGORA_COMPARATOR_READY","source_head":p["source_head"],"BBB":{"gpu_fps_historical":gpu["fps"],"cpu_fps_historical":b["service_fps"],"same_ivf_recon":True,"y_psnr":b["y_psnr"],"payload_bytes":b["payload_bytes"],"quality_delta_db":0.0,"bytes_ratio":1.0},"Bigora":{"cpu_reference_y_psnr":other["y_psnr"],"cpu_reference_payload_bytes":other["payload_bytes"],"gpu_current_result":None},"paired_throughput_qualification":False,"formal_authority":False}
    with Path(p["output"]).open("x") as f:json.dump(r,f,sort_keys=True)
    print(json.dumps(r,sort_keys=True))
if __name__=="__main__":run(*sys.argv[1:])
