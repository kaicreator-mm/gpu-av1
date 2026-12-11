"""B00 integrated CPU fixture runner.
No formal-matrix execution entrypoint, no owner or physical admission by implication.
"""
import json
from pathlib import Path
import shutil
import subprocess
from benchmark_core import measure_point, sha256, need
from source_admission import pin_tools
from host_resource_gate import snapshot, admit_host, verify_window, GIB
from comparator_matrix import digest

def run_fixture(out):
    """Only fixed generated input, two bounded runs. No real/holdout inputs accepted."""
    out = Path(out).resolve()
    ff = shutil.which("ffmpeg")
    fp = shutil.which("ffprobe")
    need(ff and fp, "missing tools")
    ff,fp = str(Path(ff).resolve()),str(Path(fp).resolve())
    first = snapshot()
    pre = admit_host(first, host_bytes=2*GIB,pinned_bytes=0,threads=2)
    out.mkdir(parents=True,exist_ok=False)
    pins = pin_tools(ff,fp)
    (out/"tool-pins.json").write_text(json.dumps(pins,sort_keys=True)+"\n")
    src = out/"fixture.yuv"
    subprocess.run([ff,"-nostdin","-v","error","-xerror","-f","lavfi","-i",
                    "testsrc2=size=128x128:rate=12","-frames:v","12","-threads","2",
                    "-pix_fmt","yuv420p","-f","rawvideo",str(src)],check=True,timeout=30)
    source_sha=sha256(src)
    samples=[first,snapshot()]
    receipts=[]
    for i,arm in enumerate(("aom-good8","svt-p12")):
        need(pin_tools(ff,fp)==pins,"pre-run toolchain drift")
        row=dict(arm=arm,crf=40,width=128,height=128,frames=12,fps=12,gop=6,threads=2,
                 source_sha256=source_sha,ordinal=i)
        result=measure_point(ff,fp,src,out/arm,source_sha=source_sha,
            ffmpeg_sha=pins[ff]["sha256"],ffprobe_sha=pins[fp]["sha256"],
            w=128,h=128,frames=12,fps=12,gop=6,threads=2,arm=arm,crf=40,timeout=60)
        need(pin_tools(ff,fp)==pins,"post-run toolchain drift")
        need(sha256(src)==source_sha,"post-run source drift")
        need(result["dual_decoder_exact"] and result["fixed_gop_verified"],"correctness")
        samples.append(snapshot())
        window=verify_window(samples)
        receipts.append(dict(run_id=digest(row),ordinal=i,result=result,
                             receipt_sha256=sha256(out/arm/"receipt.json")))
    result=dict(status="FIXTURE_INTEGRATION_ONLY",formal_authority=False,product_qualified=False,
                runs=receipts,tool_pins_sha256=sha256(out/"tool-pins.json"),
                host_preflight=pre,host_window=window,resource_samples=samples)
    with (out/"fixture-integration-receipt.json").open("x") as f:
        json.dump(result,f,indent=2,allow_nan=False)
    return result

if __name__=="__main__":
    import sys
    need(len(sys.argv)==3 and sys.argv[1]=="--fixture-only","usage: --fixture-only NEW_OUTPUT_DIR")
    r=run_fixture(sys.argv[2])
    print("FIXTURE_INTEGRATION_PASS",len(r["runs"]),r["host_window"]["swap_in_pages"],
          r["host_window"]["swap_out_pages"])
