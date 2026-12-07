"""Pure bounded comparison on complete paired observations, not a runner.
Each block has serialized/mixed/mixed/serialized exact work and output.
Independent correctness/safety/overlap evidence is supplied by S06.
"""
import json
import math
import random
import statistics
import sys

ORDER = ("serialized", "mixed", "mixed", "serialized")

def analyze(blocks, protocol):
    q = protocol["qualification"]
    if len(blocks) != q["paired_blocks_per_candidate"]:
        raise ValueError("incomplete prospective block count")
    ratios = []
    ref = None
    for block in blocks:
        if tuple(r["mode"] for r in block) != ORDER:
            raise ValueError("invalid ABBA order")
        for r in block:
            identity = (r["workload_sha256"], r["output_sha256"], r["useful_work"])
            if ref is None:
                ref = identity
            if identity != ref or r["useful_work"] <= 0 or r["wall_ns"] <= 0:
                raise ValueError("mismatched useful work/output or timing")
            if not r["safe"] or not r["exact"]:
                raise ValueError("safety/correctness failure")
        # Use block mean of the two opposite-direction adjacent log ratios.
        ratios.append((math.log(block[0]["wall_ns"] / block[1]["wall_ns"]) +
                       math.log(block[3]["wall_ns"] / block[2]["wall_ns"])) / 2)
    rng = random.Random(q["bootstrap_seed"])
    boot = sorted(statistics.median(rng.choices(ratios, k=len(ratios)))
                  for _ in range(q["bootstrap_samples"]))
    lo = boot[int(0.025*len(boot))]
    hi = boot[min(len(boot)-1, int(0.975*len(boot)))]
    med = statistics.median(ratios)
    return {"blocks": len(ratios), "block_log_ratios": ratios,
            "median_ratio": math.exp(med), "bootstrap_ratio_interval": [math.exp(lo), math.exp(hi)],
            "positive_timing_evidence": med > 0 and lo > 0,
            "physical_qualification": False,
            "note": "timing decision only; real overlap, authority, correctness and resource evidence separately required"}

if __name__ == "__main__":
    print(json.dumps(analyze(json.load(open(sys.argv[1])), json.load(open(sys.argv[2]))), indent=2))
