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
