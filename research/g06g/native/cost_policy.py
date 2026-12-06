"""Exact-scope CPU wave calibration; no device/emulator cost promotion."""
import json,os,platform
from pathlib import Path
from hashlib import sha256
from resource_contract import need
from statistics import median

VERSION="hw-r2-cpu-cost-v3"
def identity(native):
    paths=[Path(__file__),Path(__file__).with_name("score_scheduler.py"),
           Path(__file__).with_name("scheduling_policy.py"),Path(__file__).with_name("backend.py"),
           Path(__file__).with_name("cpu_workers.py"),Path(__file__).with_name("candidate_frontier.py"),Path(__file__).with_name("resource_contract.py")]
    import ac_wire,inverse_cli
    paths.extend((Path(ac_wire.__file__),Path(inverse_cli.__file__)))
    cpuinfo=Path("/proc/cpuinfo").read_text()
    cpu_model=next((l.split(":",1)[1].strip() for l in cpuinfo.splitlines() if l.startswith("model name")),"unknown")
    return json.loads(json.dumps(dict(version=VERSION,kind="real_cpu_process",cpu_model=cpu_model,
        profile=native.hw_profile.report(),binary=sha256(Path(native.lib._name).read_bytes()).hexdigest(),
        sources={p.name:sha256(p.read_bytes()).hexdigest() for p in paths},qindex=native.qindex,
        geometry=native.geometry,sse=native.hw_variant.id,projection=native.hw_projection_variant.id,python=platform.python_version(),
        os=platform.release(),omp_threads=os.environ.get("OMP_NUM_THREADS"),
        omp_bind=os.environ.get("OMP_PROC_BIND"),omp_places=os.environ.get("OMP_PLACES"))))

def shape(requests):
    # The sparse16 ABI fixes coefficient capacity; group by actual
    # transform size and candidate count. Calibration uses distinct
    # coefficient/pixel snapshots rather than assuming content equality.
    return tuple((r.size,len(r.vectors)) for r in requests)

def key(requests):return json.dumps(shape(requests),separators=(",",":"))

def choose_row(row):
    # Independent ABBA sample pairs, conservative margin, no singleton promotion.
    a=row["reference_ns"];b=row["paired_ns"]
    need(type(a) is list and type(b) is list and len(a)==len(b) and len(a)<=32
         and all(type(t) is int and t>0 for t in a+b),"invalid cost samples")
    if len(a)<8:return "cpu_reference","insufficient_samples"
    if median(b)*1.10<median(a) and sum(y<x for x,y in zip(a,b))>=len(a)*.75:
        return "cpu_paired","measured_margin"
    return "cpu_reference","no_measured_advantage"

class CostTable:
    def __init__(self,document,expected):
        self.rows={};self.reason="no_cost_table"
        if document is None:return
        if expected.get("kind")!="real_cpu_process" or document.get("identity")!=expected:
            self.reason="stale_or_foreign_cost_table";return
        need(document.get("metric")=="wave_process_time_ns" and document.get("protocol")=="ABBA","cost protocol")
        rows=document.get("rows")
        need(type(rows) is dict and len(rows)<=128,"cost row bound")
        for k,v in rows.items():
            need(type(k) is str and len(k)<=256,"cost shape")
            self.rows[k]=choose_row(v)
        self.reason="missing_workload_cost"
    def choose(self,requests,limits):
        if limits is None or limits.groups<=1:return "cpu_reference","resource_reference"
        if len(requests)<2:return "cpu_reference","singleton_reference"
        return self.rows.get(key(requests),("cpu_reference",self.reason))
