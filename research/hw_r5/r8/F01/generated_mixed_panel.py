"""Current generated mixed graph subpanel, admitted nonholdout media only."""
import hashlib,json,sqlite3,sys
from pathlib import Path
from panel_host import PanelHost,load_witness,cgroup,check_limits,gpu_idle
from schedule_portfolio import need
def sha(p):
    with Path(p).open("rb") as f:return hashlib.file_digest(f,"sha256").hexdigest()
def run(path,pin):
    need(sha(path)==pin,"plan identity")
    p=json.loads(Path(path).read_text())
    need(p["source_head"]=="12ad8d2af01105be3a294a15a82e049859473672" and p["formal54"]==0,"scope")
    def asset(k):
        x=p[k];q=Path(x["path"]);need(q.is_absolute() and q.resolve()==q and sha(q)==x["sha256"],k);return q
    need(asset("runner")==Path(__file__).resolve(),"runner identity")
    exe,source,witness=[asset(k) for k in ("binary","source","witness")]
    need(p["cases"]==["chain","boundary-pressure"],"finite affected regression")
    root=Path(p["output"]);need(not root.exists(),"no replay")
    check_limits(cgroup(),cpus=(0,))
    root.mkdir(mode=0o700)
    host=PanelHost(load_witness(witness),timeout=90,diagnostic_cpus=(0,))
    rows={}
    with sqlite3.connect(root/"attempts.sqlite",isolation_level=None) as db:
        db.execute("PRAGMA synchronous=FULL")
        db.execute("CREATE TABLE attempts(case_id TEXT PRIMARY KEY,status TEXT)")
        for case in p["cases"]:
            with host.lease():
                host.admit(dict(scope="R8_F01_GENERATED_MIXED",case=case))
                db.execute("INSERT INTO attempts VALUES(?,'STARTED')",(case,))
                try:
                    cmd=[str(exe),"mixed",str(source),"observe"]
                    # Reuse the existing explicit test-only default policy,
                    # not a measured or qualified predictor.
                    if case=="boundary-pressure":cmd+=["220000","100000","100000","100000","100000","boundary","2","2","24"]
                    with (root/(case+".log")).open("x") as log:host.invoke(cmd,log)
                    gpu_idle()
                    row,trace=map(json.loads,(root/(case+".log")).read_text().splitlines())
                    res=json.loads((root/(case+".resource.json")).read_text())
                    need(res["status"]=="SCOPED_RESOURCE_PASS" and res["window"]["swap_out_pages"]==0 and res["after"]["swap_current"]==0,"resource")
                    need(row["exact"] and row["plan_identity"] and row["terminal_zero"] and row["context_destroyed"] and row["gpu_compute"]>0 and row["cpu_compute"]>0 and row["transfers"]>0,"mixed physical proof")
                    need(len(trace["observations"])==row["proofs"] and row["commits"]==12,"retirement")
                    rows[case]=row
                    db.execute("UPDATE attempts SET status='PASS' WHERE case_id=?",(case,))
                except BaseException:db.execute("UPDATE attempts SET status='FAIL' WHERE case_id=?",(case,));raise
    with (root/"report.json").open("x") as f:json.dump(dict(status="SCOPED_GENERATED_MIXED_PASS",rows=rows,full_f01_qualified=False,formal_authority=False),f,sort_keys=True)
if __name__=="__main__":run(*sys.argv[1:])
