# G06-F F03 — persistent codec-owned CUDA session

This is the first bounded F03 experiment. It compares the same accepted E01 inverse-kernel work under:

- oneshot: create a CUDA context, load the module, allocate buffers, execute one frame, synchronize and destroy the session for every frame.
- persistent: create one context/module/stream/event set and one pair of pinned/device buffers, reuse them for all frames, then drain and destroy once.

It intentionally uses one stream and one in-flight frame. The next step is not a generic scheduler: only if persistent reuse still leaves a material measured queue/idle gap should a bounded merge/ready queue be admitted.

## Safety and evidence

- Requires an idle V100; the runner refuses non-V100 devices, utilization above 5%, memory use above 512 MiB, or any active compute process.
- Never resets the GPU or terminates another process.
- Uses the accepted E01 inverse_blocks kernel and checks every output byte against inverse_scalar.py.
- Reuses the same CUBIN and same 36-block workload for one-shot and persistent runs.
- Uses pinned host memory, one physical CUDA context per session, explicit completion tickets and generation checks.
- A failed synchronization never frees DMA-visible pinned buffers. Context destruction is attempted; failed teardown is marked quarantined.
- Device and scratch estimate <=128 MiB, pinned host <=128 MiB, process RSS <=2 GiB, comparison group <=120 seconds.
- Reports cold open, per-frame host submit/wait, H2D, output zeroing, kernel, D2H, close and full-session wall time.
- No double-buffer, multi-context, S2 all-ready or wavefront implementation is added in this slice.

## Run

On the V100 host, from the repository checkout:

    python3 research/g06f/f03/run_session.py

This compiles the CUBIN and C++ session binary, but does not execute GPU work.

Only after checking that the V100 is idle, explicitly run:

    python3 research/g06f/f03/run_session.py --execute

The default group compares 2, 3 and 4 frames, with 36 transform blocks per frame, in both modes. Outputs and the JSON receipt are stored under ~/build/gpu-av1-f03, not /tmp.


## First V100 developer result

The 18-run V100 comparison and lifecycle controls are preserved at `results/v100-comparison.json` (receipt SHA256 `714a4bcc5d6a2bcc102376649ecd4b66954061eb4a69caab70ccfef5e96ef2f3`). Exact source HEAD: `96f33827b61b29f05ce91bff5dd24f8e7b3939bd`; 36 blocks/frame; 3 repetitions for each of 2/3/4 frames; identical CPU-reference inputs for both modes.

| Frames | One-shot session p50 / p95 | Persistent session p50 / p95 | p50 reduction |
|---:|---:|---:|---:|
| 2 | 136.22 / 137.33 ms | 74.20 / 75.23 ms | 45.5% |
| 3 | 191.89 / 194.15 ms | 72.78 / 77.42 ms | 62.1% |
| 4 | 255.48 / 257.87 ms | 75.25 / 78.60 ms | 70.5% |

All 18 runs passed exact CPU scalar output comparison. Both modes used 27 kernel launches per mode over the complete matrix. Median kernel time remained about 0.179 ms/frame in both modes; the measured gain is session reuse (context/module/buffer setup and teardown), not a faster inverse kernel. Peak observed process RSS was below 320 MiB; device allocation was 2,065,104 bytes, pinned host allocation 2,065,104 bytes and conservative scratch estimate 1,189,008 bytes. Cleanup errors and quarantine flags were zero/false. The V100 returned to 0 MiB used and 0% utilization after the run.

The same receipt records 15 successful targeted lifecycle controls: zero/upper block bounds, partial initialization failure, stale generation, out-of-order/duplicate submission, empty/truncated descriptors, in-flight backpressure, stale completion, delayed completion, idempotent close, and cancel/close-drain behavior. Cancellation is deliberately drain-before-release rather than unsafe asynchronous kernel abort. Driver-level injected teardown failure was not forced; the fail-closed quarantine branch remains code-reviewed but not fault-injection tested.

This is a small E01 kernel-session microbenchmark, not end-to-end AV1 encoder throughput. The results do not show a material reason to add a width-2/4 ready queue yet: persistent one-stream reuse already removes the dominant repeated session setup cost, while per-frame kernel/H2D/D2H timings remain essentially unchanged. Keep the single in-flight bound until a larger representative codec workload demonstrates a remaining queue/idle gap.

A result is useful only if the persistent mode lowers full-session wall time for identical exact output. Kernel time alone, launch count alone, or overlapping event intervals are not sufficient evidence.
