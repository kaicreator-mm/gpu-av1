"""Read-only B00 readiness packet; never authorizes or executes benchmark work."""
import json
from pathlib import Path
import shutil
from benchmark_core import sha256,need
from comparator_matrix import plan,digest
from source_admission import pin_tools

def prepare(protocol,tuning,tool_pins):
    matrix=plan(protocol,tuning)
    need(sha256(tool_pins)==tuning["tool_pins_sha256"],"tool pin receipt mismatch")
    expected=json.loads(Path(tool_pins).read_text())
    ff,fp=shutil.which("ffmpeg"),shutil.which("ffprobe")
    need(ff and fp and pin_tools(ff,fp)==expected,"actual toolchain drift")
    witnesses=[]
    for family in tuning["families"]:
        src,raw=Path(family["source"]),Path(family["path"])
        receipt=raw.parent/"receipt.json"
        need(raw.stat().st_size==tuning["normalized"]["bytes_per_clip"],"raw extent")
        need(sha256(src)==family["source_sha256"],"source drift")
        need(sha256(raw)==family["normalized_sha256"],"normalized drift")
        need(sha256(receipt)==family["receipt_sha256"],"normalization receipt drift")
        r=json.loads(receipt.read_text())
        need(all(r[k]==family[k] for k in ("source_sha256","normalized_sha256","source_first","source_last","source_fps")),"receipt scope drift")
        need(all(r[k]==tuning["normalized"][k] for k in ("width","height","fps","frames")),"receipt geometry")
        witnesses.append(dict(family=family["family"],source_sha256=family["source_sha256"],
                              normalized_sha256=family["normalized_sha256"],receipt_sha256=family["receipt_sha256"]))
    return dict(status="HOLD_EXTERNAL_ADMISSION",formal_authority=False,
        protocol_sha256=digest(protocol),tuning_sha256=digest(tuning),matrix_sha256=digest(matrix),
        planned_runs=matrix["run_count"],tool_pins_sha256=sha256(tool_pins),tuning_witnesses=witnesses,
        missing=["owner_exact_prospective_numeric_approval","independent_holdout_custody",
                 "formal_runtime_resource_and_lease_admission","actual_baseline_curves_and_full_clip"])

if __name__=="__main__":
    import sys
    need(len(sys.argv)==5,"usage: protocol tuning tool_pins NEW_OUTPUT")
    p,t=(json.loads(Path(x).read_text()) for x in sys.argv[1:3])
    report=prepare(p,t,Path(sys.argv[3]))
    with Path(sys.argv[4]).open("x") as f:json.dump(report,f,sort_keys=True,indent=2)
    print(json.dumps(report,sort_keys=True))
