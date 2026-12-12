"""Read-only replay of pinned actual R6 BBB360 receipts using A01 and D03.
Never dispatch, access holdout, or infer steady-state from worker medians.
"""
import hashlib,json,re,sys
from pathlib import Path
from measurement import project
from pareto import compare,choose,need
PINS=(
 ("BBB360-04-A","36104300c5fc1029deacd2727a5a5f1e6a461e471ec8661c06377c90b178d972","9bc3a6a8985372ab034f7ba5449a07a9de362cd9955c1d76b7cb8093d130475f"),
 ("BBB360-03-B","ad0939825d064ed547dff4e930300230f046ccee2fdc8f9a8063c0c54260f9d2","a9cd929e448ad480b5af7139a823f5dc7b43ffb79392787dbd24d40d50929d08"),
)
BIGORA="558a6795ee384ce899980f5ca2aaa96a7fa07ff08aad6fc3ab0346a1c7579ec0"
def read(root,pin):
    name,raw_sha,canonical=pin
    folder=root/name
    raw=(folder/"receipt.json").read_bytes()
    need(hashlib.sha256(raw).hexdigest()==raw_sha,"receipt file pin")
    receipt=json.loads(raw)
    m=project(receipt,canonical)
    q=(folder/"psnr.log").read_bytes()
    need(hashlib.sha256(q).hexdigest()==receipt["quality_frames_sha256"],"frame quality log pin")
    tail=[]
    for i,line in enumerate(q.decode().splitlines(),1):
        fields=dict(re.findall(r"\b([a-z_]+):\s*([^\s]+)",line))
        need(fields.get("n")==str(i),"frame ordinal")
        y=fields["psnr_y"];tail.append(None if y=="inf" else float(y))
    need(len(tail)==receipt["frames"] and tail==receipt["frame_y_psnr"],"frame quality receipt identity")
    h=receipt["host_trace"]
    need(h["frames"]==m["frames"] and h["metrics"]["worker_frame"]["count"]==m["frames"],"trace extent")
    return m,tail,h
def replay(root):
    a,at,ah=read(root,PINS[0]);b,bt,bh=read(root,PINS[1])
    pair=compare(a,b,a_tail=at,b_tail=bt)
    decision=choose(baseline="two-context",policies=("two-context","three-context"),sources=(a["source_sha256"],BIGORA),comparisons={"three-context":[pair]})
    need(decision["status"]=="HOLD" and pair["exact_output"] and pair["tail"]["pass_tail"],"historical scope")
    return dict(decision=decision,baseline_gpu_sample_percent=a["sampled_gpu_active_percent"],candidate_gpu_sample_percent=b["sampled_gpu_active_percent"],
        baseline_cpu_fraction=a["cpu_admitted_fraction"],candidate_cpu_fraction=b["cpu_admitted_fraction"],
        baseline_worker_median_ns=ah["metrics"]["worker_frame"]["median_ns"],candidate_worker_median_ns=bh["metrics"]["worker_frame"]["median_ns"],
        baseline_last_gop_retire_to_consume_ns=ah["gops"][-1]["worker_end_to_consume_ns"],candidate_last_gop_retire_to_consume_ns=bh["gops"][-1]["worker_end_to_consume_ns"],
        steady_state=None,scope="historical same source only; no current candidate or physical qualification")
if __name__=="__main__":print(json.dumps(replay(Path(sys.argv[1])),sort_keys=True,allow_nan=False))
