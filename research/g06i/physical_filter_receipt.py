#!/usr/bin/env python3
"""Bounded A04/A05 fixed-filter evidence checks; no GPU access or promotion.

Reuses slice14 exact host counters and physical_hw_r2 reports. A host fixture
is a preflight only. A physical report must originate from the existing runner.
"""
import argparse
import copy
import json
import math
from pathlib import Path

HERE = Path(__file__).resolve().parent
ARCHIVE = HERE / "results/hw-r2-slice14-smoke/report.json"
NAMES = ("wiener", "sgr")
CAP = 128 * 1024 * 1024
COUNTERS = ("bytes", "scratch", "calls", "launches", "upload_bytes",
            "download_bytes", "chain_enabled", "chain_frames", "reused_uploads",
            "saved_upload_bytes", "stage_waits", "chain_active",
            "publication_pending")

def need(ok, msg):
    if not ok:
        raise ValueError(msg)

def projection(metrics):
    f = metrics["device"]["loop_filters"]
    return None if f is None else {k: f[k] for k in COUNTERS}

def archived(archive, workload, mode):
    rows = [r for r in archive["runs"] if r["label"] == workload and r["mode"] == mode]
    need(len(rows) == 1, "ambiguous archived workload")
    return rows[0]

def validate_filter(metrics, archive, workload, mode, physical=False):
    got = projection(metrics)
    expected = projection(archived(archive, workload, mode)["metrics"])
    if physical:
        # The host launch emulator uses synthetic scratch attributes. The
        # real driver uses grid*(128*local_per_thread+static_shared).
        # Only compare invariant counters; never equate the two estimates.
        need(got is not None and expected is not None, "filter metrics missing")
        need(all(got[k] == expected[k] for k in COUNTERS if k != "scratch"),
             "fixed filter invariant mismatch: " + workload + "/" + mode)
        d = metrics["device"]
        scratch, allocated, bound = got["scratch"], d["device_bytes"], d["scratch_bytes"]
        need(all(type(x) is int for x in (scratch, allocated, bound)) and
             0 < scratch <= bound and 0 < got["bytes"] <= allocated and
             d["device_plus_scratch"] == allocated + bound <= CAP and
             d["buffer_transaction"]["scratch_bound"] == bound and
             d["buffer_transaction"]["state"] == "retired", "physical scratch budget")
        need(d["loop_filters"]["chunk_blocks"] ==
             archived(archive, workload, mode)["metrics"]["device"]["loop_filters"]["chunk_blocks"],
             "bounded fixture chunk geometry")
    else:
        need(got == expected, "fixed filter counter mismatch: " + workload + "/" + mode)
    need(not got["chain_active"] and not got["publication_pending"], "unretired chain")
    return got

def validate_report(report, archive):
    p = report["plan"]
    case, phase, workload = p["case"], p["phase"], p["workload"]
    need(workload in NAMES and case in ("a04-" + workload, "a05-" + workload + "-chain",
         "a05-combined") and (case != "a05-combined" or workload == "wiener"), "case")
    need(report["schema"] == "hw-r2.physical-comparison.v1" and report["physical_cuda"] is True
         and report["dual_decoder_exact"] is True and report["promotion"] is False, "physical report boundary")
    need(p["geometry"] == [640, 384] and p["frames"] == 2 and p["qindex"] == 160, "fixture")
    expected = archived(archive, workload, "independent")
    for k in ("ivf_sha256", "ledger_sha256", "recon_sha256"):
        need(report[k] == expected[k], "archive " + k)
    order = ["reference", "candidate", "candidate", "reference"] if phase == "abba" else ["reference", "candidate"]
    need(phase in ("abba", "stages") and [r["arm"] for r in report["runs"]] == order
         and [r["arm"] for r in p["runs"]] == order, "phase/order")
    views = []
    for row, planned in zip(report["runs"], p["runs"]):
        need(row["flags"] == planned["flags"], "arm flags")
        f = row["flags"]; m = row["metrics"]; d = m["device"]
        need(d["hardware_profile"]["physical"] is True and "sm70" in d["hardware_profile"]["capabilities"]
             and d["context_destroyed"] and not d["cleanup_errors"], "physical retirement")
        need(math.isfinite(m["wall_ms"]) and m["wall_ms"] > 0, "wall time")
        # Derive expected arm from the named comparison, not the reported counters.
        mode = ("independent" if row["arm"] == "candidate" else None) if case.startswith("a04-") else (
            ("chain" if row["arm"] == "candidate" else "independent") if case.endswith("-chain") else
            ("combined" if row["arm"] == "candidate" else None))
        need(f["GPU_AV1_EXPERIMENTAL_LOOP_FILTERS"] == str(int(mode is not None)) and
             f["GPU_AV1_EXPERIMENTAL_FILTER_CHAIN"] == str(int(mode in ("chain", "combined"))), "filter flags")
        if mode is None:
            need(projection(m) is None, "unexpected GPU filter path")
            view = None
        else:
            view = validate_filter(m, archive, workload, mode, physical=True)
        views.append(dict(arm=row["arm"], wall_ms=m["wall_ms"], filters=view))
    return dict(case=case, phase=phase, invariant_counter_parity=True, physical_scratch_budget_checked=True, runs=views, promotion=False)

def selftest(archive):
    count = 0
    for workload in NAMES:
        for mode in ("independent", "chain"):
            row = archived(archive, workload, mode)
            validate_filter(row["metrics"], archive, workload, mode); count += 1
            for k, value in (("upload_bytes", -1), ("stage_waits", -1),
                             ("publication_pending", True), ("chain_active", True)):
                bad = copy.deepcopy(row["metrics"])
                bad["device"]["loop_filters"][k] = value
                try:
                    validate_filter(bad, archive, workload, mode)
                except ValueError:
                    count += 1
                else:
                    raise AssertionError("accepted mutation " + k)
    validate_filter(archived(archive, "wiener", "combined")["metrics"],
                    archive, "wiener", "combined"); count += 1
    return dict(host_archive_checks=count, physical_cuda=False, promotion=False)

if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--archive", type=Path, default=ARCHIVE)
    p.add_argument("--report", type=Path)
    a = p.parse_args()
    archive = json.loads(a.archive.read_text())
    result = validate_report(json.loads(a.report.read_text()), archive) if a.report else selftest(archive)
    print(json.dumps(result, indent=2, sort_keys=True))
