#!/usr/bin/env python3
"""O03 bounded baseline replay; reference-only until current applicability is qualified."""
import argparse
import fcntl
import hashlib
import json
from pathlib import Path
import socket
import statistics
import subprocess
import tempfile
import time

D = Path('/home/cc/build/hw-r5-m66b-envelope.b6DYtf')
M = Path('/home/cc/build/hw-r5-m61-stream.bRHRae')
B = D / 'build/modules/scheduler/execution/hetero_hardware_envelope_real'
C = Path('/home/cc/build/hw-r4-e02.pevGAw/resident.cubin')
L = C.with_name('pinned-native.so')
MANIFESTS = {'frozen.sha256': '02dc96b4bdd5ba490758247579cca3c510f2a23fd8529528b08090085d65305c',
             'dma-frozen.sha256': '8488551df0cd6f892589d00ef2ca348797f821cf8f6bf3a2115fb99186980055'}
CASES = ('cpu', 'gpu', 'h2d', 'd2h')
ROUNDS = 3


def require(ok, message):
    if not ok:
        raise RuntimeError(message)


def run(args, **kw):
    return subprocess.run(list(map(str, args)), check=True, text=True, capture_output=True, timeout=120, **kw).stdout


def digest(path):
    with path.open('rb') as f:
        return hashlib.file_digest(f, 'sha256').hexdigest()


def parse(case, row):
    require(row.get('exact') is True, 'numeric/byte oracle failed')
    if case in ('cpu', 'gpu'):
        lanes, batch = (4, 8) if case == 'cpu' else (2, 24)
        require((row['device'], row['shape'], row['lanes'], row['batch'], row['pairs'], row['groups'], row['smt']) ==
                (case, 32, lanes, batch, 8, 2048, False), 'compute scope mismatch')
        require(row['batches'] > 0 and row['proofs'] == row['batches'] * (2 if case == 'gpu' else 1), 'proof mismatch')
        require(case != 'gpu' or row['context_destroyed'] is True, 'GPU teardown missing')
        require(type(row['service_ns']) is int and row['service_ns'] > 0, 'invalid service duration')
        return {'route_service_ns': row['service_ns']}
    require((row['direction'], row['copy_bytes'], row['copies_per_block'], row['blocks'], row['measured_bytes']) ==
            (case, 984960, 8, 8, 984960 * 64), 'transfer scope mismatch')
    require(row['context_destroyed'] is True, 'DMA teardown missing')
    event, wall = row['event_ns'], row['wall_ns']
    require(len(event) == len(wall) == 8 and all(type(v) is int and v > 0 for v in event + wall), 'invalid DMA timing')
    # Keep paired windows separately; never infer active-engine duration.
    return {'transfer_event_block_ns': statistics.median(event), 'transfer_host_block_ns': statistics.median(wall)}


def idle():
    # Same bounded idle poll as original M66b; locks are held throughout.
    # No permission to preempt, no change to the required idle predicate.
    for attempt in range(15):
        memory = run(['nvidia-smi', '--query-gpu=memory.used,utilization.gpu', '--format=csv,noheader,nounits']).strip().replace(' ', '')
        apps = run(['nvidia-smi', '--query-compute-apps=pid', '--format=csv,noheader,nounits']).strip()
        if memory == '0,0' and not apps:
            return
        if attempt != 14:
            time.sleep(1)
    raise RuntimeError('GPU_BUSY_OR_COMPUTE_APPS_AFTER_BOUNDED_IDLE')


def swap():
    return '\n'.join(x for x in Path('/proc/vmstat').read_text().splitlines() if x.startswith(('pswpin ', 'pswpout ')))


def replay():
    require(socket.gethostname().split('.')[0] == 'cc', 'V100 host only')
    locks = []
    try:
        for p in ('/home/cc/.cache/v100-shared-lease/lease.lock', '/home/cc/build/gpu-av1-physical.lock'):
            f = open(p, 'a'); locks.append(f); fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
        idle()
        out = Path(tempfile.mkdtemp(prefix='hw-r5-r4-o03-replay.', dir='/home/cc/build'))
        print('EVIDENCE=' + str(out), flush=True)
        for name, expected in MANIFESTS.items():
            require(digest(D / name) == expected, 'manifest identity mismatch: ' + name)
            (out / (name + '.verify')).write_text(run(['sha256sum', '-c', name], cwd=D))
        before = swap(); (out / 'swap-before.txt').write_text(before)
        (out / 'gpu-before.txt').write_text(run(['nvidia-smi', '-q']))
        (out / 'cpu-topology.txt').write_text(run(['lscpu']))
        (out / 'load-before.txt').write_text(Path('/proc/loadavg').read_text())
        records = []
        for region, use in ((420, 'calibration'), (550, 'holdout')):
            for rep in range(ROUNDS):
                order = CASES if (rep + (region == 550)) % 2 == 0 else CASES[::-1]
                for case in order:
                    idle()
                    media = D / f'media/{region}.yuv'
                    if case in ('cpu', 'gpu'):
                        lanes, batch = (4, 8) if case == 'cpu' else (2, 24)
                        cmd = [B, C, L, media, M / f'oracle/{region}-cpu-recreate-', 8, case, lanes, batch, 'physical', 32]
                    else:
                        cmd = [D / 'dma_envelope_real', media, 984960, case]
                    tag = f'{use}-{region}-{rep}-{case}'
                    t = time.monotonic_ns()
                    proc = subprocess.run(list(map(str, cmd)), capture_output=True, timeout=120)
                    invocation_wall_ns = time.monotonic_ns() - t
                    (out / (tag + '.stderr')).write_bytes(proc.stderr)
                    raw = out / (tag + '.json'); raw.write_bytes(proc.stdout)
                    require(proc.returncode == 0, 'failed: ' + tag)
                    records.append({'use': use, 'region': region, 'repeat': rep, 'case': case,
                                    'raw_sha256': digest(raw), 'raw_file': raw.name,
                                    'invocation_wall_ns': invocation_wall_ns,
                                    'metrics': parse(case, json.loads(proc.stdout))})
                    print('PASS ' + tag, flush=True)
        idle()
        after = swap(); (out / 'swap-after.txt').write_text(after)
        require(before == after, 'swap changed')
        (out / 'load-after.txt').write_text(Path('/proc/loadavg').read_text())
        (out / 'gpu-after.txt').write_text(run(['nvidia-smi', '-q']))
        for name, expected in MANIFESTS.items():
            require(digest(D / name) == expected, 'manifest changed')
            run(['sha256sum', '-c', name], cwd=D)
        (out / 'records.json').write_text(json.dumps(records, indent=2) + '\n')
        print('REFERENCE_REPLAY_COMPLETE_NOT_CURRENT_COST_QUALIFICATION', flush=True)
    finally:
        for f in reversed(locks):
            f.close()


def selftest():
    cpu = dict(exact=True, device='cpu', shape=32, lanes=4, batch=8, pairs=8, groups=2048, smt=False, batches=256, proofs=256, service_ns=123)
    dma = dict(exact=True, direction='h2d', copy_bytes=984960, copies_per_block=8, blocks=8,
               measured_bytes=984960 * 64, context_destroyed=True, event_ns=[10] * 8, wall_ns=[20] * 8)
    require(parse('cpu', cpu) == {'route_service_ns': 123}, 'CPU selftest')
    require(parse('h2d', dma) == {'transfer_event_block_ns': 10, 'transfer_host_block_ns': 20}, 'DMA selftest')
    for case, row in [('cpu', dict(cpu, exact=False)), ('cpu', dict(cpu, proofs=1)), ('cpu', dict(cpu, shape=16)),
                      ('h2d', dict(dma, event_ns=[0] * 8)), ('h2d', dict(dma, context_destroyed=False)), ('h2d', dict(dma, copy_bytes=65536))]:
        try:
            parse(case, row)
        except RuntimeError:
            continue
        raise RuntimeError('negative selftest accepted')
    print('PASS 8 parser checks (synthetic; not hardware qualification)')


if __name__ == '__main__':
    p = argparse.ArgumentParser(); p.add_argument('--selftest', action='store_true'); p.add_argument('--replay', action='store_true')
    a = p.parse_args(); require(a.selftest != a.replay, 'choose exactly one mode')
    selftest() if a.selftest else replay()
