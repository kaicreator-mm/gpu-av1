# HW-R3 B01 initial measurement protocol (partial)

Pinned baseline: HW-R2 Slice54 exact code/binaries, native 1080p four
frames Q208 coarse-error+sse-best, full GPU motion, CPU0/OMP1, existing
115s application/2GiB process and 128MiB conservative device limits.
Three sequential uninstrumented repeats, independent dual decoders,
compare complete ledger/IVF/reconstruction and actual counters to
archived reference. Separate optional full-search strategy and six-frame
closed GOP and independent real content references remain necessary.

For candidate timing, use same host/build/profile/input and resources;
measure repeated paired or ABBA runs, with instrumented runs separate.
Measure actual useful CPU work by task and core, GPU activity and copy
timeline correlated with task IDs; separate queue, submission, wait,
compute and transfer; record logical data ownership vs actual H2D/D2H
and scratch bound vs allocated memory. Do not infer device utilization
from CUDA API spans or number of launches. Compare CPU-only, serialized
GPU and mixed pipeline with equal admitted strategy and resource policy.
Freeze numeric thresholds per workload above measured noise before
candidate timing; no retrospective relaxation. Thresholds not yet frozen:
only native four-frame repeatability has been recovered in this batch.

Observed environment after repeat completion: V100-SXM2-16GB driver
580.196.07; 16 logical CPUs, 8 physical cores, 2 threads/core, one socket.
nsys/ncu not in PATH and common install locations absent. Actual activity
trace collection not qualified; investigate supported CUPTI/activity
or equivalent profiler without interfering with active GPU work.
No additional GPU run while occupied.

## Slice 02: activity interval accounting

`activity_metrics.py` implements trace accounting for correlated
monotonic CPU actual run/core, GPU actual kernel, H2D/D2H copy and wait
intervals. It uses interval unions and intersections, never sums
overlapping GPU intervals as elapsed time. Each event is attributed to a
task with a measured consumer disposition; "consumed" means used as an
input to an actual decision or subsequent stage, not necessarily the
winning candidate. Report discarded work/traffic separately, copy bytes
by object and direction, per-core CPU activity and useful CPU/GPU and
copy/compute overlap. Reject duplicate interval IDs, uncorrelated
clocks, unattributed tasks, overlapping execution on one logical core
and submission events presented as execution. Four fixture tests pass.

The producer, trace completeness and clock correlation still need
physical qualification. No timeline data was manufactured. On current
probe V100 has 11769 MiB in use, 31% GPU utilization, another compute
process; no new GPU context. No nsys or libcupti in the checked PATH,
ldconfig cache or common paths. This does not establish that the tools
cannot be installed; investigate a pinned supported profiler deployment
without interfering with the occupied device. B01 thresholds remain
unfrozen; other workload baselines remain pending.

## Slice 03 environment

The V100 SSH probe failed during banner exchange. Current availability
is unknown; no GPU context was opened and no new physical trace or
baseline run occurred. Continue independent P01 native work after B02
host gate. B01 still needs supported physical activity producer,
remaining workload baselines and numeric threshold freeze before any
candidate timing. No threshold is inferred from the host ABI tests.

## Slice04 six-frame repeat attempt

V100 reachable and initially idle (0 MiB/0%, no compute processes).
Started the exact native six-frame closed-GOP stream profile with
full GPU motion, coarse-error+sse-best, CPU0/OMP1 and prior build
pins, source 85f9607d03d4613bc47653fe3d136fab0e1f7ab7. This stream
producer does not enable the separate C++ coefficient extension.
First GOP completed (3/6 frames); second GOP hit the existing 115s
application deadline. Service exited nonzero, elapsed 115.785s,
CPU time 113.583s, peak process memory 197M, no complete publication.
Stopped the remaining repetitions; did not relax deadline or treat
partial output as a valid baseline. Follow-up GPU 0 MiB/0%, load
average 14.16/10.16/7.60 on 16 logical CPUs. Host load is a possible
confounder, not a proven cause; collect per-core timing and frequency
and investigate before rerunning. Existing four-frame repeatability
remains valid only for its own measured conditions. No new physical
performance acceptance.
Nsight Systems is not installed; apt-cache reports available candidate
2023.4.4.54~12.4.1-8 from Ubuntu resolute/multiverse. This is discovery
only, not a verified compatible profiler. Plan a pinned isolated
package/profiler deployment and trace adapter calibration; no system
installation or GPU instrumentation on other workloads. B01 still
open; other baselines and numerical thresholds not frozen.

## Slice05 environment and native implementation priority

Initial probe V100 0 MiB/0%, no compute apps, host load averages
3.20/10.31/9.44. End probe V100 0 MiB/0%, no compute apps, host load
14.27/13.51/11.46, 26 runnable tasks reported. Given Slice04 native6
deadline failure and unqualified host conditions, this slice prioritized
P02/P03 host implementation rather than starting another uncontrolled
baseline. No GPU encoding, new physical activity trace or qualified
GPU result. Do not attribute the previous failure to load without
per-core measurements. Jump-host execution environment has two logical
CPUs on one physical core. Four-worker admission rejected before
running; two-worker runtime differential validates concurrency only,
not multicore scaling. Nsight installation/clock calibration and
remaining B01 workload baselines/thresholds still pending.

## Slice06 recovery of the native six-frame baseline

Initial V100 probe: idle 0 MiB/0%, no compute apps, host load
0.18/5.28/8.82; immediate second probe load0.12/4.86/8.59.
Retried one native six-frame 3+3 GOP full GPU motion fixed optional
strategy without the C++ coefficient extension, exact original
115s application and 120s service bounds. Source
85f9607d03d4613bc47653fe3d136fab0e1f7ab7, same build, input and
flags as Slice53 physical stream (source differs; exact results
and device counts checked). Both GOPs published with fresh dual
decoder, 69499.713111ms stream wall, service71.010s,
CPU68.868s, memory235.8M. GOP AC144237/144521, launches39231/39251,
H2D111311688/111457312B, D2H108394572/108911516B,
conservative device+scratch bound98193848B each, retired.
Both GOP ledger/IVF/recon, whole output, quality/rate and counters
match archived Slice53; also whole IVF/recon match Slice50 CPU.
Post-run GPU idle, host load0.71/3.56/7.69. Lower load accompanies
successful recovery, not causal proof of Slice04 timeout.
Only one fresh complete six-frame reference, not three repetitions
or a candidate speed result. Full-search/second content, further
repeats, physical calibrated activity trace and numerical thresholds
remain pending. Preserve failed and successful receipts together.

## Slice07: second valid six-frame repetition, shared-device contention

GPU initially idle, 0 MiB/0%, no compute apps; load0.12/0.44/3.41.
Two serial six-frame reference repetitions requested with the same
pinned source/build/input/flags and original115s application/120s
service bounds. First published exact two GOPs and whole stream,
fresh dual decoders, wall68999.604640ms (service70.509s, CPU68.375s,
peak252.6M); both GOP ledgers/IVF/recon, quality/rate and actual
device counters match Slice06. Two valid fresh runs: 69499.713111
and68999.604640ms, range0.500108s, relative range/median0.7222%.
Not yet a full three-repeat baseline. Second completed both GOP
progress messages but final shared-device guard rejected publication
because another process held11778MiB, GPU memory11781MiB, utilization85%.
Service91.879s, CPU89.734s, peak198.2M, exit1. No complete receipt,
no timing point, no retry or interference with other workload. This
is a shared-resource ownership/measurement issue, not a codec
correctness verdict. Later probe10929MiB/44% GPU with compute app.
A start idle check alone cannot prevent a competing job starting
mid-run; shared experiment reservation/coordination is desirable
where all producers honor it, without stopping unrelated jobs.
B01 physical trace, remaining valid repeat, other baseline workloads
and threshold freeze remain open.

## Slice08: native6 three valid repetitions

Third fresh valid reference completed under unchanged115s/120s bounds;
initial GPU idle and load0.22/0.25/0.55. Native6 wall69347.745028ms,
service71.223s, CPU69.032s, peak233.8M. Both GOP ledgers, physical
hardware marks, exact counters, whole IVF/recon, dual decoder and
quality/rate match Slice06/07. GPU idle after run, load0.90/0.48/0.59.
Three valid wall values69499.713111/68999.604640/69347.745028ms,
median69347.745028ms, relative range0.72116%. Exclude Slice04 timeout
and Slice07 final shared-device guard failure. This completes the
three-repeat subset for this fixed native6 reference, not B01 as a
whole: other workloads, physical activity trace and gate freeze pending.
Archive comparator initially referenced a nonexistent top-level
physical_cuda field; corrected to actual per-GOP hardware_profile.physical
and repeated all three comparisons. No new performance candidate on GPU.
