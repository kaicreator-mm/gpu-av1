"""Repeat the exact host-affinity ABBA protocol for two planner executables.

Both executables must use the archived planner_real fixture and emit the
common JSON fields. The new executable may add the large-frontier result.
No external timing or modeled codec throughput is inferred.
"""
import argparse
import json
import os
from pathlib import Path
import statistics
import subprocess

p = argparse.ArgumentParser()
p.add_argument("before", type=Path)
p.add_argument("after", type=Path)
p.add_argument("oracle", type=Path)
p.add_argument("output", type=Path)
p.add_argument("--blocks", type=int, default=8)
a = p.parse_args()
assert a.blocks > 0
cpu = min(os.sched_getaffinity(0))
executables = {"before": a.before.resolve(), "after": a.after.resolve()}
keys = ["actual_groups", "actual_candidates", "semantic_tasks",
        "cpu_only_steps", "mixed_steps", "mixed_cpu", "mixed_gpu",
        "explicit_transfers", "transfer_bytes", "ordered_commits",
        "cpu_modeled_ns", "mixed_modeled_ns", "mixed_attempts", "retirements", "large_tasks", "large_steps", "large_attempts"]

def run(mode):
    return json.loads(subprocess.check_output(
        ["taskset", "-c", str(cpu), str(executables[mode]), str(a.oracle.resolve())],
        text=True))

for mode in executables:
    run(mode)
rows = []
reference = None
for block in range(a.blocks):
    for mode in ["before", "after", "after", "before"]:
        report = run(mode)
        metrics = {k: report[k] for k in keys}
        if reference is None:
            reference = metrics
        assert metrics == reference
        assert all(report[k] for k in ["deterministic", "replay_checks", "capacity_and_negative_checks"])
        rows.append({"block": block, "mode": mode, "report": report})

def stats(xs):
    return {"n": len(xs), "median_ns": statistics.median(xs),
            "min_ns": min(xs), "max_ns": max(xs)}

result = {}
for label, key in [("small", "planning_wall_ns"), ("large", "large_planning_wall_ns")]:
    z = {mode: stats([r["report"][key] for r in rows if r["mode"] == mode])
         for mode in executables}
    z["median_reduction_pct"] = 100 * (1 - z["after"]["median_ns"] / z["before"]["median_ns"])
    result[label] = z
a.output.write_text(json.dumps({"protocol": "one affinity lane, one warmup each, ABBA; same 24/96 task default one-epoch fixtures; planning time only",
                               "cpu": cpu, "same_summary": reference, "stats": result, "runs": rows},
                              indent=2) + "\n")
print(json.dumps(result))
