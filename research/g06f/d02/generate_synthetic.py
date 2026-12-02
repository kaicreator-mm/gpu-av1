#!/usr/bin/env python3
"""Generate small deterministic 8-bit YUV420 functional clips for G06-F."""
import argparse
import hashlib
import json
import math
from pathlib import Path


def noise(x, y, frame, salt):
    value = (x * 1103515245 + y * 12345 + frame * 2654435761 + salt * 2246822519) & 0xFFFFFFFF
    value ^= value >> 15
    value = (value * 2246822519) & 0xFFFFFFFF
    return (value >> 24) & 255


def natural_y(x, y, frame):
    wave = 18 * math.sin((x + frame * 7) / 19.0) + 13 * math.cos((y - frame * 4) / 17.0)
    grain = (noise(x, y, frame, 1) % 9) - 4
    return max(0, min(255, int(52 + 0.38 * x + 0.21 * y + wave + grain)))


def screen_y(x, y, frame):
    value = 28 + ((x // 24 + y // 20) % 2) * 8
    if 12 <= x < 176 and 18 <= y < 44:
        value = 210
    if 22 <= x < 160 and 64 <= y < 148:
        value = 56
        if (y % 17) < 3 and 32 < x < 145:
            value = 178
    if 18 + frame * 8 <= x < 52 + frame * 8 and 170 <= y < 222:
        value = 238
    if x % 32 in (0, 1) or y % 32 in (0, 1):
        value = 92
    return value


def texture_y(x, y, frame):
    low_light = 18 + ((x + 2 * y + frame * 3) % 17)
    grain = noise(x, y, frame, 7) % 48
    checker = 11 if ((x // 3 + y // 5 + frame) & 1) else 0
    return min(255, low_light + grain + checker)


def scene_y(x, y, frame):
    if frame < 2:
        return natural_y(x, y, frame)
    return screen_y(x, y, frame - 2)


def chroma(x, y, frame, plane, kind):
    if kind == "screen":
        return 128 + ((x // 16 + y // 12 + plane * 3) % 5 - 2) * 9
    if kind == "texture":
        return 112 + (noise(x, y, frame, 31 + plane) % 33)
    if kind == "scene" and frame >= 2:
        return 128 + ((x // 12 + plane * 2) % 7 - 3) * 6
    return max(0, min(255, 128 + int(13 * math.sin((x + frame * 3 + plane * 9) / 21.0))
                      + int(8 * math.cos((y - frame * 2) / 16.0))))


def make_frame(width, height, frame, kind):
    y_plane = bytearray(width * height)
    for y in range(height):
        for x in range(width):
            if kind == "natural":
                value = natural_y(x, y, frame)
            elif kind == "screen":
                value = screen_y(x, y, frame)
            elif kind == "texture":
                value = texture_y(x, y, frame)
            else:
                value = scene_y(x, y, frame)
            y_plane[y * width + x] = value
    cw, ch = width // 2, height // 2
    u_plane = bytearray(cw * ch)
    v_plane = bytearray(cw * ch)
    for y in range(ch):
        for x in range(cw):
            u_plane[y * cw + x] = chroma(x, y, frame, 0, kind)
            v_plane[y * cw + x] = chroma(x, y, frame, 1, kind)
    return bytes(y_plane + u_plane + v_plane)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--out-dir", type=Path, required=True)
    parser.add_argument("--width", type=int, default=192)
    parser.add_argument("--height", type=int, default=256)
    parser.add_argument("--frames", type=int, default=4)
    parser.add_argument("--fps", type=int, default=30)
    args = parser.parse_args()
    if args.width <= 0 or args.height <= 0 or args.width % 2 or args.height % 2:
        parser.error("width and height must be positive even numbers")
    if not 2 <= args.frames <= 4 or args.fps <= 0:
        parser.error("frames must be 2..4 and fps must be positive")
    args.out_dir.mkdir(parents=True, exist_ok=True)
    clips = []
    for kind in ("natural", "screen", "texture", "scene"):
        path = args.out_dir / (kind + ".yuv")
        digest = hashlib.sha256()
        with path.open("wb") as output:
            for frame in range(args.frames):
                payload = make_frame(args.width, args.height, frame, kind)
                output.write(payload)
                digest.update(payload)
        clips.append({
            "name": kind,
            "path": path.name,
            "sha256": digest.hexdigest(),
            "frames": args.frames,
            "width": args.width,
            "height": args.height,
            "fps": args.fps,
            "bit_depth": 8,
            "chroma": "4:2:0",
            "classification": kind + "-like synthetic functional input",
            "license": "original deterministic generator output",
            "quality_claim": "functional-only; not an external corpus or CTC quality claim"
        })
    manifest = {
        "schema": "gpu-av1-g06f-d02-synthetic-inputs-v1",
        "generator": "research/g06f/d02/generate_synthetic.py",
        "frames": args.frames,
        "width": args.width,
        "height": args.height,
        "fps": args.fps,
        "clips": clips
    }
    (args.out_dir / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(manifest, sort_keys=True))


if __name__ == "__main__":
    main()
