"""Scoped physical pack/DMA witness, using the historical NVRTC driver and PanelHost.
Synthetic wire bytes test adapter only; real anchor equivalence is a separate retained contract.
"""
import ctypes as C
import hashlib,json,os,random,statistics,struct,subprocess,sys,time
from pathlib import Path
from nvrtc_driver import Device,compile_kernel,U

def need(x,msg):
    if not x:raise RuntimeError(msg)

def digest(x):return hashlib.sha256(x).hexdigest()

def fixture():
    rng=random.Random(208);full=bytearray();packed=bytearray();desc=bytearray()
    for i in range(140):
        nn=(256,1024,4096)[i%3]
        desc+=struct.pack("<III",len(full),len(packed),nn)
        r=rng.randbytes(116+4*nn)
        full+=r;packed+=r[:116]+r[116+nn:116+3*nn]
    return bytes(full),bytes(packed),bytes(desc)

def worker(cubin,out):
    full,expected,desc=fixture()
    with Device(Path(cubin).read_bytes()) as d:
        a,b,c=d.reserve([len(full),len(desc),len(expected)])
        d.upload(a,full);d.upload(b,desc)
        fn=d.function("compact_inter_return")
        d.invoke(fn,140,128,[a,b,c,U(140)])
        need(d.download(c,len(expected))==expected,"compact device exact")
        timings={"full":[],"compact":[]}
        for i in range(7):
            for mode in (("full","compact") if i%2==0 else ("compact","full")):
                t=time.perf_counter_ns()
                if mode=="full":result=d.download(a,len(full));want=full
                else:
                    d.invoke(fn,140,128,[a,b,c,U(140)])
                    result=d.download(c,len(expected));want=expected
                elapsed=time.perf_counter_ns()-t
                need(result==want,"DMA result exact")
                timings[mode].append(elapsed)
        report=dict(status="SCOPED_COMPACT_WIRE_GPU",regions=140,full_bytes=len(full),compact_bytes=len(expected),actual_d2h_bytes_saved=len(full)-len(expected),full_median_ns=statistics.median(timings["full"]),compact_median_ns=statistics.median(timings["compact"]),samples_ns=timings,device_peak_bytes=d.peak,exact=True,full_sha256=digest(full),compact_sha256=digest(expected),integrated_codec=False)
    with Path(out).open("x") as f:json.dump(report,f,sort_keys=True)

def supervised(plan_path,pin):
    from panel_host import PanelHost,load_witness,cgroup,check_limits
    p=Path(plan_path);need(digest(p.read_bytes())==pin,"plan identity")
    plan=json.loads(p.read_text())
    def asset(k):
        x=plan[k];a=Path(x["path"]);need(a.resolve()==a and digest(a.read_bytes())==x["sha256"],"asset "+k);return a
    need(plan["scope"]=="compact-wire-physical-v1" and plan["max_starts"]==1,"bounded scope")
    runner=asset("runner");need(runner==Path(__file__).resolve(),"runner identity")
    cubin=asset("cubin");witness=asset("witness")
    root=Path(plan["output"]);need(not root.exists(),"no replay")
    check_limits(cgroup(),cpus=(0,))
    host=PanelHost(load_witness(witness),timeout=45,diagnostic_cpus=(0,))
    with host.lease():
        host.admit(dict(scope="R8_E02_COMPACT_WIRE_PHYSICAL",regions=140))
        root.mkdir(mode=0o700)
        with (root/"worker.log").open("x") as log:
            host.invoke([sys.executable,"-B",str(runner),"worker",str(cubin),str(root/"report.json")],log)
    need(json.loads((root/"worker.resource.json").read_text())["status"]=="SCOPED_RESOURCE_PASS","resource witness")

if __name__=="__main__":
    if sys.argv[1]=="compile":
        Path(sys.argv[3]).write_bytes(compile_kernel(Path(sys.argv[2]).read_bytes()))
    elif sys.argv[1]=="worker":worker(sys.argv[2],sys.argv[3])
    elif sys.argv[1]=="supervise":supervised(sys.argv[2],sys.argv[3])
    else:raise ValueError("mode")
