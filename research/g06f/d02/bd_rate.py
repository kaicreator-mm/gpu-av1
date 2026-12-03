#!/usr/bin/env python3
"""BD-rate from two JSON arrays of RD points; refuses extrapolation."""
import argparse
import json
import math
from pathlib import Path


def solve(matrix, rhs):
    n = len(rhs)
    a = [list(matrix[i]) + [rhs[i]] for i in range(n)]
    for col in range(n):
        pivot = max(range(col, n), key=lambda row: abs(a[row][col]))
        if abs(a[pivot][col]) < 1e-14:
            raise ValueError("singular RD fit")
        a[col], a[pivot] = a[pivot], a[col]
        scale = a[col][col]
        for j in range(col, n + 1):
            a[col][j] /= scale
        for row in range(n):
            if row == col:
                continue
            factor = a[row][col]
            for j in range(col, n + 1):
                a[row][j] -= factor * a[col][j]
    return [a[i][n] for i in range(n)]


def fit_cubic(points):
    if len(points) < 4:
        raise ValueError("BD-rate requires at least four RD points per curve")
    xs = [float(p["psnr"]["y"]) for p in points]
    ys = [math.log(float(p["rate_bps"])) for p in points]
    if any(not math.isfinite(x) for x in xs + ys):
        raise ValueError("non-finite RD point")
    ordered = sorted(zip(xs, ys))
    if any(ordered[i][1] >= ordered[i+1][1] for i in range(len(ordered)-1)):
        raise ValueError("non-monotonic RD curve; report raw points and re-encode, do not silently drop points")
    if len(set(xs)) != len(xs):
        raise ValueError("duplicate PSNR-Y values; collapse or re-encode points")
    if len(points) != 4:
        raise ValueError("this first bounded implementation accepts exactly four points")
    matrix = [[x ** power for power in range(4)] for x in xs]
    return solve(matrix, ys), min(xs), max(xs)


def integral(coeff, low, high):
    return sum(coeff[i] * (high ** (i + 1) - low ** (i + 1)) / (i + 1) for i in range(4))


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--reference", type=Path, required=True)
    parser.add_argument("--candidate", type=Path, required=True)
    args = parser.parse_args()
    reference = json.loads(args.reference.read_text())
    candidate = json.loads(args.candidate.read_text())
    if not isinstance(reference, list) or not isinstance(candidate, list):
        raise ValueError("input files must each contain an array of RD point objects")
    ref_fit, ref_low, ref_high = fit_cubic(reference)
    cand_fit, cand_low, cand_high = fit_cubic(candidate)
    low = max(ref_low, cand_low)
    high = min(ref_high, cand_high)
    if not high > low:
        raise ValueError("no overlapping PSNR-Y interval; extrapolation is forbidden")
    average_log_rate_delta = (integral(cand_fit, low, high) - integral(ref_fit, low, high)) / (high - low)
    result = {
        "schema": "gpu-av1-g06f-d02-bd-rate-v1",
        "reference_points": len(reference),
        "candidate_points": len(candidate),
        "overlap_psnr_y": [low, high],
        "bd_rate_percent": (math.exp(average_log_rate_delta) - 1.0) * 100.0,
        "extrapolation": False
    }
    print(json.dumps(result, sort_keys=True))


if __name__ == "__main__":
    main()
