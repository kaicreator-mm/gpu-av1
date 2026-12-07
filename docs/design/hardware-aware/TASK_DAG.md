# HW-R4 Task DAG — native continuous heterogeneous pipeline

Active graph: `TASK_DAG.json`. Supersedes HW-R3, preserved unchanged under `history/HW-R3`.
Parent #28. Baseline `4146be960228b10058369a2ec30a4283761e5b31`. Two inherited scoped prerequisites; 2/16 does not represent product readiness.

## Execution graph

```mermaid
flowchart TD
  B01["B01 测量合同与原生基线"]
  B02["B02 既有因果依赖与正确性契约"]
  N01["N01 既有原生数据与 ABI 基础"]
  N02["N02 原生 Codec Controller：真实 I 帧垂直闭环"]
  N03["N03 原生 Codec Controller：完整 I/P 与 Session"]
  S01["S01 全局持续调度核心"]
  D01["D01 统一数据句柄、驻留注册表与生命周期"]
  E01["E01 原生 CPU 多核执行提供者"]
  E02["E02 原生 CUDA Event/DMA 执行提供者"]
  D02["D02 物理设备驻留与选中结果消费"]
  X01["X01 原生 CPU/GPU 端到端汇合"]
  X02["X02 连续异构并行与全局硬件放置"]
  Q01["Q01 原生异构架构物理验收"]
  A01["A01 依据物理证据的必要热点优化"]
  I01["I01 FFmpeg 原生消费集成"]
  Q02["Q02 最终代表性视频、吞吐及产品资格"]
  B02 --> N01
  N01 --> N02
  N02 --> N03
  N01 --> S01
  N01 --> D01
  S01 --> E01
  D01 --> E01
  S01 --> E02
  D01 --> E02
  D01 --> D02
  E02 --> D02
  N03 --> X01
  E01 --> X01
  D02 --> X01
  X01 --> X02
  B01 --> Q01
  X02 --> Q01
  Q01 --> A01
  N03 --> I01
  Q01 --> Q02
  A01 --> Q02
  I01 --> Q02
```

## Task contracts

| ID | Task | Dependencies | Environment | Status |
|---|---|---|---|---|
| B01 | 测量合同与原生基线 | — | host_then_idle_v100 | pending |
| B02 | 既有因果依赖与正确性契约 | — | host | completed |
| N01 | 既有原生数据与 ABI 基础 | B02 | host | completed |
| N02 | 原生 Codec Controller：真实 I 帧垂直闭环 | N01 | host | completed |
| N03 | 原生 Codec Controller：完整 I/P 与 Session | N02 | host | in_progress |
| S01 | 全局持续调度核心 | N01 | host | in_progress |
| D01 | 统一数据句柄、驻留注册表与生命周期 | N01 | host | in_progress |
| E01 | 原生 CPU 多核执行提供者 | S01, D01 | host_then_idle_v100 | pending |
| E02 | 原生 CUDA Event/DMA 执行提供者 | S01, D01 | host_then_idle_v100 | pending |
| D02 | 物理设备驻留与选中结果消费 | D01, E02 | host_then_idle_v100 | pending |
| X01 | 原生 CPU/GPU 端到端汇合 | N03, E01, D02 | host_then_idle_v100 | pending |
| X02 | 连续异构并行与全局硬件放置 | X01 | host_then_idle_v100 | pending |
| Q01 | 原生异构架构物理验收 | B01, X02 | idle_v100 | pending |
| A01 | 依据物理证据的必要热点优化 | Q01 | host_then_idle_v100 | pending |
| I01 | FFmpeg 原生消费集成 | N03 | host_then_idle_v100 | pending |
| Q02 | 最终代表性视频、吞吐及产品资格 | Q01, A01, I01 | host_then_idle_v100 | pending |

### B01 — 测量合同与原生基线

Reuse R3 valid native6 repeats and native4 traces. Pin same-strategy native4/6, independent real content and longer closed GOP; separate full-search/changed search. Freeze workload, numeric gates, topology, actual object bytes, calibrated CPU/GPU task correlation, useful work and paired protocol before acceptance timing.

Acceptance: Executable pinned harness; actual repeated baselines and representative inputs, explicit unknown counters, prospective numerical gates. No retrospective acceptance of R3 diagnostics.

Reuse: R3/B01 Slice06–11; research/hw_r3/B01_MEASUREMENT.md

### B02 — 既有因果依赖与正确性契约

Reuse bounded R3 reference dependency and ownership analysis, update only for changed native dependency edges.

Acceptance: Inherited scoped executable model and exact reference tests; new runtime behavior separately qualified by S01/X02.

Reuse: R3/B02

### N01 — 既有原生数据与 ABI 基础

Reuse C ABI, frame pair, sparse coeff, TaskId, ContextGrid, CandidateArena, packet and context contracts.

Acceptance: Inherited scoped compile/test and actual trace parity; not encoder session or device data registry.

Reuse: R3/P01

### N02 — 原生 Codec Controller：真实 I 帧垂直闭环

Implement actual C++ session and fixed-strategy key-frame path, native normative CDF registry/contextual Rate/RD, candidate enumeration, intra causal reconstruction, partition/TX selection and frame/tile/OBU/packet assembly. Reuse qualified algorithms. Start 640x384 then native1080p. Python only external oracle.

Acceptance: Native CLI/C ABI accepts real input and emits actual valid key frame, exact decisions/canonical ledger, IVF/pixels and fresh pinned dual decoders; unsupported profiles rejected. No Python in execution or precomputed output fixture.

Reuse: R3/P02 Slice05–07; native/src/{coeff,rate,entropy,context,packet}.cpp

### N03 — 原生 Codec Controller：完整 I/P 与 Session

Extend native controller to actual closed GOP P frames, fixed reference epoch, motion/prediction, mandatory/conditional partition and TX evaluation, rate/entropy, reconstruction/reference publication, bounded frame queue, timestamps and flush. Single-thread CPU path first; no product Python dependency.

Acceptance: Real native CPU-only two-frame 640x384 and 1080p four/six-frame closed-GOP outputs exact pinned strategy with fresh dual decoder, canonical replay and lifecycle; feature envelope explicit. Native session exposes producer/commit hooks to S01.

Reuse: R2 motion/AC and R3 exact references

### S01 — 全局持续调度核心

Evolve native Executor to persistent dynamic ready graph with actual task admission/producer and completion queue, separate computed/transfer/committed dependencies, bounded task/byte resources, backend submission and completion interface, ordered commit, cancellation/poison/drain. No generic framework; consume existing actual codec numerics and integrate N02/N03 as available.

Acceptance: Native executable actual numeric producer/consumer across former windows with no artificial end barrier; exact outputs, reordering, dynamic backpressure, resource/fault tests and trace IDs. No hardware overlap claim from host model.

Reuse: R3/P03 Slice05–06,08–11; native/src/{executor,runtime,score}.cpp

### D01 — 统一数据句柄、驻留注册表与生命周期

Native versioned DataId/BufferHandle registry, shape/range/device/replica and producer/consumer events, host/pinned/device arena budgets, explicit transfer tasks, selected reconstruction/loser retirement, memory accounting. Integrate S01 completion protocol.

Acceptance: Native actual codec numeric and reference lifetime tests with independent host transport model, stale/early release/failure/aggregate cap checks and byte ledger. Mock not physical residency.

Reuse: R3/P01 CandidateArena/FramePair; R3/P03 ticket/event contracts

### E01 — 原生 CPU 多核执行提供者

Reuse scalar/AVX2 numeric kernels, affinity-aware persistent worker pool, cache/locality and independent preparation, avoid old CPU0-bound API and oversubscription. Integrate native controller when available.

Acceptance: Native actual workload exact; 1/2/4/useful physical core scaling on real topology, useful task/core intervals and bound. SMT-only host is partial, not scaling acceptance.

Reuse: R3/P03 actual CPU provider and per-CPU inverse; R2 AVX2

### E02 — 原生 CUDA Event/DMA 执行提供者

Port validated wide and two-slot transport to native C++ CUDA Driver provider; persistent context/streams/events, bounded slots, async pinned transfers, native compact batch ABI, event completion to global runtime. Reuse kernels; no Python Driver hot path.

Acceptance: Actual native provider runs real reference numeric requests on idle V100, exact arithmetic, bounded in-flight generations, no implicit fallback, clean retirement and physical counters. Host model only partial.

Reuse: R3 Slice10 wide kernel; R3 Slice11 two-slot CUDA

### D02 — 物理设备驻留与选中结果消费

Resident source/published reference and GPU numeric intermediates, descriptor/offset based prediction and coefficient work, compact summary first, fetch selected recon only as needed, actual native consumers and explicit transfer edges; bounded candidate arena and all-object byte ledger.

Acceptance: Actual V100 native consumer, exact reconstruction, source/reference reuse and loser recon avoided, measured H2D/D2H by object incl all required copies, allocation/scratch cap and retire. No savings claim from logical payload alone.

Reuse: R2 resident operations; R3/P03 wide exact candidate identities

### X01 — 原生 CPU/GPU 端到端汇合

Use real native I/P Session with global runtime, CPU and GPU providers and data registry. Actual numeric candidate selection and ordered commit, no reference Python process. Exercise native CPU-only, serialized and mixed modes on same strategy.

Acceptance: Actual 1080p4/6 native mixed product path, exact canonical ledger/IVF/recon and dual decoders, both providers useful, data ownership retirement, explicit resource bounds. No performance gate yet.

Reuse: R3 Slice11 physical exact output oracle

### X02 — 连续异构并行与全局硬件放置

Remove artificial window drain from actual native controller; continuous independent CPU preparation/RD, GPU batches and DMA events; choose eligible provider by locality and measured completion cost, resource/critical-path pressure, no redundant speculation. Tune batch/depth/worker policy with diagnostic evidence.

Acceptance: Real native mixed codec on representative workload with causal event dependencies, useful CPU/GPU activity correlated to tasks, eligible copy/compute overlap, fewer waits/bytes; deterministic exact output, no starvation and bounded resources. Diagnostic timing only until B01 gate.

Reuse: R3 physical small-grid/zero-overlap evidence; R3 Slice11 async proof

### Q01 — 原生异构架构物理验收

Run frozen same-host paired/ABBA actual native CPU-only, serialized, mixed and historical reference under same scope; separate profiling, measured core scaling, useful correlated overlap, actual transfers, queue/wait/critical path and quality/resource metrics.

Acceptance: All predeclared architecture gates pass: exact output, real useful overlap and eligible DMA overlap, meaningful throughput/traffic/wait gains beyond noise, bounded resources. If not, repair actual N/S/D/E/X bottleneck. Record ranked remaining hot spots and practical milestone distance.

Reuse: active R4 prerequisites

### A01 — 依据物理证据的必要热点优化

Only measured remaining critical path: native host control, data locality, scalar/AVX2 or CUDA SM70 fusion/ISA as warranted. Reuse existing variants. No mandatory new variant; justified no-change allowed.

Acceptance: Exact regression and controlled measurable whole-pipeline benefit for any promoted change, otherwise retain prior path; no speculative hardware-specific expansion.

Reuse: active R4 prerequisites

### I01 — FFmpeg 原生消费集成

Native libavcodec adapter consuming actual C ABI Session; timestamps, input ownership, drain/flush/error and feature negotiation. Prepare with CPU path, final mixed integration at Q02.

Acceptance: Actual FFmpeg multi-GOP native encode and independent dual decoder, no Python subprocess or file-only bridge; same native session.

Reuse: active R4 prerequisites

### Q02 — 最终代表性视频、吞吐及产品资格

Actual integrated native product on pinned four/six-frame, independent real content, longer multi-GOP and admitted Q points; same strategy exact, changed strategy separately matched RD. Repeat resource/throughput/traffic/overlap metrics with frozen product gates; external pinned SVT comparison contextual only.

Acceptance: Full functional and architecture gates plus prospectively confirmed practical targets; report actual fps/bytes and remaining gap. Reproducible native build, usage, limits, no default promotion or closure if unmet.

Reuse: active R4 prerequisites

## First execution wave

N02 / S01 / D01 / B01 in parallel. Native vertical slice, global runtime and residency contracts before mixed native integration. Host readiness permits host work; no dependent physical acceptance without physical evidence.

## Gate discipline

Q01 architecture physical gate precedes measured A01 hotspot work. Q02 final integrated product. Proposed practical milestones: native1080p >=1 fps and >=80% actual cross-device traffic reduction, prospective B01 calibration and owner numerical confirmation; 30 fps long-term aspiration. No timing, completion or speed claim from design freeze.

See DESIGN.md for ownership, execution, exactness, resource and measurement contracts. R3 experiments remain evidence, not active work.

## HW-R4 Slice01 — native continuous admission, residency and key CDF

**N02:** Slice01 native immutable key CDF selector:42 pinned profiles,720 context cases,1140 actual profile selections and3491 native coefficient costs consumed in real reference I-frame RD,37623 symbols, exact tile/recon/ledger. Native I-frame candidate generation/traversal and actual session still pending; reference consumption not native encoder acceptance.

**S01:** Slice01 C++ Continuous persistent CPU workers, dynamic admission, bounded live ring and declared byte budget, computed/committed edges, ordered owner progress, backpressure/cancel/fault drain. Real fixed inverse/SSE24 tasks, peak4 live/2 running,20 backpressure,49344 bytes exact R3 independent reference. Slot scan/global ticket order and CPU-only; actual codec dynamic integration, backend completion and transfer dependency pending.

**D01:** Slice01 native Residency owner registry: logical session/epoch/object/version, generation/registry-qualified handles, location budgets and duplicate checks, producer publish and reader leases/final retirement. Actual numeric driver registers49152 logical shared operand B, retires all. Actual allocation/device transfer/physical completion still external; existing fixture/arena copies remain, no physical memory/traffic claim.

Release7/UBSan7; no new GPU run, no B01 threshold freeze, no completed node. Receipt `research/hw_r4/results/hw-r4-slice01.json`; methods M23/M24.

## HW-R4 Slice02 — actual native key-frame and key-only Session

Slice01 native immutable key CDF selector:42 pinned profiles,720 context cases,1140 actual profile selections and3491 native coefficient costs consumed in real reference I-frame RD,37623 symbols, exact tile/recon/ledger. Native I-frame candidate generation/traversal and actual session still pending; reference consumption not native encoder acceptance. Slice02 actual native C++ single key frame at both640x384/native1080, complete proposal identity order3668/26644, selected trial costs and syntax/CDF/replay6720/46761 symbols, exact reference IVF/recon and fresh dual decode; HD key matches archived physical R3. Actual gop1 C ABI Session submit/receive/flush/destroy exact packets and poison/rejection/ownership tests; Release/UBSan actual encodes/session exact. Scoped N02 completed, no I/P, native multi-provider or throughput qualification.

N03 unblocked; next N03/S01/D01/B01. No physical GPU run or frozen performance gate. Methods M25/M26 and receipt `research/hw_r4/results/hw-r4-slice02.json`.

## HW-R4 Slice03 — actual native fixed GLOBALMV I/P continuous integration

**N03:** Slice03 actual native key/P fixed GLOBALMV intermediate with full native coarse-error TX16 tree, exact inter anchor/candidate reuse, syntax and reconstruction. Actual 640x384 and 1080p I/P two-frame outputs, native serial/continuous and independent same-strategy proposal identities/trial costs/selected coefficients/syntax/CDF/replay/IVF/recon exact, fresh dual decoders. Restricted GLOBALMV only; full strategy motion/NEWMV, persistent reference/GOP Session and representative multi-frame scope pending.

**S01:** Slice03 continuous runtime now consumed by actual native P controller, four live SB jobs,60/510 commits,2100/17010 mandatory numeric groups,828/6848 conditional and33/96 reuse, all groups consumed. Ordered RD/commit with no fixed-window drain; one CPU worker+owner on same admitted logical CPU. No global placement/multi-provider or calibrated overlap. Actual CPU serial/continuous exact; observed continuous slower, not throughput acceptance.

**D01:** Slice03 real native source/reference owned frame backing registered and read leases held until actual SB consumption/commit,737280/6266880B host replica accounting, all retired. Four-slot declared2MiB job budget, peak numeric payload110360/121376B. Still external physical allocation/transfer, frame/crop/recon copies, no actual device replicas or traffic savings.

Release/UBSan7/7 each; actual UBSan I/P both geometries exact, frozen key and C ABI packets unchanged. N03/S01/D01 remain in progress, B01 pending, 3/16 complete. No GPU run or throughput qualification. Methods M27/M28; receipt `research/hw_r4/results/hw-r4-slice03.json`.
