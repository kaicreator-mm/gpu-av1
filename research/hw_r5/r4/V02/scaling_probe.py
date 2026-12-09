#!/usr/bin/env python3
"""Bounded repeated-pair V100 scaling diagnostic; never a production qualification."""
import argparse
import fcntl
import hashlib
import json
from pathlib import Path
import shutil
import socket
import statistics
import subprocess
import time
from contextlib import ExitStack

EXTS = ('ivf', 'yuv', 'ledger', 'proposals', 'tile', 'key.ledger', 'key.proposals', 'key.tile')
MIB = 1024 * 1024


def require(ok, reason):
    if not ok:
        raise RuntimeError(reason)


def digest(path):
    with path.open('rb') as f:
        return hashlib.file_digest(f, 'sha256').hexdigest()


def plan(stage, workers):
    if stage == 'scale':
        # Matched work, identical shared-loader policy; SMT only above 8 cores.
        return [(n, 100, 2, n, 1, int(n > 8)) for n in (4, 8, 15, 16)]
    require(workers in (4, 8, 15, 16), 'tune worker scope')
    # One-factor changes from the default, not a Cartesian search.
    return [(workers, wait, depth, jobs, 1, int(workers > 8))
            for wait, depth, jobs in ((100, 2, workers), (0, 2, workers),
                                       (250, 2, workers), (100, 1, workers),
                                       (100, 4, workers), (100, 2, workers // 2))]


def pair_hashes(root, i):
    return {e: digest(root / (f'g{i}-{e}' if e.startswith('key.') else f'g{i}.{e}')) for e in EXTS}


def verify_group(root, count, reference):
    names = {f'g{i}-{e}' if e.startswith('key.') else f'g{i}.{e}' for i in range(count) for e in EXTS}
    require(root.is_dir() and root.name.endswith('.complete'), 'unpublished group')
    require({p.name for p in root.iterdir()} == names, 'group extent')
    for i in range(count):
        require(pair_hashes(root, i) == reference, f'GOP {i} differs from reference')


def receipt(log, cfg, count):
    def row(prefix, length):
        rows = [line.split()[1:] for line in log.splitlines() if line.startswith(prefix + ' ')]
        require(len(rows) == 1 and len(rows[0]) == length, f'{prefix} extent')
        return [int(x) for x in rows[0]]
    n, wait, depth, jobs, share, smt = cfg
    g = row('GROUP', 4)
    r = row('GROUP_RECEIPT', 4)
    t = row('GROUP_TUNING', 11)
    e = row('EVENT_FUSED_RECEIPT', 10)
    timing = row('EVENT_TIMING_RECEIPT', 12)
    require(g[:3] == [n, 1, n] and g[3] > 0, 'group capacity')
    require(r[:2] == [count, count] and 1 <= r[2] <= n and r[3] == 0, 'group terminal')
    require(t[:4] == [count, n, n, share] and t[5:9] == [wait, depth, jobs, smt], 'tuning identity')
    require(t[9:] == [8, 16] and t[4] >= 0, 'host topology')
    require(0 < e[1] <= e[0] and 0 <= e[2] <= e[1] and 1 <= e[3] <= depth and 1 <= e[4] <= jobs, 'event bounds')
    require(e[0] == e[8] and e[9] == 0 and e[5] > 0 and e[6] > 0, 'event terminal')
    require(all(x >= 0 for x in timing) and sum(timing[8:11]) == e[1] == timing[11], 'timing group accounting')
    require(timing[5] == timing[6] + timing[11] and 1 <= timing[7] <= n, 'timing poll accounting')
    require(timing[4] <= timing[0] + timing[1], 'timing queue accounting')
    return dict(wall_ns=g[3], fps=2e9 * count / g[3], requests=e[0], groups=e[1], merged=e[2],
                peak_inflight=e[3], peak_jobs=e[4], launches=e[6], descriptor_bytes=e[7],
                collect_ns_per_group=timing[0]/e[1], slot_wait_ns_per_group=timing[1]/e[1],
                submit_ns_per_group=timing[2]/e[1], proof_wait_ns_per_group=timing[3]/e[1],
                max_queue_ns=timing[4], poll_calls=timing[5], pending_polls=timing[6],
                peak_outstanding=timing[7], sealed_full=timing[8], sealed_pressure=timing[9], sealed_deadline=timing[10])


def snapshot():
    vm = dict(line.split() for line in Path('/proc/vmstat').read_text().splitlines())
    mem = next(int(line.split()[1]) * 1024 for line in Path('/proc/meminfo').read_text().splitlines() if line.startswith('MemAvailable:'))
    psi = float(Path('/proc/pressure/cpu').read_text().splitlines()[0].split()[1].split('=')[1])
    return dict(swap=[int(vm['pswpin']), int(vm['pswpout'])], available=mem, cpu_psi10=psi)


def quiet(s):
    require(s['available'] >= 13 * 1024 * MIB and s['cpu_psi10'] <= 10, 'host pressure')


def swap_observation(before, after, allow_in=False):
    delta = [b - a for a, b in zip(before['swap'], after['swap'])]
    require(delta[0] >= 0 and delta[1] == 0 and (allow_in or delta[0] == 0), 'swap activity outside diagnostic scope')
    return delta


def regression_status(rc, log, allow_in=False, dma_witness=None):
    if rc == 0:
        return 'PASS'
    import re
    failures = re.findall(r'^\s*\d+/\d+ Test #\d+:\s+(\S+) [^\n]*\*\*\*Failed[^\n]*\n(.*?)(?=\n\s*Start \d+:|\n\s*\d+% tests passed)', log, re.M | re.S)
    count = re.search(r'(\d+) tests? failed out of \d+', log)
    require(allow_in and rc == 8 and count and len(failures) == int(count[1]) and failures, 'non-waived CTest failure')
    for name, block in failures:
        reason = block.strip().splitlines()[-1:]
        if reason == ['swap quiet']:
            continue
        require(reason == ['actual DMA counts'] and name in ('hetero_device_plan_host', 'hetero_device_rolling_host')
                and dma_witness is not None, 'non-waived CTest failure')
        dma_witness(name)
    return 'HOLD_SWAP_IN_DIAGNOSTIC_ONLY'


def separated_dma_witness(a, build, name, out):
    # Independent temporary test executable: preserve the exact source tree,
    # all count/oracle checks, and report swap separately. Never count as CTest PASS.
    import shlex
    source = a.repo / 'native/tests/scheduler/heterogeneous/device_plan_real.cpp'
    require(subprocess.check_output(['git', 'hash-object', str(source)], text=True).strip()
            == '908f8c6a680883a7a08434b727144c2838936600', 'DMA witness source identity')
    catalog = json.loads(subprocess.check_output(['ctest', '--test-dir', str(build), '--show-only=json-v1'], text=True))
    matches = [t['command'] for t in catalog['tests'] if t['name'] == name]
    require(len(matches) == 1, 'DMA test command scope')
    cmd = matches[0]
    base = Path(cmd[0]).parent
    meta = base / 'CMakeFiles/hetero_device_plan_real.dir'
    original = source.read_text()
    old = 'need(s.h2d==backend.h2d&&s.d2h==backend.d2h&&swap_quiet(before,discover_host(2)),"actual DMA counts");'
    require(original.count(old) == 1 and original.count('\\\"swap_quiet\\\":true') == 1, 'DMA assertion identity')
    replacement = 'need(s.h2d==backend.h2d&&s.d2h==backend.d2h,"actual DMA counts"); const bool observed_swap_quiet=swap_quiet(before,discover_host(2));'
    modified = original.replace(old, replacement).replace('\\\"swap_quiet\\\":true', '\\\"swap_quiet\\\":"<<(observed_swap_quiet?"true":"false")<<"')
    witness = out / ('dma-' + name)
    witness.mkdir(parents=True)
    cpp = witness / 'witness.cpp'
    cpp.write_text(modified)
    flags = dict(line.split(' = ', 1) for line in (meta / 'flags.make').read_text().splitlines() if ' = ' in line)
    obj = witness / 'witness.o'
    exe = witness / 'witness'
    with (witness / 'build.log').open('w') as log:
        subprocess.run(['/usr/bin/c++', *shlex.split(flags.get('CXX_DEFINES', '')), *shlex.split(flags['CXX_INCLUDES']),
                        *shlex.split(flags['CXX_FLAGS']), '-c', str(cpp), '-o', str(obj)],
                       cwd=base, stdout=log, stderr=subprocess.STDOUT, check=True, timeout=60)
        link = shlex.split((meta / 'link.txt').read_text())
        objects = [i for i, v in enumerate(link) if v.endswith('/device_plan_real.cpp.o')]
        require(len(objects) == 1 and '-o' in link, 'DMA link scope')
        link[objects[0]] = str(obj)
        link[link.index('-o') + 1] = str(exe)
        link = [v for v in link if not v.startswith('-Wl,--dependency-file=')]
        subprocess.run(link, cwd=base, stdout=log, stderr=subprocess.STDOUT, check=True, timeout=60)
    with (witness / 'result.json').open('w') as log:
        subprocess.run(['taskset', '-c', '0-7', str(exe), *cmd[1:]], stdout=log, stderr=subprocess.STDOUT, check=True, timeout=30)
    result = json.loads((witness / 'result.json').read_text())
    require(result['exact'] is True and result['terminal_credits_zero'] is True and result['h2d'] == result['d2h'] == 0,
            'DMA independent witness')
    return result


def clean_gpu():
    apps = subprocess.check_output(['nvidia-smi', '--query-compute-apps=pid', '--format=csv,noheader,nounits'], text=True)
    require(not apps.strip(), 'GPU compute apps present')


def write_json(path, obj):
    path.write_text(json.dumps(obj, indent=2) + '\n')


def run(a):
    require(socket.gethostname().split('.')[0] == 'cc', 'V100 host only')
    require(16 <= a.count <= 32 and 1 <= a.repeats <= 3, 'bounded experiment')
    require(not a.out.exists() and a.out.parent.is_dir(), 'new evidence directory')
    require(a.source.stat().st_size == 6220800, 'qualified HD pair extent')
    require(digest(a.source) == a.source_sha and digest(a.binary) == a.binary_sha and digest(a.cubin) == a.cubin_sha and digest(a.algorithm) == a.algorithm_sha, 'input/binary identity')
    require(shutil.disk_usage(a.out.parent).free >= 20 * 1024 * MIB, 'disk headroom')
    with ExitStack() as stack:
        for p in (Path('/home/cc/.cache/v100-shared-lease/lease.lock'), Path('/home/cc/build/gpu-av1-physical.lock')):
            f = stack.enter_context(p.open('a')); fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
        require(subprocess.check_output(['git', '-C', str(a.repo), 'rev-parse', subprocess.check_output(['git', '-C', str(a.repo), 'write-tree'], text=True).strip() + ':native'], text=True).strip() == a.native, 'native tree identity')
        require(not subprocess.check_output(['git', '-C', str(a.repo), 'diff', '--name-only', '--', 'native'], text=True).strip(), 'native worktree dirty')
        clean_gpu(); before = snapshot(); quiet(before); time.sleep(8); after = snapshot(); quiet(after)
        preflight_swap = swap_observation(before, after, a.allow_swap_in)
        a.out.mkdir()
        regressions = []
        for label, build in (('owned', a.owned), ('integrated', a.integrated)):
            with (a.out / f'ctest-{label}.log').open('w') as log:
                result = subprocess.run(['taskset', '-c', '0-7', 'ctest', '--test-dir', str(build), '--output-on-failure'], stdout=log, stderr=subprocess.STDOUT, check=False, timeout=90)
            regressions.append(dict(build=label, rc=result.returncode, status=regression_status(result.returncode, (a.out / f'ctest-{label}.log').read_text(), a.allow_swap_in, lambda name: separated_dma_witness(a, build, name, a.out / label))))
        regression_end = snapshot(); quiet(regression_end)
        regression_swap = swap_observation(after, regression_end, a.allow_swap_in)
        require(not any(r['rc'] for r in regressions) or regression_swap[0] > 0, 'swap-only failure lacks observed page-in')
        ref = pair_hashes(a.reference, 0)
        historical = json.loads(a.reference_receipt.read_text())
        require(historical.get('dual_decoder_exact') is True and historical['hashes'][0] == ref, 'reference receipt mismatch')
        configs = plan(a.stage, a.workers)
        write_json(a.out / 'plan.json', dict(scope='repeated qualified pair', native=a.native, gops=a.count, configs=configs, reference=ref, repeats=a.repeats, allow_swap_in=a.allow_swap_in, preflight_swap=preflight_swap, regression_swap=regression_swap, regressions=regressions))
        rows = []
        for rep in range(a.repeats):
            for cfg in configs[rep % len(configs):] + configs[:rep % len(configs)]:
                require(shutil.disk_usage(a.out).free >= 20 * 1024 * MIB, 'disk headroom')
                s = snapshot(); quiet(s); clean_gpu()
                prefix = a.out / ('r' + str(rep) + '-' + '-'.join(map(str, cfg)))
                cmd = [str(a.binary), '--event-gops', str(cfg[0]), str(a.algorithm), str(a.source), '1920', '1080', str(prefix), str(a.cubin), str(a.count), *map(str, cfg[1:]), str(int(a.allow_swap_in))]
                with prefix.with_suffix('.log').open('w') as log, prefix.with_suffix('.err').open('w') as err:
                    subprocess.run(cmd, stdout=log, stderr=err, check=True, timeout=120)
                end = snapshot(); clean_gpu(); quiet(end)
                delta = swap_observation(s, end, a.allow_swap_in)
                verify_group(Path(str(prefix) + '.complete'), a.count, ref)
                text = prefix.with_suffix('.log').read_text()
                gops = [json.loads(line) for line in text.splitlines() if line.startswith('{')]
                require(len(gops) == a.count and all(g['swap_in_diagnostic'] == a.allow_swap_in and g['swap_out_delta'] == 0 and g['swap_in_delta'] >= 0 for g in gops), 'per-GOP swap receipt')
                rows.append(dict(config=cfg, repetition=rep, before=s, after=end, swap_delta=delta, gops_with_page_in=sum(g['swap_in_delta'] > 0 for g in gops), **receipt(text, cfg, a.count)))
                write_json(a.out / 'observations.json', rows)
                if len(rows) == 1:
                    from segment_ivf import assemble_and_publish
                    assemble_and_publish(Path(str(prefix) + '.complete'), a.out / 'ordered-witness', a.count, 1920, 1080)
        metrics = ('fps', 'launches', 'collect_ns_per_group', 'slot_wait_ns_per_group', 'submit_ns_per_group',
                   'proof_wait_ns_per_group', 'max_queue_ns', 'pending_polls', 'peak_outstanding')
        summary = [dict(config=c, **{'median_' + k: statistics.median(r[k] for r in rows if r['config'] == c)
                                    for k in metrics}) for c in configs]
        write_json(a.out / 'summary.json', summary)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    for name in ('repo', 'owned', 'integrated', 'binary', 'algorithm', 'source', 'cubin', 'reference', 'reference-receipt', 'out'):
        p.add_argument('--' + name, type=Path, required=True)
    for name in ('native', 'source-sha', 'binary-sha', 'cubin-sha', 'algorithm-sha'):
        p.add_argument('--' + name, required=True)
    p.add_argument('--stage', choices=('scale', 'tune'), default='scale')
    p.add_argument('--workers', type=int, default=4)
    p.add_argument('--count', type=int, default=32)
    p.add_argument('--repeats', type=int, default=2)
    p.add_argument('--allow-swap-in', action='store_true', help='owner-authorized diagnostic only; record page-ins, reject page-outs and non-swap test failures')
    run(p.parse_args())


if __name__ == '__main__':
    main()
