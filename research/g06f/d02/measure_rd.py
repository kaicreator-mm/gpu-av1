#!/usr/bin/env python3
"""Compute per-plane PSNR and 8x8-window SSIM from raw YUV420 frames."""
import argparse
import hashlib
import json
import math
from pathlib import Path


def sha256(path):
    h = hashlib.sha256()
    with Path(path).open("rb") as stream:
        for chunk in iter(lambda: stream.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def ssim_plane(a, b, width, height, block=8):
    if width % block or height % block:
        raise ValueError("plane dimensions must be divisible by SSIM block size")
    c1 = (0.01 * 255) ** 2
    c2 = (0.03 * 255) ** 2
    values = []
    for by in range(0, height, block):
        for bx in range(0, width, block):
            av = [a[(by + y) * width + bx + x] for y in range(block) for x in range(block)]
            bv = [b[(by + y) * width + bx + x] for y in range(block) for x in range(block)]
            count = len(av)
            ma = sum(av) / count
            mb = sum(bv) / count
            va = sum((v - ma) ** 2 for v in av) / count
            vb = sum((v - mb) ** 2 for v in bv) / count
            cov = sum((av[i] - ma) * (bv[i] - mb) for i in range(count)) / count
            numerator = (2 * ma * mb + c1) * (2 * cov + c2)
            denominator = (ma * ma + mb * mb + c1) * (va + vb + c2)
            values.append(numerator / denominator)
    return sum(values) / len(values)


def read_metrics(reference, decoded, width, height, frames):
    y_size = width * height
    c_width, c_height = width // 2, height // 2
    c_size = c_width * c_height
    frame_size = y_size + 2 * c_size
    ref = Path(reference).read_bytes()
    dec = Path(decoded).read_bytes()
    expected = frame_size * frames
    if len(ref) != expected or len(dec) != expected:
        raise ValueError(f"YUV size mismatch: expected {expected}, got ref={len(ref)} dec={len(dec)}")
    sums = [0, 0, 0]
    counts = [0, 0, 0]
    ssim_sums = [0.0, 0.0, 0.0]
    ssim_counts = [0, 0, 0]
    plane_dims = [(width, height), (c_width, c_height), (c_width, c_height)]
    for frame in range(frames):
        base = frame * frame_size
        for plane, (pw, ph) in enumerate(plane_dims):
            size = pw * ph
            offset = base + (0 if plane == 0 else y_size if plane == 1 else y_size + c_size)
            a = ref[offset:offset + size]
            b = dec[offset:offset + size]
            sums[plane] += sum((x - y) * (x - y) for x, y in zip(a, b))
            counts[plane] += size
            ssim_sums[plane] += ssim_plane(a, b, pw, ph)
            ssim_counts[plane] += 1
    psnr = {}
    ssim = {}
    for i, name in enumerate(("y", "u", "v")):
        mse = sums[i] / counts[i]
        psnr[name] = None if mse == 0 else 10.0 * math.log10((255.0 * 255.0) / mse)
        ssim[name] = ssim_sums[i] / ssim_counts[i]
    return {"psnr": psnr, "ssim": ssim, "sse": dict(zip(("y", "u", "v"), sums))}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--reference", type=Path, required=True)
    parser.add_argument("--decoded", type=Path, required=True)
    parser.add_argument("--encoded", type=Path, required=True)
    parser.add_argument("--width", type=int, required=True)
    parser.add_argument("--height", type=int, required=True)
    parser.add_argument("--frames", type=int, required=True)
    parser.add_argument("--fps", type=float, required=True)
    parser.add_argument("--encoder", required=True)
    parser.add_argument("--track", choices=("all-intra", "low-delay"), required=True)
    parser.add_argument("--qp", type=int, required=True)
    args = parser.parse_args()
    if args.width <= 0 or args.height <= 0 or args.width % 2 or args.height % 2:
        parser.error("width and height must be positive even numbers")
    if args.frames <= 0 or args.fps <= 0:
        parser.error("frames and fps must be positive")
    metrics = read_metrics(args.reference, args.decoded, args.width, args.height, args.frames)
    encoded_bytes = args.encoded.stat().st_size
    result = {
        "schema": "gpu-av1-g06f-d02-rd-point-v1",
        "encoder": args.encoder,
        "track": args.track,
        "qp": args.qp,
        "width": args.width,
        "height": args.height,
        "frames": args.frames,
        "fps": args.fps,
        "encoded_bytes": encoded_bytes,
        "rate_bps": encoded_bytes * 8.0 * args.fps / args.frames,
        "bpp": encoded_bytes * 8.0 / (args.frames * args.width * args.height * 1.5),
        "reference_sha256": sha256(args.reference),
        "decoded_sha256": sha256(args.decoded),
        "encoded_sha256": sha256(args.encoded),
        **metrics
    }
    print(json.dumps(result, sort_keys=True))


if __name__ == "__main__":
    main()
