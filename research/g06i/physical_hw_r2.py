#!/usr/bin/env python3
"""HW-R2 physical qualification preparation: one bounded comparison per run.

Dry plan and unit tests are dependency-free. Real execution requires the
existing encoder, a clean exact checkout, pinned decoders, and idle V100
inside the existing <=2 GiB/zero-swap scope. Never changes DAG gates.
"""
import argparse
import hashlib
import json
import math
import os
import signal
import statistics
import subprocess
import tempfile
import time
from pathlib import Path
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
DAG = ROOT / "docs/design/hardware-aware/TASK_DAG.json"
CAP = 128 * 1024 * 1024
FLAGS = {
    "GPU_AV1_EXPERIMENTAL_FRONTIER": "0",
    "GPU_AV1_EXPERIMENTAL_COMPACT_WAVES": "0",
    "GPU_AV1_EXPERIMENTAL_CHILD_WAVES": "0",
    "GPU_AV1_EXPERIMENTAL_RESIDENT_SOURCE": "0",
    "GPU_AV1_EXPERIMENTAL_RESOURCE_POLICY": "0",
    "GPU_AV1_EXPERIMENTAL_SERIAL": "0",
    "GPU_AV1_EXPERIMENTAL_CPU_SCHEDULER": "0",
    "GPU_AV1_EXPERIMENTAL_CODEC_OPERATIONS": "0",
    "GPU_AV1_EXPERIMENTAL_SMALL_SCORE": "0",
    "GPU_AV1_EXPERIMENTAL_MOTION_WARP": "0",
    "GPU_AV1_EXPERIMENTAL_PRED_SMALL": "0",
    "GPU_AV1_EXPERIMENTAL_LOOP_FILTERS": "0",
    "GPU_AV1_EXPERIMENTAL_FILTER_CHAIN": "0",
    "GPU_AV1_EXPERIMENTAL_SMT": "0",
    "GPU_AV1_CPU_WORKERS": "1",
    "GPU_AV1_CPU_PROJECTION": "reference",
    "GPU_AV1_HW_MODE": "reference",
    "GPU_AV1_PROFILE_STAGES": "0",
}
def need(ok, msg):
    if not ok:
        raise RuntimeError(msg)

def sha(blob):
    return hashlib.sha256(blob).hexdigest()

def flags(*names, **values):
    result = FLAGS.copy()
    for name in names:
        key = "GPU_AV1_EXPERIMENTAL_" + name
        need(key in result, "unknown experimental flag")
        result[key] = "1"
    result.update(values)
    return result

ROOT_WAVE = flags("FRONTIER")
CHILD = flags("FRONTIER", "CHILD_WAVES")
RESIDENT = flags("FRONTIER", "CHILD_WAVES", "RESIDENT_SOURCE")
RESOURCE = flags("FRONTIER", "CHILD_WAVES", "RESIDENT_SOURCE", "RESOURCE_POLICY", "CODEC_OPERATIONS")
FILTER = dict(RESOURCE, GPU_AV1_EXPERIMENTAL_LOOP_FILTERS="1")
CHAIN = dict(FILTER, GPU_AV1_EXPERIMENTAL_FILTER_CHAIN="1")
# Each comparison changes only the named capability, except explicitly named
# combined. Resource and codec-interface overhead are isolated in separate arms.
CASES = {
    "s09-root": (FLAGS, ROOT_WAVE, "plain"),
    "s09-child": (ROOT_WAVE, CHILD, "plain"),
    "s09-resident": (CHILD, RESIDENT, "plain"),
    "s09-resource": (RESIDENT, dict(RESIDENT, GPU_AV1_EXPERIMENTAL_RESOURCE_POLICY="1"), "plain"),
    "s09-operations": (dict(RESOURCE, GPU_AV1_EXPERIMENTAL_CODEC_OPERATIONS="0"), RESOURCE, "plain"),
    "s09-serial": (flags("COMPACT_WAVES"), flags("COMPACT_WAVES", "SERIAL"), "plain"),
    "a01-projection": (RESOURCE, dict(RESOURCE, GPU_AV1_CPU_PROJECTION="avx2"), "plain"),
    "a02-small": (RESOURCE, dict(RESOURCE, GPU_AV1_EXPERIMENTAL_SMALL_SCORE="1"), "plain"),
    "a04-wiener": (RESOURCE, FILTER, "wiener"),
    "a04-sgr": (RESOURCE, FILTER, "sgr"),
    "a05-wiener-chain": (FILTER, CHAIN, "wiener"),
    "a05-sgr-chain": (FILTER, CHAIN, "sgr"),
    "a05-combined": (RESOURCE, dict(CHAIN, GPU_AV1_CPU_PROJECTION="avx2",
                                    GPU_AV1_EXPERIMENTAL_SMALL_SCORE="1"), "wiener"),
}

def plan(case, phase):
    need(case in CASES and phase in ("abba", "stages"), "unknown comparison")
    a, b, workload = CASES[case]
    need(not (phase == "stages" and case == "s09-serial"),
         "prepared serial excludes event instrumentation")
    order = (("reference", a), ("candidate", b), ("candidate", b),
             ("reference", a)) if phase == "abba" else (("reference", a), ("candidate", b))
    return dict(case=case, phase=phase, workload=workload,
                requires_s09_physical=not case.startswith("s09-"),
                runs=[dict(arm=name, flags=dict(f, GPU_AV1_PROFILE_STAGES=str(int(phase=="stages"))))
                      for name, f in order],
                geometry=[640,384], frames=2, keys=[0], qindex=160,
                promotion=False)

def gate(p, dag):
    need(dag["revision"] == "HW-R2" and dag["stage_gate"]["S09_host"] == "passed",
         "S09 host gate")
    if p["requires_s09_physical"]:
        need(dag["stage_gate"]["S09_physical"] == "passed" and
             dag["stage_gate"]["A_physical_qualification"] != "blocked_until_S09_physical_pass",
             "S09 physical gate")

def isolated_environment(env, config):
    # Prevent inherited experimental/cost-table switches from changing an arm.
    # Preserve ordinary compiler/CUDA library environment.
    return dict({k:v for k,v in env.items() if not k.startswith("GPU_AV1_")},
                **config, OMP_NUM_THREADS="1", OMP_PROC_BIND="true", OMP_PLACES="cores")

def check_metrics(p, run, metrics, ac_count):
    f=run["flags"];d=metrics["device"]
    need(d["hardware_profile"]["physical"] is True and "sm70" in d["hardware_profile"]["capabilities"],
         "physical SM70 only")
    need(d["context_destroyed"] is True and not d["cleanup_errors"], "CUDA cleanup")
    need(d["ac"] == ac_count and d["frame_epoch"]["published"] == 2 and d["frame_epoch"]["active"] is None,
         "candidate count/frame epochs")
    need(d["device_plus_scratch"] <= CAP and d["device_plus_scratch"] >= d["device_bytes"], "resource cap")
    t=d["buffer_transaction"]
    filters=d["loop_filters"]
    need(d["launches"] == t["completed"] + (filters["launches"] if filters else 0), "completed dispatches")
    need(t["completed"] > 0 and d["small_ac"] == 0 if f["GPU_AV1_EXPERIMENTAL_SMALL_SCORE"]=="0"
         else t["completed"] > 0 and d["small_ac"] > 0 and d["small_ac"]+d["small_generic_ac"]==d["ac"],
         "variant coverage")
    if f["GPU_AV1_EXPERIMENTAL_SERIAL"]=="1":
        need(d["serial_batches"]==t["completed"], "prepared serial coverage")
    else:
        need(d["serial_batches"]==0, "unexpected serial")
    if f["GPU_AV1_EXPERIMENTAL_FRONTIER"]=="1":
        need(d["score_scheduler"]["waves"]>0, "frontier actual consumption")
    if f["GPU_AV1_EXPERIMENTAL_CHILD_WAVES"]=="1":
        need(d["score_scheduler"]["child_candidates"]>0, "child actual consumption")
    if f["GPU_AV1_EXPERIMENTAL_RESIDENT_SOURCE"]=="1":
        r=d["resident_source"];need(r["uploads"]==2 and r["retired"] and r["groups"]>0, "resident actual consumption")
    else:
        need(d["resident_source"] is None, "unexpected resident")
    if f["GPU_AV1_EXPERIMENTAL_RESOURCE_POLICY"]=="1":
        w=d["score_scheduler"]
        need(w["limits"] is not None and w["observations"]["identity"]["kind"]=="physical_cuda_host", "physical resource policy")
    if f["GPU_AV1_EXPERIMENTAL_CODEC_OPERATIONS"]=="1":
        need(metrics["codec_operations"]["counts"], "registered operation consumption")
    if f["GPU_AV1_CPU_PROJECTION"]=="avx2":
        need(metrics["hardware"]["projection_variant"]=="cpu.avx2.project_ac" and
             metrics["codec_operations"]["counts"]["av1.anchor.adaptive:cpu.avx2.project_ac"]>0, "AVX2 consumption")
    if f["GPU_AV1_EXPERIMENTAL_LOOP_FILTERS"]=="1":
        need(filters["calls"]=={"deblock":2,"cdef":2,"restoration":2}, "filter coverage")
        if f["GPU_AV1_EXPERIMENTAL_FILTER_CHAIN"]=="1":
            need(filters["chain_frames"]==2 and filters["reused_uploads"]==6 and filters["stage_waits"]==6
                 and not filters["chain_active"] and not filters["publication_pending"], "filter chain coverage")
    else:
        need(filters is None, "unexpected filters")
    if p["phase"]=="stages":
        need(d["stage_timing"]["count"]==t["completed"] and
             d["stage_timing"]["device_interval_is_overlapping"] is True, "stage evidence")
    else:
        need("stage_timing" not in d, "uninstrumented ABBA")
    need(math.isfinite(metrics["wall_ms"]) and metrics["wall_ms"]>0, "wall time")
    return d

def summary(p, runs):
    need(len(runs)==len(p["runs"]) and [x["arm"] for x in runs]==[x["arm"] fo