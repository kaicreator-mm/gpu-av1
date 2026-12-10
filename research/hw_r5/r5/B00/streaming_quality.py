"""Full-video streaming quality witness; not an encoder, timing, or resource qualification."""
import argparse
from fractions import Fraction
import json
import math
from pathlib import Path
import re
import subprocess
from streaming_dual_decode import digest, need, audit_hashes


def stats(path, frames):
    count = 0
    with Path(path).open() as f:
        for line in f:
            if line.startswith('n:'):
                count += 1
                need(int(line.split()[0][2:]) == count, 'metric frame order')
            else:
                raise ValueError('unexpected metric stats line')
    need(count == frames, 'metric frame count')
    return digest(path)


def verify(ffmpeg, source, ivf, source_receipt, dual_receipt, out, *, frames, fps, width, height, threads, timeout):
    need(2 <= frames <= 36000 and 1 <= fps <= 60, 'frame budget')
    need(64 <= width <= 1920 and 64 <= height <= 1080 and width % 2 == height % 2 == 0, 'geometry')
    need(1 <= threads <= 16 and 1 <= timeout <= 14400, 'execution budget')
    source, ivf, source_receipt, dual_receipt, out = map(lambda p: Path(p).resolve(), (source, ivf, source_receipt, dual_receipt, out))
    source_id, ivf_id = digest(source), digest(ivf)
    sr, dr = (json.loads(p.read_text()) for p in (source_receipt, dual_receipt))
    need(sr['source_sha256'] == source_id and sr['frames'] == frames, 'source receipt identity')
    meta = sr['meta']
    need(int(meta['width']) == width and int(meta['height']) == height and Fraction(meta['avg_frame_rate']) == fps, 'source geometry/rate')
    start = Fraction(sr['first_pts_seconds'])
    need(start == int(meta['start_pts'])*Fraction(meta['time_base']), 'source start PTS identity')
    source_ledger = source_receipt.parent / 'source.framehash'
    need(digest(source_ledger) == sr['normalized_hash_manifest_sha256'], 'source ledger identity')
    tick = Fraction(meta['time_base'])
    need(Fraction(sr.get('source_timebase', meta['time_base'])) == tick and 0 < tick <= Fraction(1, 2*fps), 'source timebase')
    tb = None
    count = 0
    with source_ledger.open() as f:
        for line in f:
            if line.startswith('#tb 0:'):
                need(tb is None, 'duplicate source timebase')
                tb = Fraction(line.split(':', 1)[1].strip())
            elif line.strip() and not line.startswith('#'):
                row = [v.strip() for v in line.split(',')]
                need(len(row) == 6 and row[0] == '0' and tb == tick, 'source ledger shape')
                need(count < frames and abs(int(row[2])*tick-start-Fraction(count, fps)) <= (tick/2 if Fraction(1, fps)/tick % 1 else 0), 'source PTS')
                need(int(row[4]) == width*height*3//2 and len(row[5]) == 64 and len(bytes.fromhex(row[5])) == 32, 'source frame identity')
                count += 1
    need(count == frames, 'source ledger count')
    need(dr['status'] == 'STREAMING_DUAL_DECODE_ONLY' and dr['dual_decoder_exact'] is True and dr['ivf_sha256'] == ivf_id, 'dual receipt identity')
    need(all(dr[k] == v for k, v in dict(frames=frames, fps=fps, width=width, height=height).items()), 'dual receipt scope')
    proofs = {}
    for decoder in ('libdav1d', 'libaom-av1'):
        proofs[decoder] = audit_hashes(dual_receipt.parent/(decoder+'.framehash'), frames=frames, fps=fps, width=width, height=height)
        need(proofs[decoder] == dr['decoders'][decoder], 'decoder ledger drift')
    need(proofs['libdav1d']['ordered_frame_sha256'] == proofs['libaom-av1']['ordered_frame_sha256'], 'decoder mismatch')
    out.mkdir(parents=True, exist_ok=False)
    # Explicit no-repeat framesync. Exact source/decoded frame counts were witnessed before metrics.
    graph = (f'[0:v:0]format=yuv420p,settb=1/{fps},setpts=N,split=2[refp][refs];'
             f'[1:v:0]format=yuv420p,settb=1/{fps},setpts=N,split=2[distp][dists];'
             '[distp][refp]psnr=stats_file=psnr.stats:shortest=1:repeatlast=0[p];'
             '[dists][refs]ssim=stats_file=ssim.stats:shortest=1:repeatlast=0[s]')
    cmd = [str(Path(ffmpeg).resolve()), '-nostdin', '-hide_banner', '-loglevel', 'info', '-xerror',
           '-threads', str(threads), '-i', str(source), '-threads', str(threads), '-c:v', 'libdav1d', '-i', str(ivf),
           '-filter_complex_threads', str(min(threads, 4)), '-filter_complex', graph,
           '-map', '[p]', '-map', '[s]', '-an', '-fps_mode', 'passthrough', '-f', 'null', '-']
    log = out/'quality.log'
    with log.open('xb') as f:
        subprocess.run(cmd, cwd=out, stdout=f, stderr=subprocess.STDOUT, check=True, timeout=timeout)
    data = log.read_text()
    q, s = re.findall(r'average:([\d.]+|inf)', data), re.findall(r'All:([\d.]+)', data)
    need(len(q) == len(s) == 1, 'missing/ambiguous aggregate metrics')
    psnr, ssim = float(q[0]), float(s[0])
    need(psnr >= 0 and (math.isfinite(psnr) or psnr == math.inf), 'invalid PSNR')
    need(math.isfinite(ssim) and 0 <= ssim <= 1, 'invalid SSIM')
    hashes = {name: stats(out/(name+'.stats'), frames) for name in ('psnr', 'ssim')}
    need(digest(source) == source_id and digest(ivf) == ivf_id, 'input drift')
    result = dict(status='STREAMING_QUALITY_ONLY', formal_authority=False, source_sha256=source_id, ivf_sha256=ivf_id,
                  source_receipt_sha256=digest(source_receipt), dual_receipt_sha256=digest(dual_receipt),
                  frames=frames, fps=fps, width=width, height=height, psnr_db=psnr if math.isfinite(psnr) else 'inf',
                  ssim=ssim, stats_sha256=hashes, quality_log_sha256=digest(log), command=cmd)
    with (out/'receipt.json').open('x') as f:
        json.dump(result, f, indent=2, allow_nan=False)
    return result


def main():
    p = argparse.ArgumentParser()
    for name in ('ffmpeg', 'source', 'ivf', 'source-receipt', 'dual-receipt', 'out'):
        p.add_argument('--'+name, required=True)
    for name in ('frames', 'fps', 'width', 'height', 'threads', 'timeout'):
        p.add_argument('--'+name, type=int, required=True)
    print(json.dumps(verify(**vars(p.parse_args()))))


if __name__ == '__main__':
    main()
