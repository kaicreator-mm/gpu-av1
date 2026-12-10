"""B00 prospective CPU comparator matrix; plans and validates, never launches work.
Draft protocol remains non-authoritative. Holdout media is not read.
"""
import hashlib
import json
import math
import statistics

def need(ok, why):
    if not ok:
        raise ValueError(why)

def digest(obj):
    return hashlib.sha256(json.dumps(obj, sort_keys=True, separators=(",", ":"),
                                     allow_nan=False).encode()).hexdigest()

def plan(protocol, tuning):
    need(protocol["status"] == "DRAFT_NOT_OWNER_APPROVED_NOT_EXECUTABLE_PRODUCT_PROTOCOL",
         "only known draft scope")
    need(tuning["status"] == "VERIFIED_TUNING_ONLY_NOT_FULL_CORPUS_ADMISSION", "tuning scope")
    p = protocol["diagnostic_clips"]
    n = tuning["normalized"]
    need(p["geometry"] == [n["width"], n["height"]] and
         all(p[k] == n[k] for k in ("fps", "frames", "pixel_format")), "geometry drift")
    arms, points, repeats = p["arms"], p["quality_points"], p["repeats"]
    need(arms == ["svt-p10", "svt-p12", "aom-good8", "aom-rt8"] and
         points == [28, 36, 44, 52] and repeats == 3, "draft matrix drift")
    need(p["gop"] == 120 and p["threads"] == 16, "GOP/thread drift")
    families = sorted(tuning["families"], key=lambda x: x["family"])
    need(2 <= len(families) <= 16, "family budget")
    need(len({f["family"] for f in families}) == len(families) and
         len({f["normalized_sha256"] for f in families}) == len(families), "duplicate family/input")
    rows = []
    # Alternate rotations within each paired (source, quality, repeat) group.
    for repeat in range(repeats):
        for fi, f in enumerate(families):
            for qi, crf in enumerate(points):
                offset = (repeat + fi + qi) % len(arms)
                for arm in arms[offset:] + arms[:offset]:
                    row = dict(family=f["family"], source_sha256=f["normalized_sha256"],
                               arm=arm, crf=crf, repeat=repeat, width=n["width"],
                               height=n["height"], fps=n["fps"], frames=n["frames"],
                               gop=p["gop"], threads=p["threads"])
                    rows.append(dict(row, run_id=digest(row), ordinal=len(rows)))
    return dict(status="DRAFT_PLAN_NOT_EXECUTION_AUTHORITY",
                protocol_sha256=digest(protocol), tuning_sha256=digest(tuning),
                runs=rows, run_count=len(rows))

def summarize(matrix, receipts):
    """Exact full-matrix diagnostic aggregation; never selects anchors or approves gates.
    Each receipt is bound to a distinct run and ordered invocation receipt.
    """
    rows = matrix["runs"]
    need(matrix["status"] == "DRAFT_PLAN_NOT_EXECUTION_AUTHORITY" and
         matrix["run_count"] == len(rows) == len(receipts), "incomplete/extra matrix")
    need(len({r["run_id"] for r in rows}) == len(rows), "duplicate plan")
    groups = {}
    for row, envelope in zip(rows, receipts):
        need(envelope["run_id"] == row["run_id"] and envelope["ordinal"] == row["ordinal"],
             "run identity/order mismatch")
        r = envelope["result"]
        for key in ("source_sha256","arm","crf","width","height","fps","frames","gop","threads"):
            need(r[key] == row[key], "receipt scope drift: " + key)
        need(r["dual_decoder_exact"] is True and r["fixed_gop_verified"] is True, "correctness")
        need(r["keyframe_indices"] == list(range(0,row["frames"],row["gop"])), "GOP witness")
        need(type(r["encode_ns"]) is int and r["encode_ns"] > 0 and
             type(r["payload_bytes"]) is int and r["payload_bytes"] > 0, "measurement")
        for key in ("psnr_db","ssim"):
            need(type(r[key]) in (int,float) and math.isfinite(r[key]), "finite quality")
        need(r["psnr_db"] >= 0 and 0 <= r["ssim"] <= 1, "quality range")
        k = (row["family"], row["arm"], row["crf"])
        groups.setdefault(k, []).append((row["frames"]*1e9/r["encode_ns"],
            r["payload_bytes"]*8*row["fps"]/row["frames"], r["psnr_db"],r["ssim"]))
    out = []
    for k, vals in sorted(groups.items()):
        need(len(vals) == 3, "replicate count")
        metrics = {}
        for name, values in zip(("fps","payload_bps","psnr_db","ssim"), zip(*vals)):
            metrics[name] = dict(median=statistics.median(values), minimum=min(values), maximum=max(values))
        out.append(dict(family=k[0],arm=k[1],crf=k[2],replicates=len(vals),metrics=metrics))
    return dict(status="DIAGNOSTIC_AGGREGATION_ONLY", points=out,
                independent_families=len({r["family"] for r in rows}),
                anchor_selected=False, product_qualified=False)
