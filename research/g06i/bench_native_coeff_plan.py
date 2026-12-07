"""Deterministic direct syntax-row ABBA; no claim about whole-codec speed."""
import argparse,random,time,json,sys,os,statistics
from pathlib import Path
from hashlib import sha256
from encode_cli import NativeCPU
import adaptive_partition as ap
import tx_tree as tree
import ac_wire as ac
from native_coeff_plan import load,rows
def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("--library",type=Path,required=True);p.add_argument("--sha256",required=True);p.add_argument("--out",type=Path,required=True);a=p.parse_args()
    assert os.sched_getaffinity(0)=={0} and not a.out.exists()
    mod=load(a.library,a.sha256);rng=random.Random(54);cases=[]
    for n in (16,32,64):
        for plane in (0,1,2):
            for inter in (False,True):
                for eob in range(17):
                    v=[0]*min(n,32)**2
                    for k in ac.scan_for(n)[:eob]:v[k]=rng.randint(-1023,1023) if k==0 else rng.randint(-63,63)
                    if eob and not v[ac.scan_for(n)[eob-1]]:v[ac.scan_for(n)[eob-1]]=1
                    top=[(rng.randrange(8),rng.randrange(3))];left=[(rng.randrange(8),rng.randrange(3))]
                    if n==16 and plane==0:
                        prof=tree.profile(ap.Trial([],{},(640,384),0,0,2),{(5,6):(16,top[0]),(4,7):(16,left[0])},5,7,16,32)
                        if not inter:prof.pop("tx_type_cdf")
                    else:prof=ap.profile(n,plane,top,left,inter)
                    cases.append((v,plane,5,7,2,prof))
    funcs={"reference":ap.tx_rows,"candidate":lambda *x:rows(mod,*x)}
    expected=[funcs["reference"](*x) for x in cases]
    assert expected==[funcs["candidate"](*x) for x in cases]
    result_digest=sha256(json.dumps(expected,sort_keys=True,separators=(",",":")).encode()).hexdigest()
    runs=[]
    for arm in ("reference","candidate","candidate","reference"):
        fn=funcs[arm];start=time.perf_counter_ns()
        for _ in range(8):
            for x in cases:fn(*x)
        elapsed=time.perf_counter_ns()-start
        runs.append(dict(arm=arm,wall_ns=elapsed,calls=8*len(cases)))
    med={k:statistics.median(x["wall_ns"] for x in runs if x["arm"]==k) for k in funcs}
    out=dict(schema="hw-r2.coeff-plan-bench.v1",cases=len(cases),result_sha256=result_digest,exact=True,binary_sha256=a.sha256,python=sys.version,affinity=sorted(os.sched_getaffinity(0)),runs=runs,median_ns=med,ratio=med["reference"]/med["candidate"],scope="synthetic bounded TX coefficient rows; single-thread same-host ABBA; no full codec claim")
    a.out.write_text(json.dumps(out,indent=2,sort_keys=True)+"\n");print(json.dumps(out,sort_keys=True))
if __name__=="__main__":main()
