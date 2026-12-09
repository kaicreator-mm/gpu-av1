#!/usr/bin/env python3
"""Validate and assemble ordered closed-GOP IVF files (not an AV1 parser)."""
import argparse
import hashlib
import json
from pathlib import Path
import struct
import subprocess
import tempfile

HEADER = struct.Struct('<4sHH4sHHIIII')
PACKET = struct.Struct('<IQ')
EXTS = ('ivf', 'yuv', 'ledger', 'proposals', 'tile', 'key.ledger', 'key.proposals', 'key.tile')


def require(ok, message):
    if not ok:
        raise ValueError(message)


def read_pair(path, width, height):
    with path.open('rb') as f:
        header = f.read(HEADER.size)
        require(len(header) == HEADER.size, 'short IVF header')
        magic, ver, size, codec, w, h, rate, scale, count, unused = HEADER.unpack(header)
        require((magic, ver, size, codec, w, h, count) ==
                (b'DKIF', 0, 32, b'AV01', width, height, 2), 'invalid GOP header')
        require(rate > 0 and scale > 0 and unused == 0, 'invalid timing/header')
        frames = []
        for pts in range(2):
            raw = f.read(PACKET.size)
            require(len(raw) == PACKET.size, 'short packet header')
            n, actual = PACKET.unpack(raw)
            require(0 < n <= 32 * 1024 * 1024 and actual == pts, 'invalid packet extent/PTS')
            data = f.read(n)
            require(len(data) == n, 'short packet')
            frames.append(data)
        require(not f.read(1), 'trailing IVF bytes')
    return (rate, scale), frames


def digest(path):
    with path.open('rb') as f:
        return hashlib.file_digest(f, 'sha256').hexdigest()


def file_for(root, index, ext):
    return root / (f'g{index}-{ext}' if ext.startswith('key.') else f'g{index}.{ext}')


def assemble(root, out, count, width, height):
    require(1 <= count <= 64, 'GOP count')
    require((width, height) in ((640, 384), (1920, 1080)), 'geometry')
    require(root.is_dir() and root.name.endswith('.complete'), 'unpublished group')
    expected = {file_for(root, i, e).name for i in range(count) for e in EXTS}
    require({p.name for p in root.iterdir()} == expected, 'incomplete or unexpected GOP files')
    require(not out.exists(), 'output already exists')
    out.mkdir()
    hashes = []
    timing = None
    with (out / 'ordered.ivf').open('wb') as ivf, (out / 'ordered.yuv').open('wb') as recon:
        for i in range(count):
            ts, frames = read_pair(file_for(root, i, 'ivf'), width, height)
            if timing is None:
                timing = ts
                ivf.write(HEADER.pack(b'DKIF', 0, 32, b'AV01', width, height, *ts, count * 2, 0))
            require(ts == timing, 'inconsistent GOP time base')
            for j, data in enumerate(frames):
                ivf.write(PACKET.pack(len(data), i * 2 + j))
                ivf.write(data)
            yuv = file_for(root, i, 'yuv')
            require(yuv.stat().st_size == width * height * 3, 'invalid recon extent')
            recon.write(yuv.read_bytes())
            hashes.append({e: digest(file_for(root, i, e)) for e in EXTS})
    return {'gops': count, 'frames': count * 2, 'hashes': hashes,
            'ivf': digest(out / 'ordered.ivf'), 'recon': digest(out / 'ordered.yuv')}


def verify_decode(out):
    expected = digest(out / 'ordered.yuv')
    for decoder in ('libaom-av1', 'libdav1d'):
        with tempfile.TemporaryDirectory(dir=out) as tmp:
            target = Path(tmp) / 'decode.yuv'
            cmd = ['ffmpeg', '-nostdin', '-hide_banner', '-loglevel', 'error', '-xerror',
                   '-threads', '1', '-c:v', decoder, '-i', str(out / 'ordered.ivf'),
                   '-map', '0:v:0', '-an', '-pix_fmt', 'yuv420p', '-f', 'rawvideo', str(target)]
            subprocess.run(cmd, check=True, timeout=180)
            require(digest(target) == expected, f'{decoder} reconstruction mismatch')


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('group', type=Path)
    p.add_argument('output', type=Path)
    p.add_argument('gops', type=int)
    p.add_argument('width', type=int)
    p.add_argument('height', type=int)
    p.add_argument('--reference', type=Path, help='JSON receipt from the same-strategy baseline')
    a = p.parse_args()
    result = assemble(a.group, a.output, a.gops, a.width, a.height)
    if a.reference:
        ref = json.loads(a.reference.read_text())
        require(all(result[k] == ref[k] for k in result), 'same-strategy group mismatch')
    verify_decode(a.output)
    result['dual_decoder_exact'] = True
    (a.output / 'receipt.json').write_text(json.dumps(result, indent=2) + '\n')
    print(json.dumps(result))


if __name__ == '__main__':
    main()
