# HW-R3 — High-performance heterogeneous parallel AV1 pipeline

Parent Issue #28. Active source of truth: TASK_DAG.json. Supersedes execution order of HW-R2; frozen snapshot history/HW-R2/. Historical 15/17 scoped completion is inherited evidence, not R3 completion.

## Core goal

High-performance heterogeneous parallel pipeline: maximize useful CPU multicore/SIMD and GPU concurrency and end-to-end AV1 throughput while minimizing inter-device data exchange and synchronization under correctness, RD and resource contracts.

## Tasks

| Task | Dependencies | Environment | Status |
|---|---|---|---|
| B01 冻结性能基线与验收合同 | — | host_then_idle_v100 | in_progress |
| B02 AV1 依赖图与数据流分析 | — | host | completed |
| P01 原生数据契约与编码器 API | B02 | host | completed |
| P02 原生编码核心与精确决策迁移 | P01 | host_then_idle_v100 | in_progress |
| P03 原生有界 DAG 运行时与异步任务契约 | P01 | host | in_progress |
| P04 数据驻留、所有权与传输调度 | P01, P03 | host_then_idle_v100 | pending |
| P05 跨块大批量数值准备与 GPU 计算 | P02, P03, P04 | host_then_idle_v100 | pending |
| P06 CPU 多核与 SIMD 并行执行 | P02, P03 | host_then_idle_v100 | pending |
| P07 CUDA 异步执行与传输计算重叠 | P03, P04, P05 | host_then_idle_v100 | pending |
| P08 异构协同调度与成本模型 | B01, P05, P06, P07 | host_then_idle_v100 | pending |
| P09 流水线整体验收与瓶颈复测 | P08 | idle_v100 | pending |
| A01 热点 CPU 指令集特化 | P09 | host_then_idle_v100 | pending |
| A02 热点 CUDA SM70 指令级特化 | P09 | host_then_idle_v100 | pending |
| Q01 代表性视频与性能/RD 累计资格 | A01, A02 | host_then_idle_v100 | pending |
| I01 FFmpeg 原生编码器集成 | P01, P02 | host_then_idle_v100 | pending |
| I02 最终产品交付与核心目标验收 | Q01, I01 | host_then_idle_v100 | pending |

## Concrete implementation and acceptance

### B01 — 冻结性能基线与验收合同

Pin HW-R2 Slice54 four-frame and Slice50/53 six-frame closed-GOP reference, second real source; reconstruct exact build including CPython extension. Instrument CPU per-core active time, GPU kernel/copy/event timeline, bytes by object, waits, batch sizes, memory, throughput; establish repeatability using same-host uninstrumented paired runs separate from profiling. Record hardware/software and input pins, fixed strategy/Q, measured/unknown distinctions. Before candidate measurement freeze numeric relative thresholds above baseline noise, workload selection, memory budget and paired comparison protocol; retain full-search and optional strategy baselines separately.

**Acceptance:** Runnable baseline harness, signed-off-in-repo metric contract, machine-readable measurement receipts; hardware counters unavailable marked unknown, timeline evidence mandatory for overlap; no performance pass without actual hardware.

### B02 — AV1 依赖图与数据流分析

Map actual current key/P execution: reference epochs, prediction, sparse anchor, transform, distortion, contextual rate, ordered commit, filters; classify immutable pure computations vs causal/speculative computations; record producers, consumers, bytes, device locality, invalidation, readiness and critical path. Identify safe cross-block inter batches; key intra preserves reconstructed-neighbor dependencies.

**Acceptance:** Executable dependency/ownership model consumed by tests, trace examples from actual reference, positive cross-leaf/cross-block cases and stale/invalid/early commit negative cases. Not just a diagram.

### P01 — 原生数据契约与编码器 API

Design C++20 typed sparse-prefix/expandable coefficient buffers, frame/reference and candidate arenas, context grids, stable task/result IDs and explicit ownership. C ABI config/frame/packet/error/lifecycle; Python oracle stays independent. Keep monorepo, incremental source modules core/codec/runtime/backend as needed, avoid generic platform.

**Acceptance:** Compilable native library, ABI smoke client and differential tests against reference; bounded typed data structures and no Python object in new core interfaces; reject unsupported profiles.

### P02 — 原生编码核心与精确决策迁移

Incremental native closed-GOP vertical slice then native key/inter partition/TX candidate, contextual rate/RD, syntax/entropy and reference commit; reuse native coefficient planner and algorithms; separate compact candidate cost from winning syntax materialization while preserving probability/context/arithmetic/tie order. Keep full diagnostic replay and canonical selected ledger.

**Acceptance:** CPU-only native encoder runs pinned real input; exact equivalent strategy decisions, full reference ledger or canonical independently replayable equivalence plus IVF/recon and fresh pinned dual decoders; no Python hotpath; preserve current feature envelope explicitly.

### P03 — 原生有界 DAG 运行时与异步任务契约

Reuse S01-S09 capability/variant/lifetime/ordered commit semantics. Implement readiness queue, task graph execution, multiple in-flight independent tasks, completion events, cancellation, poison and retirement; explicit dependency on immutable input/epoch, deterministic commit independent of completion order. CPU emulation is not physical proof.

**Acceptance:** Runnable C++ runtime executing existing operations with multiple independent tasks, reordered completion parity, bounded backpressure, failure and lifetime tests; no global sync per ready task.

### P04 — 数据驻留、所有权与传输调度

Frame-pair/GOP scoped device originals and references, candidate arenas, compact descriptors and summaries, generation-tagged buffers, pinned staging where warranted; only materialize selected recon or data required by downstream CPU; release on final consumer event. Preserve existing 128 MiB scoped device+scratch cap unless measured revised cap predeclared and approved by contract, report actual allocated vs conservative bound separately.

**Acceptance:** Actual codec consumer proves device-to-device reuse and bytes by object; repeated copy eliminated vs equivalent baseline; no stale or early release; allocations/queues/scratch bounded; physical copy evidence and exact pixels.

### P05 — 跨块大批量数值准备与 GPU 计算

First use existing integer/half-pel frame search, anchor/projection and sparse AC kernels; batch independent inter blocks, predictions, anchors, inverse and distortion across motion/trial groups with exact identity, separate context-dependent evaluation. Avoid speculative work unless measured total cost favorable. GPU summary first, selected reconstruction only when needed; key/intra dependency-safe waves.

**Acceptance:** Actual native encoder consumes cross-block batches; per-candidate identities and exact vector/SSE/recon/ledger; compare batches, launches, traffic, useful vs discarded work, critical path; no claims based on synthetic only.

### P06 — CPU 多核与 SIMD 并行执行

Bounded topology-aware CPU worker pool, independent ready tasks partitioned by locality, existing scalar/AVX2 variants and exact tie/commit order. Measure 1/2/4/up to useful physical cores; prevent oversubscription, account SMT and contention with GPU submission. Small batches use qualified CPU if faster.

**Acceptance:** Physical CPU scaling on same native workload, CPU core trace and exact outputs, effective parallel work vs overhead; choose core policy based on evidence. Not mere CPU thread count.

### P07 — CUDA 异步执行与传输计算重叠

Bounded independent streams/events, double-buffer where useful, copy/compute overlap where device and dependencies permit; no per-candidate synchronization. Preserve frame epoch and ordered commit. Reuse existing kernels rather than adding speculative ISA variants. Measure actual kernel and copy timeline, pinned buffers and wait costs.

**Acceptance:** Physical timeline verifies independent useful in-flight work and actual overlap on eligible workloads; event and buffer lifetime tests, measured bytes and wait reduction, exact codec parity. Report unsupported counters honestly.

### P08 — 异构协同调度与成本模型

Integrate CPU and GPU queues under one locality/critical-path cost policy; choose placement by measured end-to-end queue/transfer/launch/compute/wait cost, memory pressure and eligible concurrency. CPU makes progress on independent tasks while GPU executes; avoid duplicate work and needless device switching; named conservative policy for stale/unknown costs.

**Acceptance:** Actual native CPU+GPU mixed execution on same stream with verified useful overlap (not just enqueued), both device choices exercised, compare CPU-only/mixed/serialized GPU modes under same resource budget; exact outputs and measured policy regret; no fake universal GPU speedup.

### P09 — 流水线整体验收与瓶颈复测

Use existing algorithms first. Pinned four/six-frame reference plus independent real content and longer bounded multi-GOP input. Same-host paired timing with instrumentation separated, stage attribution, queue occupancy, CPU/GPU useful overlap, launch/batch, H2D/D2H, copy reuse, waits, memory and rate/distortion. Compare best qualified serialized and CPU-only references; freeze bottleneck ranking and threshold results.

**Acceptance:** All B01 predeclared mandatory gates met: exact equivalent strategy, meaningful throughput gain outside noise, actual useful overlap, reduced traffic and launch/wait cost, bounded resources. If not, trace and fix P02-P08, no promotion or new ISA phase based on partial tests.

### A01 — 热点 CPU 指令集特化

Only measured critical-path operations: e.g. projection, sparse coefficient/rate and SSE. Reuse AVX2, inspect generated assembly and runtime OS/ISA checks; scalar fallback, vector-tail correctness, locality. Add variants only for measured need; AVX512/other ISA not mandatory.

**Acceptance:** Exact operation and codec differential tests, instruction evidence and same-host cost/throughput benefit above noise; retire or leave optional ineffective variant.

### A02 — 热点 CUDA SM70 指令级特化

Only measured critical path: warp/shuffle, shared-memory/register pressure, coalescing, fusion or CUDA batch improvements. Use actual SM70 build, device profiling (hardware counter if available) and workload-level latency/traffic; preserve normative integer reconstruction. Motion remains low priority unless evidence changes.

**Acceptance:** Exact numerics and actual codec output; physical measured kernel/whole-pipeline effect; no claim from occupancy theory alone. Unhelpful variant not promoted.

### Q01 — 代表性视频与性能/RD 累计资格

Reprofile and run final native mixed pipeline on representative actual content and multiple Q points, native1080p/longer bounded closed GOP, fixed strategy exact and opt-in changed strategy separately matched-rate/quality. Compare matched-quality pinned SVT-AV1 CPU as external benchmark if supported, document differences. Native filters/rate control only when individually qualified; no unsupported production claims.

**Acceptance:** Cumulative same-host ABBA/paired evidence, complete metrics and exact/strategy contract, dual decoders and resources; final throughput vs R3 thresholds and best baseline; if goals not met leave open, targeted iteration. No arbitrary real-time claim.

### I01 — FFmpeg 原生编码器集成

Prepare C ABI FFmpeg native adapter in parallel after native core available; consume native packet API, no Python subprocess on production path, feature negotiation, timestamps, flush/drain, error and resource ownership. Reuse historical file bridge only as reference.

**Acceptance:** Build actual libavcodec integration, actual multi-GOP input->native encoder->standard decoders; proper packet and lifetime checks. Final delivery requires Q01 and I02; no premature product qualification.

### I02 — 最终产品交付与核心目标验收

Run integrated FFmpeg real video on qualified profile; freeze build/dependency pins, reproducible tests, actual CPU/GPU pipeline metrics and limits, usage and fallback/error policy. Compare delivered path with native core, confirm no regression. Keep Python as oracle only.

**Acceptance:** Actual integrated encoder passes all R3 functional/performance gates; machine-readable evidence, documentation, reproducible build and tests; claim scope only. No default change unless exact/strategy acceptance and actual benefit verified.

## Execution rules

- Core success is end-to-end useful heterogeneous concurrency, locality and throughput, not counts of algorithms or tasks. No GPU-only mandate; use CPU when total cost lower.
- Reuse HW-R2 algorithms and contracts; preserve original exact reference and historical receipts, no duplicate ordinary reviews or new generic framework. Python research/oracle only in delivered hot path.
- Separate pure numeric work, contextual candidate evaluation and causal commit; preserve actual candidate set and tie rules for exact path. Changed search is opt-in, separately qualified on actual matched-rate/quality, never approximate normative reconstruction.
- Explicit data ownership, residency, epochs and completion events; bounded queue, allocation, scratch, in-flight tasks; deterministic output independent of completion order, no stale results, implicit fallback on failure, unbounded speculation or premature release.
- B01 freeze measurement thresholds and repetitions before candidate timing, using actual baseline repeatability. Do not lower thresholds retrospectively. Goal-oriented metrics mandatory: throughput, useful overlap, CPU scaling, actual GPU timeline, H2D/D2H bytes, launches/batch, synchronization, memory, RD and correctness. Unknown hardware counters not invented; timeline not equivalent to SM occupancy.
- P09 physical pass required before new A01/A02 performance-specialization execution; existing kernels may be refactored only for transport, batch and dependency contracts during P stages. P09 bottleneck evidence determines whether each A task needs changes or justified no-change qualification.
- Host work can advance independently of pending physical checks, based on explicit prerequisite host pass; no dependent physical qualification/default promotion without prerequisite physical evidence. V100 shared: idle check before actual use, no interruption; if occupied, use own host for CPU code/tests, no GPU context. aliyun-sg temporary build only; durable evidence GitHub.
- Source/build/input/decoder pins, same-host repeated paired or ABBA timings; separate profiling from timing, avoid conflating API waits, event interval and GPU busy time; report actual device allocation separately from conservative scratch. No changes to defaults until scoped qualification.
- No ordinary independent review gate. Implement/test/fix based on evidence and record methodology with each receipt. Tasks have concrete outputs; no paper-only acceptance. Exact commit/tree receipts in GitHub main issue.

## Mandatory final qualification

- Standard decoder exact reconstruction; exact strategy parity of decision ledger and IVF/pixels (or canonical replayable equivalent with reference cross-check).
- Demonstrate actual concurrent useful CPU/GPU work and eligible copy/compute overlap using correlated trace; no idle-time-only or queued-task evidence.
- Reduce cross-device bytes and launch/sync cost against same-strategy pinned baseline; measurable end-to-end gain outside repeatability noise over best eligible serialized baseline; demonstrate multicore scaling and cost-based placement.
- Freeze explicit numerical thresholds/repeat protocol in B01 before implementation candidate timing; report resource limits and RD for opt-in strategies.
- Actual native libavcodec consumer without Python hot path.

Initial engineering milestone 1 fps; 30 fps long-term aspiration, not acceptance or promise. B01 freezes numerical workload-specific gates before candidate timing.

## Immediate execution

Start B01/B02 in parallel. Recover pinned baseline; instrument actual trace, data ownership and critical path. Freeze measurement protocol and thresholds before candidate results. Then implement P01, P02/P03 and P04/P06/P05; do not resume Slice55 local optimization under old DAG.

## HW-R3 slice 01 — baseline recovery and initial dependency model

B01: three actual native4 V100 reference repeats exact, 43081.943/43144.405/43384.302 ms, median43144.405ms, range0.7008%; all dual decoder and ledger/IVF/recon. B02: 4 dependency tests, actual CPU resized real two-frame trace before/after exact, 60 commits/frame,16 fixed-input profile independence samples, inferred initial numeric readiness key1/inter60. Not physical parallel execution. B01/B02 partial; no thresholds frozen; remaining workloads/device trace and granular ownership/native trace pending. Old temporary source SHA mismatch recovered using exact pinned YUV. V100 occupied after baseline, no new GPU execution. See `research/hw_r3/results/hw-r3-slice01.json`, `research/hw_r3/DATAFLOW.md`, `research/hw_r3/B01_MEASUREMENT.md`.

## HW-R3 slice 02 — granular ownership and actual reverse numeric replay

B02 bounded generation-tagged arena and numeric/consumer identity,5 ownership tests plus4 existing dependency tests. Real resized CPU two-frame reverse replay24 previously admitted numeric requests across2 inter SBs,29 direct native AC checks, actual original-order codec consumption exact ledger/IVF/recon; retired. Not live admission or physical overlap. B01 correlated actual activity accounting4 fixture tests; physical trace producer pending, V100 occupied and no new GPU work. Remaining native trace, deferred shape admission, other baseline workloads and threshold freeze. Receipt `research/hw_r3/results/hw-r3-slice02.json`.

## HW-R3 slice 03 — live fixed admission and native data ABI

B02 scoped host pass: online root-NONE/coarse TX32 GLOBALMV from current source/reference, reverse two-SB lookahead,14/14 consumed on actual resized full two-frame and native1080 two P SB prefix; exact outputs and deferred shape preserved. Not physical parallelism. P01 started: C++20 owned frames and sparse prefix C ABI, real C smoke,510 exact coefficient cases,9 rejections,2 real frame layouts. No native encoder yet. B01 pending physical trace/baselines/gates, SSH banner timeout no GPU work. Receipt `research/hw_r3/results/hw-r3-slice03.json`; reusable methods `methodology/HW-R3.md`. Next P01 and B01 parallel.

## HW-R3 slice 04 — native task/data ownership, committed context and packet ABI

P01 scoped data/interface gate pass: native C++ core and C data ABI, typed IDs, bounded candidate ownership, frame/reference retirement, ContextGrid and config/packet boundary. Real two-frame CPU reference 120 commits/1680 reads/480 cells exact whole ledger/IVF/recon,4 actual archived packets exact,510 coeff/9 rejection/2 real layouts, Release2/UBSan2+13 prior tests pass. Native session planned only; actual encoder/runtime P02/P03. B01 native6 physical repeat timed out original115s after first GOP, unpublished, stopped further repeats; post GPU idle, observed host load but cause unknown. Nsight package candidate discovery only. Receipt `research/hw_r3/results/hw-r3-slice04.json`; methods M06/M07. Next P02/P03 and B01 in parallel.

## HW-R3 slice 05 — native arithmetic and real bounded ready execution

P02 partial actual C++ entropy payload/state consumed by reference two-frame encoder:7642 exact symbols, full ledger/IVF/recon. P03 partial native fixed-window multithreaded ready graph and real 24 fixed inverse/SSE tasks across4 SBs/3 planes,1/2 workers on one physical core, peak2 and completion1,0,..., ordered arena commit and exact independent consumer. No scaling/codec/GPU performance claim. Release3/UBSan3+13 prior tests pass. Initial affinity rejects resolved via actual topology and per-CPU native entrypoint. B01 no new physical run, GPU idle but end host load high; thresholds pending. Receipt `research/hw_r3/results/hw-r3-slice05.json`; methods M08/M09. Next P02 native coefficient/contextual rate and key frame, P03 persistent bounded runtime and commit/event/poison.

## HW-R3 slice 06 — compact coefficient planning, persistent executor, native6 recovery

P02 partial: native compact coeff ABI independent of CPython,918 cases,17333 actual calls/158640 symbols, exact real reference outputs. P03 partial: persistent CPU workers, computed/committed dependencies, incremental ordered commit and failure poison/drain. Actual serial plus2 persistent windows each24 inverse/SSE, exact result and retirement. B01 recovered one native6 physical reference69.500s under unchanged deadline, dual decoder, both GOP ledger/IVF/recon/device counts exact Slice53. No speed, full native codec or physical overlap claim. Release4/UBSan4+13 prior tests. Thresholds still unfrozen. Receipt `research/hw_r3/results/hw-r3-slice06.json`, methods M10/M11.

## HW-R3 slice 07 — compact native candidate rate and actual entropy composition

P02 native exact LUT/compensated Rate, all32768 widths/1024 sums/918 cases; actual17333 costs,158640 planned symbols vs19389 Python rows expanded (-87.78%), native entropy7642 symbols in same actual reference encode, exact whole ledger/IVF/recon. Native CDF selection/control pending, no speed or traffic claim. P03 unchanged this slice; next actual codec consumer. B01 one more valid native6 repeat68.9996s, same exact source/build/input/outputs and counts; two fresh valid, second new attempt invalidated by shared GPU final guard, no timing sample. Release5/UBSan5+13 prior PASS. Receipt `research/hw_r3/results/hw-r3-slice07.json`, methods M12–M14.

## HW-R3 slice 08 — actual codec native asynchronous CPU frontier

P03 live root/child frontier,2598 waves/5631 groups/9758 AC candidates per arm, single/two workers exact whole ledger/IVF/recon,855 reordered waves/570 groups consumed before retirement, peak2. Logical shared ingress6578232B vs hypothetical per-candidate10684984B, not actual PCIe. Single physical core timings6.256/6.513s no acceleration. P02 unchanged; native control and device events/handles next. B01 third valid native6 repeat69.348s, three valid median69.348s range0.72116%, exact dual/GOP/counters. Other workloads/physical trace/gates pending. Release5/UBSan5+13 prior PASS. Receipt `research/hw_r3/results/hw-r3-slice08.json`, method M15.

## HW-R3 slice 09 — actual cross-SB root batches and physical CUDA trace

P03 four-SB fixed GLOBALMV root online lookahead,180 preparations/123 groups/163 AC consumed,58 root waves replaced by15 batches, max11 groups vs3, overall2598->2555, same candidates/bytes and exact whole output, no speedup. B01 real native4 CUDA capture/import/export, exact dual decode and counters,56,912 kernels/113,749 copies, activity3.879s/46.748s=8.30%, zero kernel/copy overlap, AC grid1..6 on80SM; no CPU/task attribution or thresholds. Sanitized activity archive/replay exact. Release5/UBSan5+13 prior+2 cross admission+2 interval tests pass. P02 unchanged. Receipt `research/hw_r3/results/hw-r3-slice09.json`, methods M16/M17.

## HW-R3 slice 10 — physical wide mandatory inter frontier

P03 actual opt-in wide CUDA root/split/coarse fixed GLOBALMV, 51030 preparations/36123 groups/63866 AC all consumed,19110 waves->1344, grid max63 vs6, overall56912->39146 launches,212365 AC unchanged. Two actual1080p4 exact dual/IVF/recon/ledger, bound98609552B retired. H2D slightly up, D2H unchanged, no controlled speed claim. Physical trace kernel union2.544s vs3.681s, activity5.88%, kernel/copy7456ns incidental; no deliberate overlap. P02 unchanged, B01 CPU/task and workload gates pending. Release/UBSan5 each, legacy frontier/scheduler7 each,3 wide and17 prior tests pass. Receipt `research/hw_r3/results/hw-r3-slice10.json`, methods M18/M19. Next native producer/consumer, event-backed device slots, residency and selected result handles.

## HW-R3 slice 11 — actual two-slot asynchronous CUDA frontier

P03 actual two-slot pinned async H2D/kernel/D2H/final event; host real2frame deferred transport61/61 wide batches,2769 AC, total9758 exact. V100 real4frame async1344/1344, peak2,1342 reuse,30672 preparations while outstanding;212365 AC/39146 launches/transfer bytes unchanged, device+scratch99670416B retired, exact dual/ledger/IVF/recon. Unpaired42.312s vs46.068s promising only; trace preflight blocked by other job, no measured overlap. Window drains before RD, all recon returned. P02 unchanged, B01 gates pending. 4 async+2 pinned+33 legacy fault+20 prior+7 frontier+7 scheduler+6 adaptive tests and Release/UBSan5 each pass. Receipt `research/hw_r3/results/hw-r3-slice11.json`, M20/M21. Next residency/selected handles and native control, calibrated trace.
