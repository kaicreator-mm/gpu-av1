"""Measured capacity selection for the existing generated placement manifests.

Advisory only: caller must still acquire the existing exclusive guard and
recheck live capacity. Historical measurements are never new R7 qualification.
"""
import hashlib,json
from pathlib import Path
from schedule_portfolio import need

def pinned(path,sha):
    raw=Path(path).read_bytes()
    need(hashlib.sha256(raw).hexdigest()==sha,"evidence pin")
    return json.loads(raw)

def observation(manifest,manifest_sha,receipt,receipt_sha,*,measurement=None):
    m=pinned(manifest,manifest_sha);r=pinned(receipt,receipt_sha)
    need(m["schema"]=="gpu-av1.d01.cli.generated.v1" and m["provenance"]=="owner_supplied_nonholdout","tuning manifest")
    need(r["manifest"]==manifest_sha and r["source_sha256"]==m["normalized_sha256"]
         and r["frames"]==m["frames"] and r["status"] in ("SCOPED_A01_INVOCATION_RECEIPT","SCOPED_C02_INVOCATION_RECEIPT")
         and r["resource_pass"] is True and r["released"] is True and r["dual_decode_exact"] is True
         and r["strict_no_active_swap"] is True and r["host_swap_in_pages"]==r["host_swap_out_pages"]==0
         and r["formal_authority"] is False,"receipt scope")
    n=m["gpu_sessions"];caps=m["placement"]["caps"]
    composition=r.get("composition_sha256")
    if r["status"]=="SCOPED_C02_INVOCATION_RECEIPT":
        from schedule_portfolio import identity
        need(identity(composition,64) and caps["pinned_bytes"]==n*3207384,"resident anchor capacity receipt")
    else:need(composition is None,"historical composition scope")
    need(type(n) is int and 1<=n<=4 and caps["cpu_lanes"]==caps["task_slots"]==caps["event_slots"]==n
         and caps["gpu_admitted"] is True,"capacity configuration")
    need(all(type(caps[k]) is int and caps[k]>0 for k in ("device_bytes","scratch_bytes","host_bytes","pinned_bytes"))
         and caps["device_bytes"]>=r["gpu_peak_bytes"],"capacity bounds")
    need(type(r["service_ns"]) is int and r["service_ns"]>0 and
         type(r["encode_merge_ns"]) is int and 0<r["encode_merge_ns"]<=r["service_ns"],"timing")
    fps=r["frames"]*1e9/r["service_ns"];encode=r["frames"]*1e9/r["encode_merge_ns"]
    if measurement is not None:
        from measurement import digest as measurement_digest
        need(measurement["schema"]=="r7.measurement.v1" and measurement["source_receipt_sha256"]==measurement_digest(r) and measurement["manifest_sha256"]==manifest_sha and measurement["source_sha256"]==r["source_sha256"] and measurement["frames"]==r["frames"] and measurement["ivf_sha256"]==r["ivf_sha256"] and measurement["recon_sha256"]==r["recon_sha256"] and measurement["service_fps"]==fps and measurement["encode_fps"]==encode and measurement["formal_authority"] is False,"shared measurement identity")
        fps=measurement["service_fps"];encode=measurement["encode_fps"]
    return dict(manifest=manifest_sha,receipt=receipt_sha,sessions=n,
        scope=dict({k:v for k,v in m.items() if k not in ("gpu_sessions","placement")},composition_sha256=composition),
        runtime=r["runtime_pins_sha256"],output=tuple(r[k] for k in ("ivf_sha256","recon_sha256","semantic_ledger_sha256","payload_bytes")),
        caps=caps,frames=r["frames"],service_ns=r["service_ns"],encode_ns=r["encode_merge_ns"],
        service_fps=fps,encode_fps=encode,measurement_schema=measurement["schema"] if measurement is not None else None)

def select(rows,*,idle,available_host,free_device,cpu_lanes,baseline_sessions,minimum_gain=0.05):
    need(type(idle) is bool and all(type(v) is int and v>=0 for v in (available_host,free_device,cpu_lanes))
        and type(baseline_sessions) is int and 1<=baseline_sessions<=4 and 0<=minimum_gain<=0.5,"resource snapshot")
    need(1<=len(rows)<=4 and len({r["sessions"] for r in rows})==len(rows),"bounded configuration set")
    first=rows[0];need(all(r["scope"]==first["scope"] and r["runtime"]==first["runtime"] and r["output"]==first["output"] for r in rows),"incomparable measured work")
    base=next((r for r in rows if r["sessions"]==baseline_sessions),None)
    need(base is not None,"measured safe baseline required")
    def feasible(r):
        c=r["caps"]
        return (idle and c["cpu_lanes"]<=cpu_lanes and
            c["host_bytes"]<=min(48<<30,max(0,available_host-(8<<30))) and
            c["pinned_bytes"]<=1<<30 and
            c["device_bytes"]+c["scratch_bytes"]<=min(14<<30,max(0,free_device-(1<<30))))
    candidates=[r for r in rows if feasible(r)]
    if not candidates:return dict(status="HOLD",reason="busy or insufficient resources",formal_authority=False)
    best=max(candidates,key=lambda r:(r["service_fps"],-r["sessions"]))
    if feasible(base) and best["service_fps"]<base["service_fps"]*(1+minimum_gain):best=base
    return dict(status="HISTORICAL_ADVISORY",sessions=best["sessions"],manifest=best["manifest"],receipt=best["receipt"],
        baseline=base["sessions"],measured_service_fps=best["service_fps"],measured_encode_fps=best["encode_fps"],
        ratio_to_baseline=best["service_fps"]/base["service_fps"],feasible_sessions=sorted(r["sessions"] for r in candidates),
        guard_recheck_required=True,formal_authority=False,default_promotion=False)
