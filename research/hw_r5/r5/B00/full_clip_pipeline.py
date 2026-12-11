"""Bounded full-source comparator pipeline. Diagnostic only until separately qualified."""
import argparse
import json
import time
from pathlib import Path
from fractions import Fraction
import subprocess
from streaming_dual_decode import digest, need, verify as dual_verify
from streaming_quality import verify as quality_verify


def encode_command(ffmpeg, source, out, *, frames, fps, gop, threads, arm, crf):
    need(2 <= frames <= 36000 and 1 <= fps <= 60 and 2 <= gop <= frames, 'frame/GOP budget')
    need(1 <= threads <= 16 and 0 <= crf <= 63, 'thread/CRF budget')
    need(arm in ('svt-p10', 'svt-p12', 'aom-good8', 'aom-rt8'), 'arm')
    if arm.startswith('svt'):
        opts = ['-c:v', 'libsvtav1', '-preset', arm[5:], '-svtav1-params', f'lp={threads}']
    else:
        opts = ['-c:v', 'libaom-av1', '-cpu-used', '8', '-usage', 'realtime' if arm == 'aom-rt8' else 'good', '-row-mt', '1', '-lag-in-frames', '0', '-auto-alt-ref', '0']
    return [str(ffmpeg), '-nostdin', '-hide_banner', '-loglevel', 'error', '-xerror', '-n',
            '-threads', str(threads), '-i', str(source), '-map', '0:v:0', '-an', '-pix_fmt', 'yuv420p',
            '-vf', f'settb=1/{fps},setpts=N', '-fps_mode', 'passthrough', '-enc_time_base', f'1/{fps}',
            '-threads', str(threads), '-g', str(gop), '-keyint_min', str(gop), *opts,
            '-crf', str(crf), '-b:v', '0', '-f', 'ivf', str(out)]


def execute(ffmpeg, ffprobe, source, source_receipt, out, *, frames, fps, width, height, gop, threads, arm, crf, timeout, source_sha256, ffmpeg_sha256, ffprobe_sha256):
    from ivf_audit import audit_ivf
    from gop_audit import audit_gop
    from source_admission import framehash
    ffmpeg, ffprobe, source, source_receipt, out = map(lambda p: Path(p).resolve(), (ffmpeg, ffprobe, source, source_receipt, out))
    need(1 <= timeout <= 14400 and 64 <= width <= 1920 and 64 <= height <= 1080 and width % 2 == height % 2 == 0, 'execution budget')
    need(digest(source) == source_sha256 and digest(ffmpeg) == ffmpeg_sha256 and digest(ffprobe) == ffprobe_sha256, 'input/tool identity')
    sr = json.loads(source_receipt.read_text()); meta = sr['meta']
    need(sr['source_sha256'] == source_sha256 and sr['frames'] == frames, 'source receipt')
    need(int(meta['width']) == width and int(meta['height']) == height and Fraction(meta['avg_frame_rate']) == fps, 'source scope')
    tick = Fraction(meta['time_base']); ledger = source_receipt.parent / 'source.framehash'
    start_pts = Fraction(sr['first_pts_seconds'])
    need(start_pts == int(meta['start_pts'])*tick and Fraction(sr.get('source_timebase', meta['time_base'])) == tick and digest(ledger) == sr['normalized_hash_manifest_sha256'], 'source ledger identity')
    framehash(ledger, fps, frames, start_pts, width*height*3//2, tick)
    receipt_id = digest(source_receipt)
    ivf = out / 'output.ivf'
    cmd = encode_command(ffmpeg, source, ivf, frames=frames, fps=fps, gop=gop, threads=threads, arm=arm, crf=crf)
    out.mkdir(parents=True, exist_ok=False)
    start = time.perf_counter_ns()
    with (out/'encode.log').open('xb') as log:
        subprocess.run(cmd, stdout=log, stderr=subprocess.STDOUT, check=True, timeout=timeout)
    elapsed = time.perf_counter_ns()-start
    wire = audit_ivf(ivf, w=width, h=height, fps=fps, frames=frames)
    gop_proof = audit_gop(ffprobe, ivf, frames=frames, fps=fps, gop=gop, timeout=timeout)
    args = dict(frames=frames, fps=fps, width=width, height=height, threads=threads, timeout=timeout)
    dual = dual_verify(ffmpeg, ivf, out/'dual', **args)
    quality = quality_verify(ffmpeg, source, ivf, source_receipt, out/'dual'/'receipt.json', out/'quality', **args)
    need(digest(source) == source_sha256 and digest(ffmpeg) == ffmpeg_sha256 and digest(ffprobe) == ffprobe_sha256 and digest(source_receipt) == receipt_id, 'input/tool drift')
    result = dict(status='FULL_CLIP_DIAGNOSTIC_ONLY', formal_authority=False, arm=arm, crf=crf,
                  frames=frames, fps=fps, width=width, height=height, gop=gop, threads=threads,
                  transcode_ns=elapsed, transcode_fps=frames*1e9/elapsed,
                  timing_scope='source decode + AV1 encode + IVF mux; excludes verification',
                  source_sha256=source_sha256, source_receipt_sha256=receipt_id,
                  ffmpeg_sha256=ffmpeg_sha256, ffprobe_sha256=ffprobe_sha256,
                  ivf_sha256=digest(ivf), psnr_db=quality['psnr_db'], ssim=quality['ssim'],
                  payload_bps=wire['payload_bytes']*8*fps/frames, dual_decoder_exact=dual['dual_decoder_exact'],
                  dual_receipt_sha256=digest(out/'dual'/'receipt.json'), quality_receipt_sha256=digest(out/'quality'/'receipt.json'),
                  command=cmd, **wire, **gop_proof)
    with (out/'receipt.json').open('x') as f:
        json.dump(result, f, indent=2, allow_nan=False)
    return result


def main():
    p = argparse.ArgumentParser()
    for n in ('ffmpeg', 'ffprobe', 'source', 'source-receipt', 'out', 'arm', 'source-sha256', 'ffmpeg-sha256', 'ffprobe-sha256'):
        p.add_argument('--'+n, required=True)
    for n in ('frames','fps','width','height','gop','threads','crf','timeout'):
        p.add_argument('--'+n, type=int, required=True)
    print(json.dumps(execute(**vars(p.parse_args()))))


if __name__ == '__main__':
    main()
