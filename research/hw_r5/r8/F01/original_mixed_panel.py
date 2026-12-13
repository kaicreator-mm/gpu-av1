"""Original SD/HD mixed I/P split-RD regression using current native producer.
Consumes retained exact CPU split outputs. No new scheduler or fallback.
"""
import hashlib,json,sqlite3,subprocess,sys,time
from pathlib import Path
from panel_host import PanelHost,load_witness,cgroup,check_limits,gpu_idle
from schedule_portfolio import need
HEAD="12ad8d2af01105be3a294a15a82e049859473672"
SUFFIXES=(".ivf",".yuv",".ledger",".proposals",".tile","-key.ledger","-key.proposals","-key.tile")
def sha(p):
    with Path(p).open("rb") as f:return hashlib.file_digest(f,"sha256").hexdigest()
def run(path,digest,mode):
    need(sha(path)==digest,"plan identity")
    p=json.loads(Path(path).read_text())
    need(p["source_head"]==HEAD and p["formal54"]==0 and p["mode"]=="sm70-fused" and p["cases"]==["SD","HD"],"scope")
    def pin(ref):
        q=Path(ref["path"]);need(q.is_absolute() and q.resolve()==q and sha(q)==ref["sha256"],"asset "+str(q));return q
    need(pin(p["runner"])==Path(__file__).resolve(),"runner")
    exe,alg,cubin,witness=[pin(p[k]) for k in ("binary","algorithm","cubin","witness")]
    rows={}
    for name,(w,h) in (("SD",(640,384)),("HD",(1920,1080))):
        a=p["inputs"][name];src=pin(a["source"]);need(src.stat().st_size>=w*h*3,"two-frame extent")
        need(set(a["reference"])==set(SUFFIXES),"all CPU witness fields")
        rows[name]=(w,h,src,{k:pin(v) for k,v in a["reference"].items()})
    if mode=="--check":
        print("PREFLIGHT PASS: two geometries, eight pinned CPU witnesses each; no GPU dispatch");return
    need(mode=="--execute" and p["owner_resource_first"]=="#28/7673526301","research admission")
    check_limits(cgroup(),cpus=(0,))
    root=Path(p["output"]);need(not root.exists(),"no replay");root.mkdir(mode=0o700)
    host=PanelHost(load_witness(witness),timeout=180,diagnostic_cpus=(0,))
    reports={}
    with sqlite3.connect(root/"attempts.sqlite",isolation_level=None) as db:
        db.execute("PRAGMA synchronous=FULL")
        db.execute("CREATE TABLE attempts(geometry TEXT PRIMARY KEY,status TEXT)")
        for name,(w,h,src,refs) in rows.items():
            d=root/name;d.mkdir();prefix=d/"mixed"
            with host.lease():
                host.admit(dict(scope="R8_F01_ORIGINAL_MIXED",geometry=name))
                db.execute("INSERT INTO attempts VALUES(?,'STARTED')",(name,))
                try:
                    t=time.monotonic_ns()
                    with (d/"mixed.log").open("x") as log:host.invoke([str(exe),str(alg),str(src),str(w),str(h),str(prefix),str(cubin),p["mode"]],log)
                    ns=time.monotonic_ns()-t;gpu_idle()
                    r=json.loads((d/"mixed.resource.json").read_text())
                    need(r["status"]=="SCOPED_RESOURCE_PASS" and r["window"]["swap_in_pages"]==r["window"]["swap_out_pages"]==0 and r["after"]["swap_current"]==0,"strict resource window")
                    a,b=map(json.loads,(d/"mixed.log").read_text().splitlines())
                    need(a["actual_mixed"] and a["split_rd"] and a["published_frames"]==2 and a["reference_imports"]==1 and a["normative_rd_commits"]==b["sb"] and a["inverse_blocks"]==a["inverse_compared"] and a["gpu_launches"]>0 and a["backing_live_device"]==a["backing_live_pinned"]==0,"actual codec physical linkage")
                    need(all(sha(str(prefix)+k)==sha(v) for k,v in refs.items()),"exact CPU split output/ledger/proposals/tile")
                except BaseException:db.execute("UPDATE attempts SET status='FAIL' WHERE geometry=?",(name,));raise
            try:
                for decoder in ("libdav1d","libaom-av1"):
                    target=d/(decoder+".yuv")
                    subprocess.run(["ffmpeg","-nostdin","-v","error","-xerror","-threads","1","-c:v",decoder,"-i",str(prefix)+".ivf","-pix_fmt","yuv420p","-f","rawvideo",str(target)],check=True,timeout=30)
                    need(sha(target)==sha(refs[".yuv"]),"fresh exact dual decode");target.unlink()
                report=dict(geometry=name,frames=2,service_fps=2e9/ns,encode_fps=2e9/b["wall_ns"],physical=a,codec=b,exact_cpu_witnesses=True,dual_decode_exact=True,formal_authority=False)
                with (d/"report.json").open("x") as f:json.dump(report,f,sort_keys=True)
                reports[name]=report;db.execute("UPDATE attempts SET status='PASS' WHERE geometry=?",(name,))
            except BaseException:db.execute("UPDATE attempts SET status='FAIL' WHERE geometry=?",(name,));raise
    with (root/"report.json").open("x") as f:json.dump(dict(status="SCOPED_ORIGINAL_MIXED_PASS",reports=reports,full_f01_qualified=False,formal_authority=False),f,sort_keys=True)
if __name__=="__main__":run(*sys.argv[1:])
