"""One distinct hard-cut resident candidate with independent sampled CPU SSE oracle.
No baseline rerun, no standalone kernel rerun, no formal or product authority.
"""
import argparse,io,json,os,sqlite3,subprocess,sys,time
from pathlib import Path
from unittest.mock import patch
from hashlib import sha256
from panel_host import PanelHost,gpu_idle,gpu_sample,cgroup
from schedule_portfolio import need
from stream_output import digest_file
from r7_child_motion import ChildReuseMotionGPU
FRAME=1920*1080*3//2

def load(a):
    need(digest_file(a.plan)==a.pin,"plan identity")
    p=json.loads(a.plan.read_text())
    need(p["schema"]=="r7.b01.scene-cut.v1" and p["frames"]==2 and p["max_invocations"]==1,"plan scope")
    need(digest_file(Path(__file__))==p["runner_sha256"],"runner identity")
    need(digest_file(a.manifest)==p["manifest_sha256"] and digest_file(a.witness)==p["witness_sha256"],"manifest/witness identity")
    m=json.loads(a.manifest.read_text())
    need(m["source_sha256"]==p["source_sha256"] and m["qindex"]==208,"source strategy")
    for name,digest in p["candidate_files"].items():
        need(digest_file(Path(__file__).with_name(name))==digest,"candidate identity")
    for e in [*m["assets"].values(),m["cost_pin"],m["entropy_pin"],p["cubin"]]:
        need(digest_file(Path(e["path"]))==e["sha256"],"asset identity")
    for item in p["scene_inputs"]:
        need(digest_file(Path(item["manifest"]))==item["manifest_sha256"],"scene manifest identity")
        sm=json.loads(Path(item["manifest"]).read_text())
        need(sm["source_sha256"]==item["source_sha256"],"scene source binding")
    return p,m

def oracle(raw,ref,g,x,y,n):
    """Independent exhaustive nonzero even-vector SSE with deterministic tie key."""
    w,h=g;px=x*32;py=y*32
    best=None
    for dy in range(-16,17,2):
        for dx in range(-16,17,2):
            if (dx==dy==0) or not(0<=px+dx<=w-n and 0<=py+dy<=h-n):continue
            e=0
            for off,scale in ((0,1),(w*h,2),(w*h+w*h//4,2)):
                pw=w//scale;size=n//scale
                a=off+py//scale*pw+px//scale
                b=off+(py+dy)//scale*pw+(px+dx)//scale
                for row in range(size):
                    i=a+row*pw;j=b+row*pw
                    e+=sum((u-v)**2 for u,v in zip(raw[i:i+size],ref[j:j+size]))
            key=(e,abs(dx)+abs(dy),dy,dx)
            if best is None or key<best:best=key
    need(best is not None,"oracle domain")
    return ((best[2]*8,best[3]*8),best[0])

def scene_raw(p):
    frames=[]
    for item in p["scene_inputs"]:
        sm=json.loads(Path(item["manifest"]).read_text())
        with Path(sm["source"]).open("rb") as f:frame=f.read(FRAME)
        need(len(frame)==FRAME and sha256(frame).hexdigest()==item["frame_sha256"],"scene frame identity")
        frames.append(frame)
    need(len(frames)==2,"scene input count")
    return b"".join(frames)

def child(a,p,m):
    from wide_persistent import run
    import adaptive_gpu,partition_motion_gpu
    need(os.environ.get("GPU_AV1_PROFILE_STAGES","0")=="0","profile scope")
    raw=scene_raw(p)
    need(len(raw)==2*FRAME and sha256(raw).hexdigest()==p["prefix_sha256"],"source prefix")
    samples=[];proof=[]
    class CheckedMotion(ChildReuseMotionGPU):
        def search(self,raw,ref,x,y,size,radius):
            first=self.pair is None
            result=super().search(raw,ref,x,y,size,radius)
            if first:
                blocks=((0,0,64),(0,0,32),(1,0,32),(0,1,32),(1,1,32),(28,16,64),(58,32,64),(59,33,32))
                need(all(self.table[b]==oracle(raw,ref,self.g,*b) for b in blocks),"scene cut CPU oracle parity")
                proof.append(dict(blocks=len(blocks),reference_sha256=sha256(ref).hexdigest(),source_sha256=sha256(raw).hexdigest(),reference_epoch=self.pair[0],exact=True))
            return result
    base=adaptive_gpu.AdaptiveGPU
    class Measured(base):
        def __init__(self,*args,**kwargs):
            super().__init__(*args,**kwargs)
            try:
                need(isinstance(self.partition_motion_gpu,CheckedMotion),"motion provider identity")
                samples.append(gpu_sample(cgroup()["path"],(1,1024**3)))
            except BaseException as exc:self.close(exc);raise
        def close(self,primary=None):
            if primary is None:
                try:samples.append(gpu_sample(cgroup()["path"],(1,1024**3)))
                except BaseException as exc:primary=exc
            return super().close(primary)
    fields=("qindex","batch_score","entropy_pin","cost_pin","resident_score","shared_source","compact_prediction","byte_pixels","cpu_projection","motion_trials","anchor_reuse","leaf_reuse","leaf_metadata","stream_ordered_io")
    kw={k:m[k] for k in fields}
    assets=dict(m["assets"],cubin=p["cubin"])
    start=time.monotonic_ns()
    with patch.object(adaptive_gpu,"AdaptiveGPU",Measured),patch.object(partition_motion_gpu,"PartitionMotionGPU",CheckedMotion):
        r=run(io.BytesIO(raw),a.out,frames=2,assets=assets,context_info={"r7_b01_child_reuse":True,"r7_scene_cut":True,"formal_authority":False},expected_source_sha256=p["prefix_sha256"],decode_timeout=30,lane_cpu=0,**kw)
    elapsed=time.monotonic_ns()-start
    d=r["context"]["device"];motion=d["partition_motion_gpu"]
    need(r["dual_decoder_exact"] and d["context_destroyed"] and not d["cleanup_errors"],"codec teardown")
    need(samples and all(x["bytes"]<=1024**3 for x in samples),"GPU sample bound")
    need(motion["integer_strategy"]=="r7_child_reuse" and motion["frames"]==1 and motion["computed_blocks"]==2550 and motion["score_ctas"]==589560 and motion["launches"]==10 and not motion["active"],"motion coverage")
    gpu_idle()
    info=dict(motion=motion,wall_ns=elapsed,frames=2,ivf_sha256=r["ivf_sha256"],recon_sha256=r["recon_sha256"],ledger_sha256=r["ledger_sha256"],device_bytes=d["device_plus_scratch"],gpu_samples=samples,dual_decoder_exact=True,context_destroyed=True,formal_authority=False)
    need(len(proof)==1 and proof[0]["exact"] and proof[0]["reference_epoch"]== (1,0),"scene oracle coverage")
    info["scene_oracle"]=proof[0]
    with (a.out/"b01.json").open("x") as f:json.dump(info,f,sort_keys=True,allow_nan=False)
    print(json.dumps(info,sort_keys=True),flush=True)

def parent(a,p,m):
    import importlib.util
    spec=importlib.util.spec_from_file_location("b01_witness",a.witness);w=importlib.util.module_from_spec(spec);spec.loader.exec_module(w)
    for item in p["scene_inputs"]:
        sm=json.loads(Path(item["manifest"]).read_text())
        need(digest_file(Path(sm["source"]))==item["source_sha256"],"scene source file identity")
    with sqlite3.connect("file:"+str(a.out.parent/"actual-pair-g1"/"attempts.sqlite")+"?mode=ro",uri=True) as old:
        need(old.execute("SELECT pin FROM plan").fetchall()==[(p["prior_pair_pin"],)] and old.execute("SELECT ordinal,arm,status FROM attempts ORDER BY ordinal").fetchall()==[(0,"A","PASS"),(1,"B","PASS")],"prior pair identity")
    with sqlite3.connect("file:"+str(a.out.parent/"closed-loop-g1"/"attempts.sqlite")+"?mode=ro",uri=True) as old:
        need(old.execute("SELECT pin FROM plan").fetchall()==[(p["prior_closed_loop_pin"],)] and old.execute("SELECT ordinal,arm,status FROM attempts ORDER BY ordinal").fetchall()==[(0,"C","PASS")],"prior closed-loop identity")
    a.out.mkdir(mode=0o700)
    db=sqlite3.connect(a.out/"attempts.sqlite",isolation_level=None);db.execute("PRAGMA synchronous=FULL")
    db.execute("CREATE TABLE attempts(ordinal INTEGER PRIMARY KEY,arm TEXT,status TEXT,receipt TEXT)")
    db.execute("CREATE TABLE plan(pin TEXT PRIMARY KEY)");db.execute("INSERT INTO plan VALUES(?)",(a.pin,))
    host=PanelHost(w,timeout=90,diagnostic_cpus=(0,))
    with host.lease():
        free=int(subprocess.check_output(["nvidia-smi","--query-gpu=memory.free","--format=csv,noheader,nounits"],text=True).strip())
        need(free>=2048,"GPU free margin")
        host.admit(dict(arm="D",scope="B01 one distinct scene cut resident encode"))
        db.execute("INSERT INTO attempts VALUES(0,'D','STARTED',NULL)")
        out=a.out/"D"
        try:
            cmd=[sys.executable,"-B",str(Path(__file__).resolve()),"--plan",str(a.plan),"--pin",a.pin,"--manifest",str(a.manifest),"--witness",str(a.witness),"--out",str(out),"--child"]
            with (a.out/"D.log").open("x") as log:host.invoke(cmd,log)
            rec=json.loads((out/"b01.json").read_text())
            need(rec["dual_decoder_exact"] and rec["context_destroyed"],"receipt scope")
            db.execute("UPDATE attempts SET status='PASS',receipt=? WHERE ordinal=0",(digest_file(out/"b01.json"),))
        except BaseException:
            db.execute("UPDATE attempts SET status='FAIL' WHERE ordinal=0");raise
        gpu_idle()
    db.close()
    print(json.dumps(dict(status="B01_SCENE_CUT_CANDIDATE",result=rec,exact=True,formal_authority=False),sort_keys=True),flush=True)
def main():
    ap=argparse.ArgumentParser()
    for k in ("plan","manifest","witness","out"):ap.add_argument("--"+k,type=Path,required=True)
    ap.add_argument("--pin",required=True);ap.add_argument("--child",action="store_true");a=ap.parse_args()
    p,m=load(a)
    if a.child:child(a,p,m)
    else:parent(a,p,m)
if __name__=="__main__":main()
