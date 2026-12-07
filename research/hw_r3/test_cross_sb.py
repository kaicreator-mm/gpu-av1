import argparse,hashlib,json,os,sys,time
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT/"g06i"))
from encode_cli import NativeCPU,execute
from score_provider import Provider
from cross_sb import Cross
from contextlib import nullcontext
sha=lambda b:hashlib.sha256(b).hexdigest()
def main():
    p=argparse.ArgumentParser()
    for name in ("lib","input","native","motion","out"):p.add_argument("--"+name,type=Path,required=True)
    a=p.parse_args();assert not a.out.exists()
    raw=a.input.read_bytes();ref=json.loads((ROOT/"hw_r3/results/b02/trace.json").read_text());assert sha(raw)==ref["input_sha256"]
    assert sha(a.native.read_bytes())=="3894789a975f48ff914d85ab224814a969fe97ee08d03e0e45373d7c7605cafe" and sha(a.motion.read_bytes())=="2534360932f30a6975b1edae6aeab59941e96c9b4fc6f80951bf2f4beebc5248"
    cpus=sorted(os.sched_getaffinity(0));assert cpus==[0,1];arms=[]
    os.sched_setaffinity(0,{0})
    try:
        for window in (0,4):
            n=NativeCPU(a.native,(640,384),qindex=208,max_frames=4);pool=Provider(a.lib,a.native,cpus)
            try:
                pool.attach(n);cross=Cross(n,pool,window) if window else None;t=time.perf_counter()
                with cross.instrument() if cross else nullcontext():
                    ivf,recon,ledger,_=execute(raw,(0,),n,a.motion,adaptive=True,adaptive_inter=True,rd_zero=True,partition_motion=True,half=True,intra_tx=True,tx_select=2)
                elapsed=time.perf_counter()-t;dig=sha(json.dumps(ledger,sort_keys=True,separators=(",",":")).encode())
                assert sha(ivf)==ref["ivf_sha256"] and sha(recon)==ref["recon_sha256"] and dig==ref["ledger_sha256"]
                arms.append(dict(window=window,elapsed_s=elapsed,stats=pool.report(),lookahead=cross.report() if cross else {},ivf_sha256=sha(ivf),recon_sha256=sha(recon),ledger_sha256=dig))
            finally:pool.close()
    finally:os.sched_setaffinity(0,set(cpus))
    b,c=arms;assert all(b["stats"][k]==c["stats"][k] for k in ("groups","candidates","input_payload_bytes","result_payload_bytes"))
    l=c["lookahead"];assert l["prepared"]==180 and l["windows"]==15 and c["stats"]["waves"]==b["stats"]["waves"]-l["ordinary_waves_replaced"]+l["cross_batches"]
    assert c["stats"]["max_groups"]>3 and l["prefetched_candidates"]>0
    result=dict(schema="hw-r3.p03.cross-sb.v1",exact=True,arms=arms,library_sha256=sha(a.lib.read_bytes()),algorithm_sha256=sha(a.native.read_bytes()),scope="real two-frame CPU reference, fixed GLOBALMV root across four consecutive SBs, actual grouped AC consumed, no speculative TX shape, same candidate count; logical batching not GPU occupancy or throughput qualification")
    a.out.write_text(json.dumps(result,indent=2,sort_keys=True)+"\n");print(a.out.read_text(),flush=True)
if __name__=="__main__":main()
