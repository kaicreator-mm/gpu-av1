# HW-R4 — native continuous heterogeneous AV1 pipeline

Parent Issue #28. Owner direction 2026-12-07: concentrate investment in
native control, global scheduling, data residency and continuous parallel
execution, not incremental patches to the former reference implementation.
The only active execution graph is [TASK_DAG.json](TASK_DAG.json).
[Readable graph](TASK_DAG.md). HW-R3 is frozen unchanged at
[history/HW-R3](history/HW-R3/), including its Slice11 progress.
Earlier history and all valid receipts remain intact. No R3 task
completion is inferred from an R4 migration; only the two explicitly
inherited scoped prerequisites are accepted.

## Objective and evidence

Deliver a native C++20 encoder that performs actual useful heterogeneous
work on CPU scalar/AVX2, CPU physical cores, CUDA SM70 and DMA under one
dependency/ownership system. End-to-end throughput, latency, transfer
volume, useful work, quality and bounded resources are the objective.
High GPU duty fraction, occupancy, launch counts or a local kernel speed
alone are not acceptance. No GPU-only mandate or synthetic busy work.

Baseline: HW-R2 Slice54, 1920x1080 Q208 four-frame coarse-error+sse-best
closed GOP, 42.982996471s, 0.09306 fps, 212365 AC, 56912 launches,
160642968B H2D + 158059876B D2H = 318702844B.
HW-R3 Slice10 synchronous wide batches: grid63 vs6, 39146 launches,
same candidates, unchanged reconstruction, 160921528B H2D +
158059876B D2H; unpaired wall46.068065730s. Trace kernel union2.544s
vs3.681s, kernel/copy overlap7456ns vs0ns, activity fraction5.88%
vs8.30%, not occupancy. Slice11 actual two-slot async: same counts
and bytes, wall42.312283302s, exact output and dual decoders. No paired
speed or physical async overlap qualification. Window drains before RD.
Three valid native6 historical repeats have median69.348s.
The production encoder session does not yet exist, native executor
is owner-synchronous per window, CUDA wide/async path uses Python.
These are reusable mechanisms and diagnostic evidence, not a
high-performance native pipeline or completed R4 integration.

## Scope and architecture

Initial scope: existing monorepo, bounded exact current Q208
8-bit YUV420 640x384 development and native1080p closed GOP reference
(including 1088 padding and key/P frames), current strategy and
explicit feature envelope, actual libavcodec native integration.
Do not silently drop supported normative behavior. Keep the existing
full-search reference and separate optional changed search RD
qualification. Broader Q points and representative content at Q02,
with any required profile extension explicitly qualified. Other ISA,
devices, bit depths and uncommon tools are not core implementation
priorities.

Application/FFmpeg -> native encoder Session (C ABI frame submit,
packet receive, flush, destroy) -> codec controller (GOP, references,
partition/TX, contextual Rate/RD, syntax, entropy, reconstruction)
-> global dependency-ready runtime -> CPU backend AND CUDA backend
AND copy operations -> shared data registry/resident arenas.
Native code under native/ is the delivered path. Python under
research/ is oracle, test, trace or diagnostic, not product execution.
Reuse existing numerics, native sparse/coefficient/rate/entropy,
context and ownership contracts; port actual control, not wrappers
around Python. Do not build a generic hardware platform or duplicate
already qualified arithmetic. A bounded single-thread native
CPU reference is a deliberate executable stepping stone, not the
final performance target.

### 1. Codec owns semantics; scheduler owns execution

Controller owns normative state and search/tie rules. It exposes
immutable numeric jobs and actual conditional dependencies. Runtime
owns ready queues, physical workers, streams, completion, admission,
backpressure and resource retirement. Computed, transferred,
committed, published and retired are distinct states; context-dependent
jobs depend on committed state, not simply finished compute.
Tasks and buffers carry exact session/frame/reference/trial/variant
and generation identity. No cached result may cross invalid epochs.
Use bounded dynamic admission across eligible SBs and frames;
future reference work only after reference publication. Intra retains
neighbor reconstruction dependencies. Contextual RD/entropy and
reference commits are deterministically ordered, not globally serialized
with independent numeric work. Only wait on true dependency, capacity,
flush or shutdown; no unconditional per-SB/window/global barrier.
Use fixed mandatory numeric work first; conditional refinement only
after causal admission. No hidden search changes or redundant work.

### 2. Data locality and lifetime

Separate logical immutable DataId and physical versioned BufferHandle
with device/location, range/shape, ownership, producer completion,
consumer refs and final-use retirement. A data registry resolves
existing replicas; coalesce transfers; prevent stale generation,
premature reuse and unbudgeted replication. Host frame/pinned/device
pools are independently budgeted with aggregate resident bytes,
in-flight allocations and conservative scratch; preserve original
128 MiB device+scratch and 2 GiB process/no-swap physical service
bounds unless a separately approved prospective resource contract
changes them. Report actual allocations and conservative bounds
separately. Use existing exact kernels; change ABI for device pointers,
offsets, compact summaries and chosen reconstruction. Source and
published reference resident per frame/GOP; GPU numerical intermediates
remain resident when consumed there. Return only SSE/coeff/context/
status/identity when sufficient for RD, selected reconstruction
where CPU needs it. Bounded candidate storage, release losers only
after final use, retain winners until reconstruction/commit. Count
every transfer by object, including initial uploads, selected fetches,
refills, frame publication, fallback and final output. No assumed zero
copy. On ambiguous DMA completion quarantine, poison and withhold
incomplete product; no implicit CPU fallback on execution failure.
Preserve exact pixels.

### 3. Global scheduling and continuous heterogeneous execution

One logical runtime chooses resource placement using actual readiness,
estimated completion time (queue, transfer, compute, launch, wait),
data locality, critical path and resource pressure. CPU multicore/
SIMD and GPU are peer providers; copy is an explicit asynchronous
operation with real event dependencies. Preserve host and device
owner-thread/context requirements; do not force one host worker per
SM. Bounded in-flight jobs/bytes; active queue and resource budgets;
avoid oversubscription and starvation; unknown/stale costs use named
conservative qualified policy, explicit capability rejection.
Persistent workers/streams and event-driven completion allow CPU
preparation and RD/commit while unrelated device work remains active.
Measure useful committed tasks vs discarded work; no fabricated
parallelism from queue depth. Start with a runnable mixed pipeline,
then tune batch/placement/queue depth using actual bottleneck evidence.
No new Python hot-path tuning, isolated algorithm expansion or generic
scheduler work without a native codec consumer. Existing Python
experiments remain runnable as exact reference/diagnostics.

## Acceptance and order

B01 runs in parallel: freeze exact workloads/builds/strategy, repeated
paired or ABBA protocol, resources, numeric acceptance thresholds,
CPU topology and measurement/correlation before any acceptance
timing. Existing R3 diagnostic results are not retrospective
qualification. Proposed engineering milestones for R4: first
native1080p fixed-strategy >=1 fps (about10.75x historical Slice54)
and >=80% H2D+D2H reduction (about <=63.74 MB/four frames on that
historical workload), subject to prospective B01 reference pin and
explicit owner confirmation of numerical targets; 30 fps is a
long-term aspiration only. No automatic weakening. Architecture
gate Q01 requires real useful CPU/GPU overlap and eligible copy/
compute overlap or a justified non-eligible workload, meaningful
end-to-end gain and reduced traffic/launch/wait above noise, CPU
physical-core scaling, data accounting and exact output; Q02 checks
product milestone status separately. Do not claim high-performance
goal reached if practical targets are unqualified or missed.
Q01 establishes measured bottleneck ranking, then A01 targets only
remaining critical-path hot spots (including justified no-change
if no profitable ISA specialization). If Q01 fails, fix N/S/D/E/X
root cause, do not start speculative ISA work to evade a failed gate.
Q02 requires Q01/A01/I01 and representative native video, actual
FFmpeg, full correctness, bounded resources and the predeclared
product acceptance contract; leave open if unmet.

All fixed-strategy stages preserve candidate identities/counts and
ties, contextual decisions and canonical replayable equivalent
ledger, exact IVF and reconstruction; fresh dual decoder checks on
actual encodes. Incomplete vertical slice scope explicit and rejected
outside admitted profile. No silent change to search quality;
separate opt-in matched-rate/quality experiments. Same-host
uninstrumented paired timing separate from profiled traces. CPU core
activity and CUDA kernel/copy intervals correlated to task IDs,
clock calibration, consumed/discarded classification; do not infer
occupancy or useful overlap from launches or unretired counts.
Unavailable counters are unknown. Compare native CPU-only, best
qualified serialized native and mixed under same resources, also
pinned historical end-to-end reference. Exact reference independent.

## Execution

Parallel first wave: N02 native actual key-frame vertical slice,
S01 continuous scheduler and D01 residency registry, B01 measurement.
N03 follows N02; E01/E02 providers follow host-ready S01/D01;
D02 resident transport follows E02. X01 joins native key/P and providers
with real mixed session; X02 completes continuous global placement
and removes artificial barriers. Host-admitted dependencies permit
host work while GPU is busy, but physical gate is mandatory before
physical acceptance or promotion. I01 starts after N03.
V100 shared: check idle before any GPU context, no interruption,
exclude contested runs; host code/build/test otherwise. aliyun-sg
temporary build/jump only. Durable GitHub code, exact commit/tree
receipts and methodology. No new routine independent review cycles.
Record failures and limits. Only active R4 graph governs execution;
R3/R2 not parallel queues. No product promotion on design or mock pass.
