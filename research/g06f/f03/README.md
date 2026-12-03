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

A result is useful only if the persistent mode lowers full-session wall time for identical exact output. Kernel time alone, launch count alone, or overlapping event intervals are not sufficient evidence.
