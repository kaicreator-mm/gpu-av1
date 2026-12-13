"""Bounded physical F01 P-fault subpanel. Preflight is CPU-only.
Execution requires controller-bound exact current qualification/plan authority.
No new lease mechanism, no automatic replay, no formal holdout.
"""
import hashlib,json,sqlite3,sys
from pathlib import Path
from panel_host import PanelHost,load_witness,cgroup,check_limits,gpu_idle
from schedule_portfolio import need

HEAD="0ce092905bab24a23075b478e308cb220e0e50d0"
def sha(p):
    with Path(p).open("rb") as f:return hashlib.file_digest(f,"sha256").hexdigest()
def load(path,pin):
    need(sha(path)==pin,"plan identity")
    p=json.loads(Path(path).read_text())
    need(p["schema"]=="r8.f01.wide-compact-fault.v1" and p["source_head"]==HEAD and p["cases"]==["first","second"] and p["max_starts"]==2 and p["formal54"]==0,"scope")
    def asset(k):
        ref=p[k];f=Path(ref["path"])
        need(f.is_absolute() and f.resolve()==f and sha(f)==ref["sha256"],"asset "+k);return f
    need(asset("runner")==Path(__file__).resolve(),"runner")
    args=[asset(k) for k in ("binary","algorithm","source","cubin","witness")]
    need(args[2].stat().st_size>=3*1920*1080*3//2,"source extent")
    return p,args,asset
def main(path,pin,mode):
    p,args,asset=load(path,pin)
    if mode=="--check":
        print(json.dumps(dict(status="PREFLIGHT_ONLY",cases=p["cases"],source_head=HEAD,dispatch=False),sort_keys=True));return
    need(mode=="--execute" and p.get("qualification_authority") is not None,"controller admission required")
    # The authoritative receipt is supplied by the external controller after
    # actual typed predecessor acceptance and cumulative budget reservation.
    # This runner does not issue such a receipt or adjudicate qualification.
    a=json.loads(asset("qualification_authority").read_text())
    need(a["source_head"]==HEAD and a["E02_accepted"] is True and a["task"]=="R8-F01" and a["cases"]==p["cases"] and a["max_starts"]==2 and a["formal54"]==0,"physical scope receipt")
    root=Path(p["output"]);need(not root.exists(),"no replay")
    check_limits(cgroup(),cpus=(0,))
    root.mkdir(mode=0o700)
    binary,alg,source,cubin,witness=args
    host=PanelHost(load_witness(witness),timeout=90,diagnostic_cpus=(0,))
    with sqlite3.connect(root/"attempts.sqlite",isolation_level=None) as db:
        db.execute("PRAGMA synchronous=FULL")
        db.execute("CREATE TABLE attempts(mode TEXT PRIMARY KEY,status TEXT NOT NULL)")
        for case in p["cases"]:
            with host.lease():
                host.admit(dict(scope="R8_F01_WIDE_COMPACT_P_FAULT",case=case))
                db.execute("INSERT INTO attempts VALUES(?,'STARTED')",(case,))
                try:
                    with (root/(case+".log")).open("x") as log:
                        host.invoke([str(binary),str(alg),str(source),str(cubin),case],log)
                    gpu_idle()
                    r=json.loads((root/(case+".resource.json")).read_text())
                    need(r["status"]=="SCOPED_RESOURCE_PASS" and r["window"]["swap_out_pages"]==0 and r["after"]["swap_current"]==0,"resource completion")
                    s=(root/(case+".log")).read_text()
                    need("PASS wide compact P fault "+case in s and "no_P_publication=1" in s,"actual fault receipt")
                    db.execute("UPDATE attempts SET status='PASS' WHERE mode=?",(case,))
                except BaseException:
                    db.execute("UPDATE attempts SET status='FAIL' WHERE mode=?",(case,));raise
        need(db.execute("SELECT mode,status FROM attempts ORDER BY mode").fetchall()==[("first","PASS"),("second","PASS")],"complete subpanel")
    with (root/"report.json").open("x") as f:json.dump(dict(status="SCOPED_FAULT_SUBPANEL_PASS",source_head=HEAD,formal_authority=False,full_f01_qualified=False,logs={case:sha(root/(case+".log")) for case in p["cases"]}),f,sort_keys=True)
if __name__=="__main__":main(*sys.argv[1:])
