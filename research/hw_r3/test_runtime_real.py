"""Independent reference comparison of the C++ runtime's real AV1 numerics."""
import argparse,hashlib,json,os,struct,subprocess,sys
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT/"g06i"))
from encode_cli import NativeCPU
import ac_wire as ac
sha=lambda b:hashlib.sha256(b).hexdigest()
def main():
    p=argparse.ArgumentParser()
    for name in ("exe","native","source","reference","out","raw-out"):p.add_argument("--"+name,type=Path,required=True)
    a=p.parse_args();assert not a.out.exists() and not a.raw_out.exists()
    src=a.source.read_bytes();ref=a.reference.read_bytes()
    assert sha(src)=="0aed5919cdebf1fa70d13c9e126600ad67ef183c8e35a1d34f8050597a820daa" and sha(ref)=="780d24a5c87e1f710fab2d5e2e302b023cdc83a4ed53f856d117acfaf90b1a1f"
    assert sha(a.native.read_bytes())=="3894789a975f48ff914d85ab224814a969fe97ee08d03e0e45373d7c7605cafe"
    allowed=sorted(os.sched_getaffinity(0));assert len(allowed)>=2
    r=subprocess.run([str(a.exe),str(a.native),str(a.source),str(a.reference),str(a.raw_out)],check=True,capture_output=True,text=True,timeout=30)
    arms=[json.loads(x) for x in r.stdout.splitlines()];assert len(arms)==3 and [x["workers"] for x in arms]==[1,2,2] and all(x["tasks"]==24 and sorted(x["completion_order"])==list(range(24)) for x in arms)
    assert arms[0]["peak_in_flight"]==1 and arms[1]["peak_in_flight"]>=2 and arms[2]["peak_in_flight"]>=2
    os.sched_setaffinity(0,{0});native=NativeCPU(a.native,(1920,1088),qindex=208,max_frames=4);expected=bytearray();count=0
    for sb in range(4):
        for plane in range(3):
            n=32 if plane else 64;pw=960 if plane else 1920;offset=(0,2073600,2592000)[plane]
            source=[];pred=[]
            for row in range(n):
                k=offset+row*pw+sb*n
                source.extend(src[3110400+k:3110400+k+n]);pred.extend(ref[k:k+n])
            for variant in range(2):
                q=[0]*1024;scan=ac.scan_for(n);q[scan[0]]=sb-2;q[scan[1]]=2 if variant else -1;q[scan[3]]=plane+1
                v=native.candidates([dict(size=n,qindex=208,ordinal=count,coeff=q,prediction=pred)])[0]
                assert v["status"]=="OK";rec=v["recon"];sse=sum((x-y)**2 for x,y in zip(source,rec))
                expected.extend(struct.pack("<Q",sse));expected.extend(rec);count+=1
    os.sched_setaffinity(0,set(allowed));assert count==24 and bytes(expected)==a.raw_out.read_bytes()
    result=dict(schema="hw-r3.p03.real-runtime.v1",exact=True,tasks=count,cross_sb=4,planes=3,source_sha256=sha(src),reference_sha256=sha(ref),native_sha256=sha(a.native.read_bytes()),driver_sha256=sha(a.exe.read_bytes()),result_sha256=sha(expected),result_bytes=len(expected),arms=arms,affinity=allowed,scope="actual native CPU inverse/SSE on real source/ref fixed hypotheses and candidate arena; one worker reference and two persistent two-worker windows on two logical CPUs of one core, ordered commit, independently compared to existing Python reference; task in-flight not measured core utilization or live codec throughput; no GPU")
    a.out.write_text(json.dumps(result,indent=2,sort_keys=True)+"\n");print(json.dumps(result,sort_keys=True))
if __name__=="__main__":main()
