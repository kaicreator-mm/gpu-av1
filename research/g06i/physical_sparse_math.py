"""A02 real SM70 compact arithmetic parity and loaded kernel attributes."""
import argparse,ctypes as C,json,os,random,signal,struct
from pathlib import Path
from physical_hw_r2 import FLAGS,gate,plan,git_identity,isolated_environment,need,sha,DAG,CAP
from unittest.mock import patch
from encode_cli import NativeCPU,build,bounded_gpu,guard
from physical_frontier_check import idle
from driver import Device,I,U
import ac_wire as ac,inverse_cli as abi

def cases():
    rng=random.Random(712)
    for n in (16,32):
        for q in range(128,241,16):
            coeffs=[[0]*16,[1023]+[63]*15,[-1023]+[-63]*15]
            for k in range(16):
                for v in (-63,63):
                    a=[0]*16;a[k]=v;coeffs.append(a)
            for _ in range(80):
                coeffs.append([rng.randint(-1023,1023)]+[rng.randint(-63,63) if rng.random()<.65 else 0 for _ in range(15)])
            for c in coeffs:
                stride=n+7;src=bytes(rng.randrange(256) for _ in range(stride*n))
                pred=bytes(rng.randrange(256) for _ in range(n*n))
                yield n,q,c,b"".join(src[i*stride:i*stride+n] for i in range(n)),pred

def expected(native,n,q,c,src,pred):
    full=[0]*n*n
    for p,v in zip(ac.scan_for(n),c):full[p]=v
    ac.validate_coeff(full,n)
    inp=abi.packed([dict(size=n,qindex=q,ordinal=0,coeff=full,prediction=list(pred))])
    out=C.create_string_buffer(abi.OUT*4)
    need(native.inverse(inp,out,1,1)==0,"CPU inverse")
    ticket,e=struct.unpack_from("<ii",out.raw);need(ticket==0 and e>=0,"CPU identity")
    if e:return struct.pack("<iii",0,e,-1)
    pixels=bytes(struct.unpack_from("<"+"i"*(n*n),out.raw,5122*4))
    return struct.pack("<iii",0,0,sum((a-b)**2 for a,b in zip(src,pixels)))+pixels

def probe(native,cubin):
    d=Device(cubin)
    try:
        need(d.hardware_profile["physical"] and "sm70" in d.hardware_profile["capabilities"],"physical SM70")
        names=("adaptive_score","adaptive_score_small","adaptive_frontier","adaptive_frontier_small","adaptive_resident","adaptive_resident_small")
        f={name:d.function(name) for name in names};attributes={}
        for name,fn in f.items():
            row={}
            for k,i in (("max_threads",0),("shared_bytes",1),("local_bytes_per_thread",3),("registers_per_thread",4),("binary_version",6)):
                v=I();d.func_attr(C.byref(v),i,fn);row[k]=v.value
            block=32 if name.endswith("_small") else 64
            row["scratch_bound_per_block"]=d.scratch_bound(fn,1,block);row["threads"]=block
            need(row["max_threads"]>=block and row["binary_version"]==70,"loaded kernel attribute")
            attributes[name]=row
        ps=d.reserve([8+64+2*1024,12+1024]);stream=d.stream();done=d.event()
        counts={16:{"ok":0,"error":0},32:{"ok":0,"error":0}}
        for n,q,c,src,pred in cases():
            ref=expected(native,n,q,c,src,pred);raw=struct.pack("<18i",n,q,*c)+src+pred
            length=12+n*n;d.upload(ps[0],raw)
            for name in names[:2]:
                d.memset(ps[1],255,length)
                d.invoke(f[name],1,attributes[name]["threads"],[*ps,U(1)],stream)
                d.record(done,stream);d.event_sync(done)
                got=d.download(ps[1],length)
                need(got[:len(ref)]==ref,("actual arithmetic mismatch",n,q,c,name,ref[:12].hex(),got[:12].hex()))
            counts[n]["error" if len(ref)==12 else "ok"]+=1
        need(sum(sum(x.values()) for x in counts.values())==1840,"case count")
        need(all(v["error"]>0 and v["ok"]>0 for v in counts.values()),"error coverage")
        need(d.launches==3680 and d.scratch_peak_bound<=CAP,"dispatch bound")
        result=dict(profile=d.hardware_profile,attributes=attributes,counts=counts,launches=d.launches,scratch_peak_bound=d.scratch_peak_bound)
    finally:
        errors=d.close()
        need(not errors and d.context_destroyed,"context cleanup")
    return dict(result,context_destroyed=True,cleanup_errors=errors)

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("--out",type=Path,required=True);p.add_argument("--expected-head",required=True);p.add_argument("--cases-only",action="store_true");a=p.parse_args()
    if a.cases_only:
        rows=list(cases());need(len(rows)==1840 and all(len(x[3])==len(x[4])==x[0]**2 for x in rows),"case domains")
        print("CASE_GENERATION_PASS",len(rows));return
    gate(plan("a02-small","abba"),json.loads(DAG.read_text()))
    identity=git_identity(a.expected_head);need(os.sched_getaffinity(0)=={0},"CPU0")
    scope=bounded_gpu()
    try:
        before=idle();a.out.mkdir(parents=True,exist_ok=False)
        with patch.dict(os.environ,isolated_environment(os.environ,FLAGS),clear=True):
            lib,motion,cubin=build(a.out/"build",True,True)
            native=NativeCPU(lib,(640,384),qindex=160)
            result=probe(native,cubin)
        need(git_identity(a.expected_head)==identity,"source identity")
        report=dict(physical_cuda=True,source=identity,script_sha256=sha(Path(__file__).read_bytes()),cubin_sha256=sha(cubin),scope=scope,before=before,after=guard.gpu_snapshot(require_idle=False),**result)
        tmp=a.out/"report.json.tmp";tmp.write_text(json.dumps(report,indent=2,sort_keys=True)+"\n");tmp.replace(a.out/"report.json")
        print("MATH_PASS",json.dumps(result),flush=True)
    finally:signal.setitimer(signal.ITIMER_REAL,0)
if __name__=="__main__":main()
