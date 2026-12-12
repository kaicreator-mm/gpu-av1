"""Two-arm bounded CPU closed-loop witness; no GPU or formal54.
Actual BBB crop, exact original Anchor vs packed inter adapter. External dual decode.
"""
import argparse,hashlib,json,sqlite3,subprocess,time,os
from pathlib import Path
from unittest.mock import patch
from encode_cli import NativeCPU,execute
from persistent_anchor import anchor_scope
from packed_anchor_adapter import packed_scope
from adaptive_partition import encode_frame
from byte_score_bridge import ByteScore
def sha(b):return hashlib.sha256(b).hexdigest()
def digest(p):
    with p.open("rb") as f:return hashlib.file_digest(f,"sha256").hexdigest()
def need(ok,msg):
    if not ok:raise RuntimeError(msg)
def crop(raw):
    result=[];off=0
    for scale in (1,2,2):
        w,h=1920//scale,1080//scale;x,y=640//scale,320//scale;cw,ch=640//scale,384//scale
        plane=raw[off:off+w*h];need(len(plane)==w*h,"source extent");off+=w*h
        result.append(b"".join(plane[(y+j)*w+x:(y+j)*w+x+cw] for j in range(ch)))
    return b"".join(result)
def main():
    p=argparse.ArgumentParser()
    for k in ("plan","source","native","motion","packed","out"):p.add_argument("--"+k,type=Path,required=True)
    p.add_argument("--pin",required=True);a=p.parse_args()
    need(digest(a.plan)==a.pin,"plan pin")
    plan=json.loads(a.plan.read_text())
    need(plan["schema"]=="r7.b02.cpu-closed-loop-pair.v2" and plan["order"]==["A","B"] and plan["max_cpu_encode_invocations"]==2 and plan["prior_consumed"]==1 and plan["tx_select"] is False and plan["frames"]==[0,1] and plan["qindex"]==208,"plan scope")
    for f,k in ((a.source,"source_sha256"),(a.native,"native_sha256"),(a.motion,"motion_sha256"),(a.packed,"packed_sha256"),(Path(__file__),"runner_sha256"),(Path(__file__).with_name("packed_anchor_adapter.py"),"adapter_sha256"),(Path(__file__).with_name("byte_score_bridge.py"),"bridge_sha256")):need(digest(f)==plan[k],k)
    need(os.sched_getaffinity(0)=={0} and os.environ.get("GPU_AV1_CPU_PROJECTION")=="avx2","CPU scope")
    prior_db=a.out.parent/"closed-loop-g1"/"attempts.sqlite"
    with sqlite3.connect("file:"+str(prior_db)+"?mode=ro",uri=True) as prior:
        need(prior.execute("SELECT pin FROM plan").fetchall()==[(plan["prior_plan_sha256"],)] and prior.execute("SELECT ordinal,arm,status FROM attempts ORDER BY ordinal").fetchall()==[(0,"A","FAIL")],"prior failure identity")
    a.out.mkdir(parents=True,exist_ok=True)
    db=sqlite3.connect(a.out/"attempts.sqlite",isolation_level=None);db.execute("PRAGMA synchronous=FULL");db.execute("CREATE TABLE IF NOT EXISTS plan(pin TEXT PRIMARY KEY)");db.execute("INSERT OR IGNORE INTO plan VALUES(?)",(a.pin,));need(db.execute("SELECT pin FROM plan").fetchall()==[(a.pin,)],"plan drift")
    db.execute("CREATE TABLE IF NOT EXISTS attempts(ordinal INTEGER PRIMARY KEY,arm TEXT,status TEXT,receipt TEXT)")
    with a.source.open("rb") as f:raw=b"".join(crop(f.read(1920*1080*3//2)) for _ in range(2))
    previous=None;results=[]
    for i,arm in enumerate(plan["order"]):
        db.execute("BEGIN IMMEDIATE")
        try:
            need(db.execute("SELECT ordinal,arm,status FROM attempts ORDER BY ordinal").fetchall()==[(j,x,"PASS") for j,x in enumerate(plan["order"][:i])],"budget HOLD")
            db.execute("INSERT INTO attempts VALUES(?,?,?,NULL)",(i,arm,"STARTED"));db.commit()
        except BaseException:db.rollback();raise
        try:
            native=NativeCPU(a.native,(640,384),max_frames=4,qindex=208,hardware_mode="reference")
            native.d01_byte_pixels=True
            native.score_candidates=ByteScore(native)
            scope=anchor_scope(True,native,encode_frame) if arm=="A" else packed_scope(native,encode_frame.__globals__["ac"],a.packed,plan["packed_sha256"])
            with scope as anchor:
                start=time.monotonic_ns()
                ivf,recon,ledger,metrics=execute(raw,(0,),native,a.motion,adaptive=True,adaptive_inter=True,tx_select=False,rd_zero=True)
                elapsed=time.monotonic_ns()-start
                stats=anchor.finish()
            need(stats["inter_calls"]>0,"no inter anchor coverage")
            if arm=="B":need(stats["packed_inter_calls"]==stats["inter_calls"],"packed coverage")
            f=a.out/(arm+".ivf");f.write_bytes(ivf)
            for dec in ("libdav1d","libaom-av1"):
                result=subprocess.run(["/usr/bin/ffmpeg","-v","error","-threads","1","-c:v",dec,"-i",str(f),"-f","rawvideo","-pix_fmt","yuv420p","-"],capture_output=True,timeout=30)
                need(result.returncode==0 and result.stdout==recon,"dual decode "+dec)
            if previous is not None:need(previous==(ivf,recon,ledger),"closed loop output drift")
            previous=(ivf,recon,ledger)
            r=dict(arm=arm,frames=2,source_crop_sha256=sha(raw),ivf_sha256=sha(ivf),recon_sha256=sha(recon),ledger_sha256=sha(json.dumps(ledger,sort_keys=True,default=lambda x: x.hex() if isinstance(x,bytes) else str(x)).encode()),bytes=len(ivf),wall_ns=elapsed,fps=2e9/elapsed,anchor=stats,dual_decode_exact=True,gpu=False,formal_authority=False)
            blob=json.dumps(r,sort_keys=True,allow_nan=False).encode();(a.out/(arm+".json")).write_bytes(blob)
            db.execute("UPDATE attempts SET status='PASS',receipt=? WHERE ordinal=?",(sha(blob),i));results.append(r)
        except BaseException:
            db.execute("UPDATE attempts SET status='FAIL' WHERE ordinal=?",(i,));raise
    db.close()
    print(json.dumps(dict(status="CPU_CLOSED_LOOP_PAIR",results=results,exact=True,speedup=results[0]["wall_ns"]/results[1]["wall_ns"]),sort_keys=True),flush=True)
if __name__=="__main__":main()
