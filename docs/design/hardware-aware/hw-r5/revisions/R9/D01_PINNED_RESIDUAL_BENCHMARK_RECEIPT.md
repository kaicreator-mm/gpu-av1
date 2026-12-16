# D01 — pinned physical residual comparison entry

Status: benchmark entry prepared, preflight and actual resource-busy rejection verified. Physical performance remains OPEN. No new algorithm, GPU dispatch, encode, or node closure.

## Attempts and evidence
- job_01M9YT96CF00K6C8V2AYVST5J4: V100 foreign PID292716 13472MiB, total13475MiB/free2670MiB, utilization47%, pswpin0/pswpout2265. Counters are the present host snapshot, not compared across possible host restarts. Three-mode PTX SHA256 a2fb7f7063d04692a72a448fd7419ed4e2b531edfdec58b24410e09ef82558d7 and existing executables/panel files available. Do not interrupt foreign job.
- Implemented benchmark_residual_r9.py and benchmark_residual_r9_v100.json beside native launcher. Reuse existing nonblocking shared/project leases, clean environment and pinned PTX verification. Manifest pins 13 files including native executable, DSO, replay executable, ME/residual PTX, two existing 180-frame nonholdout YUV windows and their exact native IVF references, four captured transform/quantization files. Historical YUV and IVF hashes match D01_LONG_READY_WINDOW_RECEIPT.md. Preflight hashes and validates extents before GPU admission. No encoder/replay starts or output directory created on busy admission; strict exit42, no fallback counted as physical evidence.
- Prepared bounded comparison: same 120 exact-joined captured chains (43488 coefficients) across three modes and two repetitions, 12 replay invocations; six actual native shadow encodes before replacement; sixteen repeated paired native/three-mode replacement encodes across BBB P10/Misty P8 at 180 frames,1080p30 CRF36 lp2. Second repetition reverses arm order; not a randomized statistical study. Physical cap2048, ME seam disabled. Verify positive physical selections, expected mode, shadow checked count, exact native IVF SHA, terminal backing/failed counters, no compute apps between arms. Replay records owner service, wall time, exact coverage and transfer bytes; live records wall time and actual task counts, median paired throughput ratios exclude shadow. Live selected tasks may differ; do not infer same-task kernel speed from live wall ratio. Individual child timeout30s; both leases held for admitted suite. Results written incrementally and incomplete failures marked, no hidden retry. No formal #188 runs or holdout.
- job_01M9YTB14X00B59SD56CXK9988: Python syntax compile, pinned preflight 13/13, actual benchmark start returned LEASE_BUSY/42 and no output directory (verified). Foreign PID292716 unchanged13472MiB; pswpin0/pswpout2265 unchanged. CPU nice10/taskset0-1, relay transfer only. No physical suite arm, result parser positive arm or throughput calculation executed; they remain to be validated on admitted run. Prior 75/75 host CTest inherited, no new C++ source or regression required for this script-only change.
- Source benchmark_residual_r9.py SHA256 f57f5648a9f005a3ef0542d1c3785df59f75fc12ef05e88f789e2daa04858c25 commit 47bd9b5e5929d5a1bd224b33f5f2dfc8e53040f5; manifest SHA256 ef76294d7ef3fb4dfad331d92eb674c7c370e1bb1f210a97893f54b2d7c49b31 commit a5f65d38b428b0aafe35c86fca97ed4e4d3e0dcb.

## Execute on the V100 host when idle
From /home/cc/build/r9-full.ZNRBFb:
```sh
p=native/modules/codec-av1/svt_port
nice -n 10 taskset -c 0-7 python3 "$p/benchmark_residual_r9.py" \
  --manifest "$p/benchmark_residual_r9_v100.json" \
  --output "/home/cc/build/r9-residual-physical-$(date +%s)"
```
Output results.json (per-arm logs and measurements), summary.json only after full diagnostic completion. This is a bounded diagnostic, not formal quality qualification or evidence of improved performance. Reuse current manifest and regenerate only if an intended binary/input identity changes.

## Experience
Separate actual physical admission from operational CPU fallback. Pin inputs and executable identities, reject zero physical consumption, keep same-input replay distinct from concurrency-dependent live task selection, and exclude shadow timings. Existing residual correctness, fault and dual-decoder evidence retained. Stop accumulating new kernel variants while awaiting physical evidence. DAG remains3/13; no formal closure, adoption or release.
