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
