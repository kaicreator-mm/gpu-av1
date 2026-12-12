"""Bounded CPU-only native regression using exact active source tree.
No GPU test, codec encode, or production qualification.
"""
import hashlib,json,sys,subprocess,os,time
from pathlib import Path
def need(ok,msg):
    if not ok:raise ValueError(msg)
TARGETS=("data_smoke","core_contract","runtime_contract","executor_contract","rate_contract","continuous_contract","key_profile_contract","event_contract","hetero_credits_real","hetero_host_profile_real","hetero_cpu_graph_real","hetero_cpu_epoch_real","hetero_physical_contract","hetero_group_physical_contract")
def run(source,inventory,out):
    need(not out.exists(),"exclusive build directory")
    entries=json.loads(inventory.read_text())
    need(type(entries) is dict and len(entries)>100,"native inventory extent")
    verified=0
    for name,expected in entries.items():
        p=source/name
        # Runtime mirror can lack unrelated test assets; do not silently accept
        # drift in present files. CMake requires the configured source tree.
        if not p.is_file():continue
        raw=p.read_bytes();actual=hashlib.sha1(b"blob "+str(len(raw)).encode()+b"\0"+raw).hexdigest()
        need(actual==expected,"source drift: "+name);verified+=1
    need(verified==len(entries),"incomplete native source mirror")
    out.mkdir(mode=0o700)
    start=time.monotonic_ns()
    with (out/"configure.log").open("x") as log:
        subprocess.run(["cmake","-S",str(source/"native"),"-B",str(out/"build"),"-DCMAKE_BUILD_TYPE=Release"],stdout=log,stderr=subprocess.STDOUT,check=True,timeout=60)
    with (out/"build.log").open("x") as log:
        subprocess.run(["cmake","--build",str(out/"build"),"--parallel","4","--target",*TARGETS],stdout=log,stderr=subprocess.STDOUT,check=True,timeout=180)
    cmd=["ctest","--test-dir",str(out/"build"),"--output-on-failure","-R","^("+"|".join(TARGETS)+")$"]
    result=subprocess.run(cmd,text=True,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,timeout=90)
    (out/"ctest.log").write_text(result.stdout)
    print(result.stdout,flush=True)
    need(result.returncode==0 and f"0 tests failed out of {len(TARGETS)}" in result.stdout and "Skipped" not in result.stdout,"CPU regression coverage")
    report=dict(tests=list(TARGETS),passed=len(TARGETS),source_blobs=verified,inventory_sha256=hashlib.sha256(inventory.read_bytes()).hexdigest(),wall_ns=time.monotonic_ns()-start,scope="native CPU-only contracts, no original AV1/GPU qualification",formal_authority=False)
    (out/"report.json").write_text(json.dumps(report,sort_keys=True)+"\n")
    print(json.dumps(report,sort_keys=True),flush=True)
if __name__=="__main__":run(*map(Path,sys.argv[1:]))
