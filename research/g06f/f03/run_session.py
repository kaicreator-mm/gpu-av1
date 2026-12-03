#!/usr/bin/env python3
"""Compile and compare one-shot vs persistent CUDA session reuse on an idle V100."""
import argparse
import hashlib
import json
import os
import resource
import signal
import shutil
import struct
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
RESEARCH = HERE.parents[1]
REPO = HERE.parents[2]
sys.path.insert(0, str(RESEARCH / "g06e"))
sys.path.insert(0, str(RESEARCH / "g06b"))
import inverse_scalar
from driver import compile_kernel

SCAN = [0, 1, 32, 64, 33, 2, 3, 34, 65, 96, 128, 97, 66, 35, 4, 5]
IN = 5123
OUT = 9218
MAX_RSS = 2 * 1024 * 1024 * 1024
MAX_GROUP_SECONDS = 120
DEADLINE = None


def remaining(timeout):
    if DEADLINE is None:
        return timeout
    left = DEADLINE - time.monotonic()
    if left <= 0:
        raise TimeoutError('F03 group deadline exceeded')
    return min(timeout, left)


def require_memory_scope():
    # cgroup v2 hard memory cap covers parent and all children, not just
    # sampled per-process RSS. Reject unbounded or swap-enabled scopes.
    lines = Path('/proc/self/cgroup').read_text().splitlines()
    group = next((x[3:] for x in lines if x.startswith('0::')), None)
    if group is None:
        raise RuntimeError('cgroup v2 required')
    root = Path('/sys/fs/cgroup') / group.lstrip('/')
    limit = (root / 'memory.max').read_text().strip()
    swap = (root / 'memory.swap.max').read_text().strip()
    if limit == 'max' or int(limit) > MAX_RSS or swap != '0':
        raise RuntimeError('execute requires dedicated <=2GiB cgroup memory.max and zero swap; use run_bounded.sh')
    return {'cgroup': group, 'memory_max': int(limit), 'memory_swap_max': int(swap)}


def alarm_expired(_signum, _frame):
    raise TimeoutError('F03 group deadline exceeded')



def digest(data):
    return hashlib.sha256(data).hexdigest()


def file_digest(path):
    return digest(Path(path).read_bytes())


def run(command, timeout=120, check=True):
    result = subprocess.run(command, capture_output=True, text=True, timeout=remaining(timeout))
    if check and result.returncode:
        raise RuntimeError("command failed: " + " ".join(map(str, command)) +
                           "\nstdout:\n" + result.stdout[-4000:] +
                           "\nstderr:\n" + result.stderr[-4000:])
    return result


def gpu_snapshot(require_idle=True):
    query = run([
        "nvidia-smi",
        "--query-gpu=name,utilization.gpu,memory.used",
        "--format=csv,noheader,nounits",
    ])
    lines = [line.strip() for line in query.stdout.splitlines() if line.strip()]
    if len(lines) != 1:
        raise RuntimeError('expected exactly one visible GPU from nvidia-smi')
    first = [part.strip() for part in lines[0].split(",")]
    if len(first) != 3:
        raise RuntimeError("unexpected nvidia-smi query output: " + lines[0])
    name, utilization, memory = first[0], int(first[1]), int(first[2])
    if "V100" not in name.upper():
        raise RuntimeError("F03 execution is restricted to the V100 host; detected " + name)
    processes = run([
        "nvidia-smi",
        "--query-compute-apps=pid,process_name,used_memory",
        "--format=csv,noheader,nounits",
    ])
    active = [line.strip() for line in processes.stdout.splitlines() if line.strip()]
    if memory > 512 or active or (require_idle and utilization > 5):
        raise RuntimeError(
            f"GPU not idle; refusing to start. name={name}, util={utilization}%, "
            f"memory={memory}MiB, compute_apps={active}"
        )
    return {"name": name, "utilization_percent": utilization,
            "memory_used_mib": memory, "compute_apps": active}


def make_descriptors(frames, blocks):
    descriptors = []
    flat_input = []
    expected = []
    for frame in range(frames):
        for block in range(blocks):
            plane = block % 3
            size = 64 if plane == 0 else 32
            ordinal = frame * blocks + block
            coeff = [0] * 1024
            for k, position in enumerate(SCAN):
                q = ((frame * 13 + block * 7 + k * 5) % 17) - 8
                if k == 0:
                    q = ((frame + block * 3) % 9) - 4
                coeff[position] = q
            prediction = [
                max(0, min(255, 128 + ((frame * 11 + block * 3 + x + 2 * y) % 31) - 15))
                for y in range(size) for x in range(size)
            ]
            padded_prediction = prediction + [0] * (4096 - len(prediction))
            flat_input.extend([size, 128, ordinal])
            flat_input.extend(coeff)
            flat_input.extend(padded_prediction)

            result = inverse_scalar.inverse({
                "size": size,
                "qindex": 128,
                "ordinal": ordinal,
                "coeff": coeff,
                "prediction": prediction,
            })
            if result.get("status") != "OK":
                raise RuntimeError("independent E01 scalar reference rejected F03 input")
            out = [0] * OUT
            out[0] = ordinal
            out[1] = 0
            out[2:1026] = result["dequant"]
            out[1026:1026 + size * size] = result["residual"]
            out[5122:5122 + size * size] = result["recon"]
            expected.extend(out)
            descriptors.append({
                "size": size,
                "qindex": 128,
                "ordinal": ordinal,
                "coeff": coeff,
                "prediction": prediction,
            })
    input_blob = struct.pack("<" + "i" * len(flat_input), *flat_input)
    expected_blob = struct.pack("<" + "i" * len(expected), *expected)
    return descriptors, input_blob, expected_blob


def find_cuda_include(explicit):
    if explicit:
        path = Path(explicit)
        if (path / "cuda.h").exists():
            return path
        raise RuntimeError("CUDA include path does not contain cuda.h")
    candidates = [
        Path("/usr/local/cuda/include"),
        Path("/usr/local/cuda-12.4/include"),
        Path("/home/cc/gpu-av1-native-driver.xwXamm/cuda_cudart-linux-x86_64-12.4.127-archive/include"),
        Path("/usr/include"),
    ]
    for path in candidates:
        if (path / "cuda.h").exists():
            return path
    result = run(["find", "/home/cc", "-name", "cuda.h", "-print", "-quit"], timeout=30, check=False)
    if result.stdout.strip():
        return Path(result.stdout.strip()).parent
    raise RuntimeError("CUDA driver API header cuda.h not found")


def percentile(values, fraction):
    ordered = sorted(float(value) for value in values)
    if not ordered:
        return 0.0
    position = (len(ordered) - 1) * fraction
    lower = int(position)
    upper = min(lower + 1, len(ordered) - 1)
    weight = position - lower
    return ordered[lower] * (1.0 - weight) + ordered[upper] * weight


def summarize_mode(reports, mode):
    selected = [report for report in reports if report["mode"] == mode]
    frame_fields = (
        "prep_ms", "submit_ms", "wait_ms", "consume_ms",
        "h2d_ms", "zero_ms", "kernel_ms", "d2h_ms",
    )
    def summarize_group(group):
        result = {
            "runs": len(group),
            "session_wall_ms": {
                "p50": percentile([r["session_wall_ms"] for r in group], 0.50),
                "p95": percentile([r["session_wall_ms"] for r in group], 0.95),
            },
            "run_wall_ms": {
                "p50": percentile([r["run_wall_ms"] for r in group], 0.50),
                "p95": percentile([r["run_wall_ms"] for r in group], 0.95),
            },
            "open_ms_total": sum(r["open_ms_total"] for r in group),
            "close_ms_total": sum(r["close_ms_total"] for r in group),
            "launches_total": sum(r["launches"] for r in group),
            "per_frame_ms": {},
        }
        for field in frame_fields:
            values = [m[field] for report in group for m in report["frames_metrics"]]
            result["per_frame_ms"][field] = {
                "p50": percentile(values, 0.50),
                "p95": percentile(values, 0.95),
            }
        return result

    summary = summarize_group(selected)
    summary["by_frame_count"] = {
        str(frame_count): summarize_group([
            report for report in selected if report["frames"] == frame_count
        ])
        for frame_count in sorted({report["frames"] for report in selected})
    }
    return summary


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--work-dir", type=Path, default=Path.home() / "build/gpu-av1-f03")
    parser.add_argument("--cuda-include", default=None)
    parser.add_argument("--frames", nargs="+", type=int, default=[2, 3, 4])
    parser.add_argument("--blocks-per-frame", type=int, default=36)
    parser.add_argument("--repetitions", type=int, default=3)
    parser.add_argument("--max-group-seconds", type=int, default=MAX_GROUP_SECONDS)
    parser.add_argument("--execute", action="store_true",
                        help="actually use the V100; without this flag only compile and prepare inputs")
    args = parser.parse_args()

    if any(frame not in (2, 3, 4) for frame in args.frames):
        parser.error("frames must be selected from 2, 3, 4")
    if not 1 <= args.blocks_per_frame <= 128:
        parser.error("blocks-per-frame must be in 1..128")
    if not 1 <= args.repetitions <= 5:
        parser.error("repetitions must be in 1..5")
    if args.max_group_seconds < 1 or args.max_group_seconds > MAX_GROUP_SECONDS:
        parser.error("group time cap must be 1..120 seconds")

    scope = require_memory_scope() if args.execute else None
    work = args.work_dir.expanduser().resolve()
    work.mkdir(parents=True, exist_ok=True)
    cuda_include = find_cuda_include(args.cuda_include)
    cpp = HERE / "session.cpp"
    kernel = RESEARCH / "g06e" / "inverse.cu"
    cpp_binary = work / "session"
    cubin_path = work / "inverse.cubin"

    compile_start = time.monotonic()
    source = kernel.read_bytes()
    compile_stdout = []
    from contextlib import redirect_stdout
    import io
    capture = io.StringIO()
    with redirect_stdout(capture):
        cubin = compile_kernel(source)
    compile_stdout = capture.getvalue().strip().splitlines()
    cubin_path.write_bytes(cubin)
    nvrtc_receipt = json.loads(compile_stdout[-1]) if compile_stdout else {}
    cpp_command = [
        "g++", "-O3", "-std=c++17", "-Wall", "-Wextra", "-DGPU_AV1_F03_TESTING",
        "-I", str(cuda_include), str(cpp),
        "-Wl,-l:libcuda.so.1", "-o", str(cpp_binary),
    ]
    build_result = run(cpp_command, timeout=120)
    compile_ms = (time.monotonic() - compile_start) * 1000

    source_receipts = {
        "session_cpp_sha256": file_digest(cpp),
        "inverse_cu_sha256": file_digest(kernel),
        "inverse_scalar_sha256": file_digest(RESEARCH / "g06e" / "inverse_scalar.py"),
        "driver_sha256": file_digest(RESEARCH / "g06b" / "driver.py"),
        "cubin_sha256": digest(cubin),
        "session_binary_sha256": file_digest(cpp_binary),
    }
    try:
        head = run(["git", "-C", str(REPO), "rev-parse", "HEAD"], check=False).stdout.strip()
    except Exception:
        head = "unknown"

    if not args.execute:
        print(json.dumps({
            "status": "PREPARED_NOT_EXECUTED",
            "work_dir": str(work),
            "cuda_include": str(cuda_include),
            "nvrtc": nvrtc_receipt,
            "compile_ms": compile_ms,
            "source_head": head,
            "sources": source_receipts,
            "next_step": "rerun with --execute only after confirming the V100 is idle",
        }, sort_keys=True))
        return 0

    global DEADLINE
    group_start = time.monotonic()
    DEADLINE = group_start + args.max_group_seconds
    signal.signal(signal.SIGALRM, alarm_expired)
    signal.setitimer(signal.ITIMER_REAL, args.max_group_seconds)
    reports = []
    for frames in args.frames:
        prepare_start = time.monotonic()
        descriptors, input_blob, expected_blob = make_descriptors(frames, args.blocks_per_frame)
        host_descriptor_and_reference_ms = (time.monotonic() - prepare_start) * 1000
        input_path = work / f"input-{frames}.bin"
        expected_path = work / f"expected-{frames}.bin"
        input_path.write_bytes(input_blob)
        expected_path.write_bytes(expected_blob)
        for repetition in range(args.repetitions):
            for mode in ("oneshot", "persistent"):
                if time.monotonic() - group_start > args.max_group_seconds:
                    raise RuntimeError("bounded F03 comparison group exceeded its time cap")
                # nvidia-smi utilization is a short moving sample. Let the previous
                # frame's sample drain before preflight; memory and process checks
                # remain authoritative both before and after every measured run.
                time.sleep(2)
                before = gpu_snapshot(require_idle=True)
                output_path = work / f"output-{frames}-r{repetition}-{mode}.bin"
                if output_path.exists():
                    raise RuntimeError('refusing stale output; use a fresh work directory')
                started = time.monotonic()
                result = run([
                    str(cpp_binary), str(cubin_path), str(input_path), str(output_path),
                    str(frames), str(args.blocks_per_frame), mode,
                ], timeout=args.max_group_seconds)
                run_wall_ms = (time.monotonic() - started) * 1000
                report = json.loads(result.stdout.strip().splitlines()[-1])
                if report.get("status") != "OK":
                    raise RuntimeError("CUDA session cleanup or execution failed: " + json.dumps(report))
                actual = output_path.read_bytes()
                if actual != expected_blob:
                    raise RuntimeError("CUDA output differs from the independent E01 scalar reference")
                after = gpu_snapshot(require_idle=False)
                rss_kib = resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss
                rss_bytes = rss_kib * 1024
                if rss_bytes > MAX_RSS:
                    raise RuntimeError(f"child process RSS cap exceeded: {rss_bytes}")
                if run_wall_ms > args.max_group_seconds * 1000:
                    raise RuntimeError("single F03 run exceeded bounded time cap")
                reports.append({
                    **report,
                    "repetition": repetition,
                    "run_wall_ms": run_wall_ms,
                    "host_descriptor_and_reference_ms": host_descriptor_and_reference_ms,
                    "host_descriptor_and_reference_per_frame_ms": host_descriptor_and_reference_ms / frames,
                    "input_sha256": digest(input_blob),
                    "expected_sha256": digest(expected_blob),
                    "output_sha256": digest(actual),
                    "rss_peak_bytes": rss_bytes,
                    "gpu_before": before,
                    "gpu_after": after,
                    "exact_cpu_match": True,
                })
    control_prepare_start = time.monotonic()
    _, control_input_blob, control_expected_blob = make_descriptors(2, 1)
    control_prepare_ms = (time.monotonic() - control_prepare_start) * 1000
    control_input_path = work / "input-controls.bin"
    control_expected_path = work / "expected-controls.bin"
    control_output_path = work / "output-controls.bin"
    control_input_path.write_bytes(control_input_blob)
    control_expected_path.write_bytes(control_expected_blob)
    time.sleep(2)
    control_gpu_before = gpu_snapshot(require_idle=True)
    if control_output_path.exists():
        raise RuntimeError('refusing stale control output')
    control_started = time.monotonic()
    control_process = run([
        str(cpp_binary), str(cubin_path), str(control_input_path),
        str(control_output_path), "2", "1", "controls",
    ], timeout=args.max_group_seconds)
    control_wall_ms = (time.monotonic() - control_started) * 1000
    control_report = json.loads(control_process.stdout.strip().splitlines()[-1])
    if control_report.get("status") != "OK" or control_report.get("mode") != "controls":
        raise RuntimeError("F03 lifecycle controls failed: " + json.dumps(control_report))
    control_output = control_output_path.read_bytes()
    if control_output != control_expected_blob[:OUT * 4]:
        raise RuntimeError("F03 lifecycle-control CUDA output differs from E01 scalar reference")
    control_gpu_after = gpu_snapshot(require_idle=False)
    if resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss * 1024 > MAX_RSS:
        raise RuntimeError("control child RSS cap exceeded")
    contract_controls = {
        **control_report,
        "wall_ms": control_wall_ms,
        "host_descriptor_and_reference_ms": control_prepare_ms,
        "input_sha256": digest(control_input_blob),
        "expected_sha256": digest(control_expected_blob[:OUT * 4]),
        "output_sha256": digest(control_output),
        "exact_cpu_match": True,
        "gpu_before": control_gpu_before,
        "gpu_after": control_gpu_after,
    }

    group_wall_ms = (time.monotonic() - group_start) * 1000
    if group_wall_ms > args.max_group_seconds * 1000:
        raise RuntimeError("complete F03 comparison group exceeded 120s")
    result = {
        "schema": "gpu-av1-g06f-f03-session-comparison-v1",
        "status": "PASS_EXACT_OUTPUT",
        "source_head": head,
        "work_dir": str(work),
        "compile_ms": compile_ms,
        "nvrtc": nvrtc_receipt,
        "sources": source_receipts,
        "frames": args.frames,
        "blocks_per_frame": args.blocks_per_frame,
        "repetitions_per_frame_count": args.repetitions,
        "group_wall_ms": group_wall_ms,
        "max_group_seconds": args.max_group_seconds,
        "resource_scope": scope,
        "queue_width": 1,
        "in_flight_limit": 1,
        "stream_count": 1,
        "event_order": ["h2d", "zero", "kernel", "d2h"],
        "backpressure": "reject submit while the previous frame remains in flight",
        "contract_controls": contract_controls,
        "mode_summary": {
            "oneshot": summarize_mode(reports, "oneshot"),
            "persistent": summarize_mode(reports, "persistent"),
        },
        "reports": reports,
    }
    report_path = work / "comparison.json"
    temporary = report_path.with_suffix('.json.tmp')
    temporary.write_text(json.dumps(result, indent=2, sort_keys=True) + '\n', encoding='utf-8')
    remaining(args.max_group_seconds)
    temporary.replace(report_path)
    signal.setitimer(signal.ITIMER_REAL, 0)
    DEADLINE = None
    print(json.dumps({"status": result["status"], "report": str(report_path),
                      "group_wall_ms": group_wall_ms, "runs": len(reports),
                      "report_sha256": file_digest(report_path)}, sort_keys=True))
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as error:
        print(json.dumps({"status": "FAIL", "error": str(error)}), file=sys.stderr)
        raise
