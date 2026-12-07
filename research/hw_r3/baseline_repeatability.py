"""Compare actual pinned repeated reference encodes, not candidate performance."""
import argparse,json,statistics,hashlib
from pathlib import Path
def read(p):return json.loads(p.read_text())
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def need(ok,msg):
    if not ok:raise RuntimeError(msg)
def compare(reference,runs):
    ref=read(reference/"report.json");rq=read(reference/"quality.json")
    keys=("source","build_sha256","geometry","frames","keys","qindex","input_sha256","ivf_sha256","recon_sha256","ledger_sha256","flags","native_calls")
    mm=("tx_search","motion_search","tx_numeric_reuse","motion_prediction_reuse","native_coeff_plan")
    ds=("ac","launches","batches","upload_bytes","download_bytes","device_plus_scratch")
    times=[];receipts=[]
    for path in runs:
        r=read(path/"report.json");q=read(path/"quality.json")
        need(all(r[k]==ref[k] for k in keys),"exact reference identity")
        need(all(r["metrics"][k]==ref["metrics"][k] for k in mm),"actual consumer counts")
        d=r["metrics"]["device"];rd=ref["metrics"]["device"]
        need(all(d[k]==rd[k] for k in ds),"device counts")
        need(d["hardware_profile"]["physical"] and d["context_destroyed"] and not d["cleanup_errors"] and d["buffer_transaction"]["state"]=="retired" and d["frame_epoch"]["published"]==r["frames"] and d["frame_epoch"]["active"] is None,"physical resource")
        need(q["dual_decoder_exact"] and q["physical_cuda"] and all(q[k]==rq[k] for k in ("quality","rate","input")) and q["encoder_receipt_sha256"]==sha(path/"report.json"),"quality/decoder")
        need(sha(path/"output.ivf")==ref["ivf_sha256"]==sha(reference/"output.ivf"),"IVF bytes")
        t=r["metrics"]["wall_ms"];need(t>0,"timing")
        times.append(t);receipts.append(dict(path=str(path),report_sha256=sha(path/"report.json"),quality_sha256=sha(path/"quality.json"),wall_ms=t,ivf_sha256=sha(path/"output.ivf")))
    need(len(times)>=3,"repeat count")
    med=statistics.median(times)
    return dict(schema="hw-r3.b01.repeatability.v1",reference_report_sha256=sha(reference/"report.json"),source=ref["source"],build_sha256=ref["build_sha256"],input_sha256=ref["input_sha256"],ledger_sha256=ref["ledger_sha256"],frames=ref["frames"],times_ms=times,median_ms=med,min_ms=min(times),max_ms=max(times),range_over_median_pct=100*(max(times)-min(times))/med,median_fps=1000*ref["frames"]/med,device_counts={k:ref["metrics"]["device"][k] for k in ds},runs=receipts,exact=True,scope="three same-host sequential uninstrumented reference repeats, fixed Q208 optional strategy and CPU0, not candidate comparison or GPU activity trace",thresholds_frozen=False)
if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("--reference",type=Path,required=True);p.add_argument("--runs",type=Path,nargs="+",required=True);p.add_argument("--out",type=Path,required=True);a=p.parse_args()
    need(not a.out.exists(),"fresh destination")
    result=compare(a.reference,a.runs);a.out.write_text(json.dumps(result,indent=2,sort_keys=True)+"\n");print(json.dumps(result,sort_keys=True))
