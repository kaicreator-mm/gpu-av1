"""Scoped original GPU filter regression using existing host admission."""
import hashlib,json,sys
from pathlib import Path
from panel_host import PanelHost,load_witness,gpu_idle
from schedule_portfolio import need
def sha(p):
    with Path(p).open("rb") as f:return hashlib.file_digest(f,"sha256").hexdigest()
def run(path,pin):
    need(sha(path)==pin,"plan identity")
    p=json.loads(Path(path).read_text())
    need(p["head"]=="12ad8d2af01105be3a294a15a82e049859473672" and p["formal_authority"] is False,"scope")
    def asset(k):
        a=p[k];q=Path(a["path"]);need(q.is_absolute() and q.resolve()==q and sha(q)==a["sha256"],k);return q
    need(asset("runner")==Path(__file__).resolve(),"runner")
    script,source,cubin,witness,native,motion,cpu=map(asset,("script","input","cubin","witness","native","motion","cpu_report"))
    root=Path(p["output"]);need(not root.exists(),"no replay");root.mkdir(mode=0o700)
    host=PanelHost(load_witness(witness),timeout=180,diagnostic_cpus=(0,))
    with host.lease():
        host.admit(dict(scope="R8_F01_FILTER",geometry="640x384"))
        with (root/"filter.log").open("x") as log:
            host.invoke([sys.executable,"-B",str(script),"--repo",p["repo"],"--input",str(source),"--out",str(root/"gpu"),"--build",str(native.parent),"--route","sm70","--cubin",str(cubin),"--expected",str(cpu.parent)],log)
        gpu_idle()
    r=json.loads((root/"filter.resource.json").read_text())
    need(r["status"]=="SCOPED_RESOURCE_PASS" and r["window"]["swap_in_pages"]==r["window"]["swap_out_pages"]==0,"strict resource")
    q=json.loads((root/"gpu/report.json").read_text())
    need(q["failure_blocked"] and len(q["runs"])==1 and q["runs"][0]["dual_decoder_exact"] and q["runs"][0]["device"]["context_destroyed"],"actual physical filter")
    print("SCOPED_PHYSICAL_FILTER_PASS",flush=True)
if __name__=="__main__":run(*sys.argv[1:])
