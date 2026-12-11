"""B00 streaming dual-decoder witness; no timing or product authority."""
import argparse
import hashlib
import json
from fractions import Fraction
from pathlib import Path
import subprocess


def need(ok, why):
    if not ok:
        raise ValueError(why)


def digest(path):
    with Path(path).open('rb') as f:
        return hashlib.file_digest(f, 'sha256').hexdigest()


def audit_hashes(path, *, frames, fps, width, height):
    tb = None
    dimensions = None
    count = 0
    ledger = hashlib.sha256()
    with Path(path).open() as f:
        for line in f:
            if line.startswith('#tb 0:'):
                need(tb is None, 'duplicate timebase')
                tb = Fraction(line.split(':', 1)[1].strip())
            elif line.startswith('#dimensions 0:'):
                need(dimensions is None, 'duplicate dimensions')
                dimensions = line.split(':', 1)[1].strip()
            elif line.strip() and not line.startswith('#'):
                s = [x.strip() for x in line.split(',')]
                need(len(s) == 6 and s[0] == '0', 'framehash shape')
                need(tb is not None and tb > 0, 'missing timebase')
                need(count < frames and int(s[2])*tb == Fraction(count, fps), 'frame PTS/extent')
                need(dimensions == f'{width}x{height}', 'frame dimensions')
                need(int(s[4]) == width*height*3//2, 'frame byte extent')
                need(len(s[5]) == 64 and len(bytes.fromhex(s[5])) == 32, 'frame digest')
                ledger.update(bytes.fromhex(s[5]))
                count += 1
    need(count == frames, 'frame count')
    return dict(frames=count, ordered_frame_sha256=ledger.hexdigest(), ledger_sha256=digest(path))


def verify(ffmpeg, ivf, out, *, frames, fps, width, height, threads, timeout):
    need(2 <= frames <= 36000 and 1 <= fps <= 60, 'frame budget')
    need(64 <= width <= 1920 and 64 <= height <= 1080 and width % 2 == height % 2 == 0, 'geometry')
    need(1 <= threads <= 16 and 1 <= timeout <= 14400, 'execution budget')
    ivf, out = Path(ivf).resolve(), Path(out).resolve()
    identity = digest(ivf)
    out.mkdir(parents=True, exist_ok=False)
    proofs = {}
    for decoder in ('libdav1d', 'libaom-av1'):
        path = out / (decoder + '.framehash')
        cmd = [str(ffmpeg), '-nostdin', '-v', 'error', '-xerror', '-n',
               '-threads', str(threads), '-c:v', decoder, '-i', str(ivf),
               '-map', '0:v:0', '-an', '-pix_fmt', 'yuv420p', '-fps_mode', 'passthrough',
               '-f', 'framehash', '-hash', 'sha256', str(path)]
        with (out / (decoder + '.log')).open('xb') as log:
            subprocess.run(cmd, stdout=log, stderr=subprocess.STDOUT, check=True, timeout=timeout)
        proofs[decoder] = audit_hashes(path, frames=frames, fps=fps, width=width, height=height)
    need(proofs['libdav1d']['ordered_frame_sha256'] == proofs['libaom-av1']['ordered_frame_sha256'], 'dual decoder mismatch')
    need(digest(ivf) == identity, 'IVF changed')
    result = dict(status='STREAMING_DUAL_DECODE_ONLY', ivf_sha256=identity,
                  frames=frames, fps=fps, width=width, height=height, threads=threads,
                  dual_decoder_exact=True, decoders=proofs, formal_authority=False)
    with (out / 'receipt.json').open('x') as f:
        json.dump(result, f, indent=2, allow_nan=False)
    return result


def main():
    p = argparse.ArgumentParser()
    p.add_argument('--ffmpeg', required=True)
    p.add_argument('--ivf', required=True)
    p.add_argument('--out', required=True)
    for name in ('frames', 'fps', 'width', 'height', 'threads', 'timeout'):
        p.add_argument('--' + name, type=int, required=True)
    a = p.parse_args()
    print(json.dumps(verify(a.ffmpeg, a.ivf, a.out, frames=a.frames, fps=a.fps,
                            width=a.width, height=a.height, threads=a.threads, timeout=a.timeout)))


if __name__ == '__main__':
    main()
