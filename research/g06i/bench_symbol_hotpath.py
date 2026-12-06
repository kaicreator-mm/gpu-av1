"""CPU process-time ABBA microbenchmark of exact symbol and RD-rate hot path."""
import argparse,importlib.util,json,math,random,statistics,time
from pathlib import Path
import encode_cli  # establish the research module paths
import adaptive_partition as ap,ac_wire as ac
p=argparse.ArgumentParser();p.add_argument("--old-ac",type=Path,required=True);p.add_argument("--out",type=Path,required=True);a=p.parse_args()
spec=importlib.util.spec_from_file_location("old_ac_wire",a.old_ac)
old=importlib.util.module_from_spec(spec);spec.loader.exec_module(old)
rng=random.Random(132);cases=[]
for n,p,inter in ((64,0,False),(32,0,False),(32,0,True),(32,1,False),(16,1,False)):
    for case in range(80):
        v=[0]*min(n,32)**2
        for i in ac.scan_for(n)[:case%17]:v[i]=rng.randrange(-63,64)
        if case%3==0:v[0]=rng.randrange(-1023,1024)
        prof=ap.profile(n,p,[(case%3,case%3)],[(0,0)],inter)
        cases.append((v,p,prof))
def prior_rate(rows):return sum(-math.log2((c[x["symbol"]]-(c[x["symbol"]-1] if x["symbol"] else 0))/32768) for x,c in rows)
def execute(enc,rate,repeats):
    total=0
    for _ in range(repeats):
        for v,p,prof in cases:
            aa=[[0]*3 for _ in range(3)];l=[0]*3;ad=[[0]*3 for _ in range(3)];ld=[0]*3;rows=[]
            enc(v,p,2,3,0,aa,l,ad,ld,rows,profile=prof);total+=rate(rows)
    return total
expected=execute(old.encode_txb,prior_rate,1);assert execute(ac.encode_txb,ap.rate,1)==expected
runs=[]
for mode in ("old","new","new","old"):
    enc,rate=(old.encode_txb,prior_rate) if mode=="old" else (ac.encode_txb,ap.rate)
    start=time.process_time();value=execute(enc,rate,15);seconds=time.process_time()-start
    runs.append(dict(mode=mode,process_seconds=seconds,rate_sum=value))
assert len({x["rate_sum"] for x in runs})==1
r=dict(cases=len(cases),repeats=15,runs=runs,means={m:statistics.mean(x["process_seconds"] for x in runs if x["mode"]==m) for m in ("old","new")},metric="CPU process time, excludes descheduling; microbenchmark only")
a.out.write_text(json.dumps(r,indent=2,sort_keys=True)+"\n")
print(json.dumps(r),flush=True)
