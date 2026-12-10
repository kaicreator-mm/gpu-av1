"""Bounded B00 comparator measurement core; caller owns physical admission.
No GPU use, no candidate selection, no automatic protocol approval.
"""
import hashlib
import json
import math
import pathlib
import re
import subprocess
import time
from ivf_audit import audit_ivf
from gop_audit import audit_gop


def need(condition, message):
    if not condition:
        raise ValueError(message)


def sha256(path):
    with pathlib.Path(path).open('rb') as f:
        return hashlib.file_digest(f, 'sha256').hexdigest()


def validate_split(tuning, holdout):
    """Holdout may contain commitments only, not file paths."""
    need(len(tuning) >= 2 and len(holdout) >= 2, 'at least two source families per split')
    for rows in (tuning, holdout):
        for x in rows:
            need(isinstance(x.get('family'), str) and bool(x['family'].strip()), 'family')
            need(bool(re.fullmatch(r'[0-9a-f]{64}', x.get('source_sha256', ''))), 'source sha')
            need(bool(re.fullmatch(r'[0-9a-f]{64}', x.get('normalized_sha256', ''))), 'normalized sha')
        need(len({x['family'] for x in rows}) >= 2, 'distinct families')
    for key in ('family', 'source_sha256', 'normalized_sha256'):
        need(not ({x[key] for x in tuning} & {x[key] for x in holdout}), 'split leakage: ' + key)
    need(all('path' not in x for x in holdout), 'holdout path disclosure')


def commands(ffmpeg, src, dst, w, h, frames, fps, gop, threads, arm, crf):
    need(arm in ('svt-p10', 'svt-p12', 'aom-good8', 'aom-rt8'), 'unknown arm')
    need(type(crf) is int and 0 <= crf <= 63, 'crf')
    need(type(threads) is int and 1 <= threads <= 16, 'threads')
    need(type(w) is int and type(h) is int and 64 <= w <= 1920 and 64 <= h <= 1080 and w % 2 == h % 2 == 0, 'geometry')
    need(type(frames) is int and 2 <= frames <= 360 and type(fps) is int and 1 <= fps <= 60, 'bounded clip')
    need(type(gop) is int and 2 <= gop <= frames, 'gop')
    raw = ['-f', 'rawvideo', '-pixel_format', 'yuv420p', '-video_size', f'{w}x{h}', '-framerate', str(fps)]
    base = [str(ffmpeg), '-nostdin', '-hide_banner', '-loglevel', 'error', '-xerror', '-n']
    if arm.startswith('svt'):
        opts = ['-c:v', 'libsvtav1', '-preset', arm.split('p')[1], '-svtav1-params', f'lp={threads}']
    else:
        opts = ['-c:v', 'libaom-av1', '-cpu-used', '8', '-usage', 'realtime' if arm == 'aom-rt8' else 'good', '-row-mt', '1', '-lag-in-frames', '0', '-auto-alt-ref', '0']
    encode = base + raw + ['-i', str(src), '-frames:v', str(frames), '-an', '-threads', str(threads), '-g', str(gop), '-keyint_min', str(gop), *opts, '-crf', str(crf), '-b:v', '0', '-f', 'ivf', str(dst)]
    return base, raw, encode


def run(cmd, log, timeout):
    with pathlib.Path(log).open('xb') as f:
        subprocess.run(cmd, stdout=f, stderr=subprocess.STDOUT, check=True, timeout=timeout)


def measure_point(ffmpeg, ffprobe, src, out, *, source_sha, ffmpeg_sha, ffprobe_sha, w, h, frames, fps, gop, threads, arm, crf, timeout=120):
    """Single baseline arm on a validated raw clip, no result on failure."""
    src, out = pathlib.Path(src), pathlib.Path(out)
    need(sha256(ffmpeg) == ffmpeg_sha and sha256(ffprobe) == ffprobe_sha, 'toolchain hash')
    need(sha256(src) == source_sha, 'source hash')
    ivf = out / 'output.ivf'
    base, raw, encode = commands(ffmpeg, src, ivf, w, h, frames, fps, gop, threads, arm, crf)
    need(src.stat().st_size == frames*w*h*3//2, 'input extent')
    out.mkdir(parents=True, exist_ok=False)
    t = time.perf_counter_ns()
    run(encode, out/'encode.log', timeout)
    ns = time.perf_counter_ns()-t
    need(sha256(src) == source_sha, 'source changed during encode')
    meta = json.loads(subprocess.check_output([str(ffprobe), '-v', 'error', '-select_streams', 'v:0', '-count_frames', '-show_entries', 'stream=codec_name,width,height,nb_read_frames', '-of', 'json', str(ivf)], timeout=timeout))['streams']
    need(len(meta) == 1 and meta[0]['codec_name'] == 'av1' and int(meta[0]['nb_read_frames']) == frames and meta[0]['width'] == w and meta[0]['height'] == h, 'output shape/frame count')
    wire = audit_ivf(ivf,w=w,h=h,fps=fps,frames=frames)
    gop_proof = audit_gop(ffprobe, ivf, frames=frames, fps=fps, gop=gop, timeout=timeout)
    decoded = []
    for decoder in ('libdav1d', 'libaom-av1'):
        p = out/(decoder+'.yuv')
        run(base+['-threads', str(threads), '-c:v', decoder, '-i', str(ivf), '-an', '-pix_fmt', 'yuv420p', '-f', 'rawvideo', str(p)], out/(decoder+'.log'), timeout)
        need(p.stat().st_size == src.stat().st_size, 'decoded extent')
        decoded.append((p, sha256(p)))
    need(decoded[0][1] == decoded[1][1], 'dual decoder mismatch')
    for metric in ('psnr', 'ssim'):
        run([str(ffmpeg), '-nostdin', '-hide_banner', '-loglevel', 'info', '-xerror', *raw, '-i', str(src), *raw, '-i', str(decoded[0][0]), '-filter_threads', str(min(threads,4)), '-lavfi', metric, '-f', 'null', '-'], out/(metric+'.log'), timeout)
    psnr = re.findall(r'average:([\d.]+|inf)', (out/'psnr.log').read_text())
    ssim = re.findall(r'All:([\d.]+)', (out/'ssim.log').read_text())
    need(bool(psnr and ssim), 'missing quality metrics')
    q = float(psnr[-1]); s = float(ssim[-1]); need(math.isfinite(s) and 0 <= s <= 1, 'invalid SSIM')
    need((math.isfinite(q) and q >= 0) or q == math.inf, 'invalid PSNR')
    # Infinity is explicit JSON text, not non-standard NaN/Infinity numbers.
    result = dict(arm=arm, crf=crf, width=w, height=h, frames=frames, fps=fps, gop=gop, threads=threads, encode_ns=ns, throughput_fps=frames*1e9/ns, ivf_bytes=wire['ivf_bytes'], payload_bytes=wire['payload_bytes'], container_bytes=wire['container_bytes'], bitrate_bps=wire['payload_bytes']*8*fps/frames, ivf_bitrate_bps=wire['ivf_bytes']*8*fps/frames, packet_count=wire['packet_count'], first_pts=wire['first_pts'], last_pts=wire['last_pts'], psnr_db=q if math.isfinite(q) else 'inf', ssim=s, source_sha256=source_sha, ffmpeg_sha256=ffmpeg_sha, ffprobe_sha256=ffprobe_sha, ivf_sha256=sha256(ivf), dual_decoder_sha256=decoded[0][1], dual_decoder_exact=True, command=encode, **gop_proof)
    for p, _ in decoded:
        p.unlink()
    with (out/'receipt.json').open('x') as f:
        json.dump(result, f, indent=2, allow_nan=False)
    return result
