# HW-R3 — high-performance heterogeneous parallel pipeline

Parent Issue #28. Owner direction 2026-12-07. Active execution graph:
[TASK_DAG.json](TASK_DAG.json); [readable view](TASK_DAG.md).
HW-R3 supersedes the HW-R2 execution order, not its valid algorithms,
qualification evidence, or correctness contracts. The complete previous
design and graph are preserved in [history/HW-R2](history/HW-R2/).
All task identifiers are scoped by revision (e.g. HW-R3/A01 differs
from HW-R2/A01). Historical 15/17 scoped completion is not R3 progress.

## 1. Project objective and priorities

Build an actual high-performance heterogeneous parallel AV1 encoding
pipeline: maximize useful CPU multicore/SIMD and GPU concurrency and
end-to-end throughput; minimize inter-device data exchange, unnecessary
synchronization and redundant computation; preserve standard-compatible
reconstruction, quality, determinism within an exact strategy, and bounded
resources. AV1 algorithms and ISA variants serve this objective, rather
than becoming independent coverage targets. Do not maximize device
utilization artificially by speculative discarded work, or move an
operation to GPU solely because GPU support exists.

Initial scope remains portable CPU, AVX2 and V100 SM70; actual 8-bit
4:2:0 native 1080p closed-GOP encoding and FFmpeg native integration.
Other CPU ISA, GPU generations, bit depths, and rare codec tools are
extensions after measured need. Reuse the existing monorepo; avoid
unrelated layout migrations or a generic heterogeneous compute platform.
The Python reference remains valuable for research, exactness and
experiments, but production hot-path execution must be native C++.

## 2. Actual baseline and evidence

Source baseline 0178f97807c311c21c6a73b0b9db162f70d0c597,
tree ac7ac84733b002b9de7709c5d5a9598a31095e58.
Slice54 four-frame native real Q208 optional coarse-error+sse-best
full GPU motion: 42982.996 ms (0.09306 fps), 212365 AC candidates,
56912 total launches (56867 AC launches), 55076 score waves, peak 3
groups, 3980770271 ns planning, 160642968 B H2D and 158059876 B D2H
(79675711 B/frame, approximately 75.98 MiB/frame), 98193848 B
conservative device plus scratch bound. Source: exact archived
research/g06i/results/hw-r2-slice54-coeff/report.json. The average
3.73 AC candidates per AC launch is a granularity indicator, not actual
SM occupancy. Slice53 exclusive host wall attribution was from a separate
instrumented run before C++ coefficient planning, with GPU submit/compact,
coefficient syntax, anchor projection and RD dominant; combined motion
path below 1%. Neither historical timing nor API spans establish actual
overlap or GPU utilization. B01 obtains current controlled reference,
including the existing six-frame CPU/GPU stream and a second real source.

## 3. Architecture and data flow

Application / FFmpeg
  -> native Encoder C ABI (frame in, packet out, lifecycle)
  -> native C++ Codec Core (AV1 semantics, contextual RD and commit)
  -> dependency-ready native Runtime (CPU and CUDA queues, events, budgets)
  -> CPU scalar/AVX2 worker pool AND CUDA SM70 batched operations
  -> shared typed data ownership / frame and candidate arenas.

Python -> separate oracle, replay, diagnostics, tests and experimentation.

The codec describes operation semantics, immutable inputs, exactness
class and real dependencies. Runtime resolves eligible variants by
locality, total completion cost and resource constraints. CPU and GPU
are peer execution resources, not fixed master and subordinate. CPU
does control and contextual decisions and independent numerical tasks
when cost-effective; GPU does parallel numerical work. Multiple
independent tasks may be in flight; actual context-dependent commit
remains deterministic and ordered.

Data flow: input/reference resident buffers -> independent prediction,
projection, transform and distortion batches -> compact candidate cost
summaries -> contextual RD -> selected result/commit -> next reference.
Keep candidate data resident for downstream device consumers. When CPU
requires reconstruction, transfer the needed selected data rather than
all discarded candidate pixels. Contextual rate computation remains
normatively correct; only separate diagnostic/materialization work that
is not required for selection. For intra prediction preserve reconstructed
neighbor dependencies; for inter exploit immutable reference and actual
ready task independence. Speculation is bounded and counted, including
wasted work. No changes to search semantics are hidden as scheduling.

Reuse HW-R2 operation registry, eligibility, ordered commit, frame epochs,
resource poison/retire, portable scalar and AVX2, CUDA inverse/prediction,
integer and fractional search, loop filters and native coefficient
planning. Adapt transport and batch interfaces when necessary; do not
prematurely optimize instruction-level variants before the full pipeline
is qualified.

## 4. Parallel execution contracts

- Native typed input/result IDs, frame/reference/trial epochs, ownership,
  readiness and invalidation; immutable pure numerical results.
- Bounded worker pool, streams and ready queues; backpressure, completion
  events, safe retirement and no early reference publication.
- CPU workers execute independent useful work while GPU is active; where
  dependencies and hardware permit, copy and compute overlap. No
  unconditional synchronization per candidate or per ready task.
- Placement uses measured queue, transfer, launch, compute, wait,
  memory and contention costs; compare actual completion on the critical
  path, not isolated peak FLOPS or additive overlapping intervals.
  Unknown/stale costs use named conservative qualified policy.
- Use exact numerical/decision reference for unchanged search strategy.
  If compact representation changes diagnostic serialization, retain
  canonical replayable equivalence and verify every decision against
  reference plus exact IVF and pixels; no weakening to decoder-only pass.
- Search-policy changes are separate opt-in RD experiments; compare
  matched rate/quality and retain the full-search baseline.

## 5. Acceptance driven by core goal

B01 freezes exact input/build/strategy/decoder pins, actual baseline
repeatability, workload selection, resource budgets, repetitions and
numeric thresholds for throughput improvement, transfer reduction,
launch/wait reduction, CPU scaling and useful overlap **before** candidate
measurements. Record uncertainty and do not retrospectively relax gates.
Aspirational 1 fps initial milestone and 30 fps long-term goal describe
the engineering gap, not a promise or a substitute for qualified gates.

P09 requires same-host actual real-video evidence on at least the pinned
native four/six-frame cases plus independent real content, including
best eligible serialized and CPU-only baselines, independent hardware
timeline evidence for useful overlap, device-object transfer counters,
batch sizes/launches, waits, memory bounds and full correctness. An
execution trace must tie CPU/GPU activity to useful task IDs and codec
consumption, distinguish speculative/discarded work and compute from
copy. Report unavailable hardware counters as unknown; no occupancy or
utilization inference from kernel counts. Separate profiled runs from
uninstrumented timing and do not add overlapping intervals.

P09 physical pass precedes new hotspot ISA work; if gates fail, fix the
actual bottleneck in P02-P08. A01/A02 are measured hotspot work, including
a justified no-change result where no beneficial specialization exists.
Q01 repeats cumulative representative RD/throughput/overlap qualification
after optimization. I01 native FFmpeg integration may proceed when the
native core is available; I02 final product requires Q01 and I01.
Matched-quality SVT-AV1 CPU comparison is external context with exact
version/settings and quality controls, not an internal exact oracle.

## 6. Execution discipline

B01/B02 can run in parallel; P02 and P03 are parallel native workstreams,
P04 and P06 can progress when their own host prerequisites are met.
Host implementation/tests may overlap unavailable GPU time; physical
acceptance is explicit, never inferred from emulation. V100 shared:
check idle before actual use, never interrupt another workload or open
a competing GPU context. aliyun-sg is a temporary build/jump host; all
durable assets, decisions and receipts live in GitHub. No ordinary
independent-review loops: implement, test, measure, fix. Record methods
and limitations with exact source/tree receipts. Do not promote an
unqualified default or claim unsupported profiles. The active graph is
the only execution queue; no separate R2 continuation.
