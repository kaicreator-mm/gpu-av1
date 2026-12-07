"""Full reference encode with real native persistent root and child waves."""
import argparse,ctypes as C,hashlib,json,os,sys,time
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT/"g06i"))
from encode_cli import NativeCPU,execute
from score_provider import Provider
sha=lambda b:hashlib.sha256(b).hexdigest()
def main():
    p=argparse.ArgumentParser()
    for name in ("lib","input","native","motion","out"):p.add_argument("--"+name,type=Path,required=True)
    a=p.parse_args();assert not a.out.exists()
    raw=a.input.read_bytes();ref=json.loads((ROOT/"hw_r3/results/b02/trace.json").read_text());assert sha(raw)==ref["input_sha256"]
    assert sha(a.native.read_bytes())=="3894789a975f48ff914d85ab224814a969fe97ee08d03e0e45373d7c7605cafe" and sha(a.motion.read_bytes())=="2534360932f30a6975b1edae6aeab59941e96c9b4fc6f80951bf2f4beebc5248"
    allowed=sorted(os.sched_getaffinity(0));assert allowed==[0,1]
    arms=[];os.sched_setaffinity(0,{0})
    try:
        for cpus in ([0],[0,1]):
            n=NativeCPU(a.native,(640,384),qindex=208,max_frames=4);pool=Provider(a.lib,a.native,cpus)
            try:
                pool.attach(n);t=time.perf_counter()
                ivf,recon,ledger,_=execute(raw,(0,),n,a.motion,adaptive=True,adaptive_inter=True,rd_zero=True,partition_motion=True,half=True,intra_tx=True,tx_select=2)
                elapsed=time.perf_counter()-t
                dig=sha(json.dumps(ledger,sort_keys=True,separators=(",",":")).encode())
                assert sha(ivf)==ref["ivf_sha256"] and sha(recon)==ref["recon_sha256"] and dig==ref["ledger_sha256"]
                stats=pool.report();assert stats["root_waves"]>0 and stats["child_waves"]>0 and stats["candidates"]>0
                arms.append(dict(cpus=cpus,elapsed_s=elapsed,stats=stats,ivf_sha256=sha(ivf),recon_sha256=sha(recon),ledger_sha256=dig))
            finally:pool.close()
    finally:os.sched_setaffinity(0,set(allowed))
    for k in ("waves","groups","candidates","input_payload_bytes","result_payload_bytes","root_waves","child_waves","per_candidate_operand_bytes"):
        assert arms[0]["stats"][k]==arms[1]["stats"][k],k
    assert arms[0]["stats"]["peak_in_flight"]==1 and arms[1]["stats"]["peak_in_flight"]==2
    result=dict(schema="hw-r3.p03.live-score-provider.v1",exact=True,frames=2,arms=arms,library_sha256=sha(a.lib.read_bytes()),algorithm_sha256=sha(a.native.read_bytes()),scope="real reference codec root and inter child frontier consumes native asynchronous CPU waves; two SMT logical CPUs on one physical core, no speed or GPU overlap claim; source/prediction payload logical bytes, not physical memory or PCIe")
    a.out.write_text(json.dumps(result,indent=2,sort_keys=True)+"\n");print(a.out.read_text(),flush=True)
if __name__=="__main__":main()
