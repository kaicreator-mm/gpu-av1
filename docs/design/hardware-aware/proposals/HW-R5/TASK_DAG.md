# HW-R5 candidate Task DAG R1

Status: PROPOSED_NOT_ACTIVE. JSON is candidate source of truth.

```mermaid
flowchart TD
  R00["R00 精确集成与迁移基线"]
  B01["B01 资源与吞吐测量合同"]
  S01["S01 中立任务契约与硬件能力模型"]
  C01["C01 原生 AV1 I/P Session 与语义生产基础"]
  C02["C02 AV1 语义图适配与能力注册"]
  R01["R01 独立持续执行运行时与 CPU Provider"]
  R02["R02 CUDA/DMA Provider 与驻留数据空间"]
  S02["S02 弹性执行图生成器"]
  X01["X01 真实原生异构编码纵向闭环"]
  S03["S03 运行反馈与有界在线重规划"]
  X02["X02 跨帧并行与端到端数据驻留"]
  I01["I01 原生 FFmpeg 集成"]
  Q01["Q01 资源扩展与实际吞吐寻优"]
  A01["A01 实测瓶颈定向优化"]
  Q02["Q02 最终完整编码与产品验收"]
  R00 --> B01
  R00 --> S01
  R00 --> C01
  C01 --> C02
  S01 --> C02
  S01 --> R01
  S01 --> R02
  S01 --> S02
  C02 --> X01
  R01 --> X01
  R02 --> X01
  S02 --> X01
  X01 --> S03
  X01 --> X02
  C01 --> I01
  B01 --> Q01
  S03 --> Q01
  X02 --> Q01
  Q01 --> A01
  Q01 --> Q02
  A01 --> Q02
  I01 --> Q02
```

| ID | Task | Depends on | Environment |
|---|---|---|---|
| R00 | 精确集成与迁移基线 | — | host |
| B01 | 资源与吞吐测量合同 | R00 | host_then_idle_v100 |
| S01 | 中立任务契约与硬件能力模型 | R00 | host_then_idle_v100 |
| C01 | 原生 AV1 I/P Session 与语义生产基础 | R00 | host |
| C02 | AV1 语义图适配与能力注册 | C01, S01 | host |
| R01 | 独立持续执行运行时与 CPU Provider | S01 | host_then_idle_v100 |
| R02 | CUDA/DMA Provider 与驻留数据空间 | S01 | host_then_idle_v100 |
| S02 | 弹性执行图生成器 | S01 | host |
| X01 | 真实原生异构编码纵向闭环 | C02, R01, R02, S02 | host_then_idle_v100 |
| S03 | 运行反馈与有界在线重规划 | X01 | host_then_idle_v100 |
| X02 | 跨帧并行与端到端数据驻留 | X01 | host_then_idle_v100 |
| I01 | 原生 FFmpeg 集成 | C01 | host_then_idle_v100 |
| Q01 | 资源扩展与实际吞吐寻优 | B01, S03, X02 | idle_v100 |
| A01 | 实测瓶颈定向优化 | Q01 | host_then_idle_v100 |
| Q02 | 最终完整编码与产品验收 | Q01, A01, I01 | host_then_idle_v100 |

## R00 — 精确集成与迁移基线

Reconcile committed N03 and PR29–32 in dependency order, preserve R4 historical receipts and existing ABI/build; no unrelated moves.

Acceptance: Exact SHA/tree, conflict-resolved builds and affected regressions; no uncommitted-agent overwrite.

Reuse: R4 Slice01–03 and PR29–32

## B01 — 资源与吞吐测量合同

Prepare resource/measurement protocol in parallel; execute pinned baseline on reconciled R00. Freeze workload, comparator, accuracy, throughput/latency limits, resource admission and stopping rule prospectively before performance qualification; record measured costs and unknowns.

Acceptance: Actual resource-varying baselines, paired timing, resource/copy/task accounting, explicit unknowns and owner-confirmed numerical gates before qualification.

Reuse: R3 physical traces, R4 PR29

## S01 — 中立任务契约与硬件能力模型

Minimal typed TaskGraph/DataHandle/Capability/ResourceGraph contracts; discovery vs admission; dependency split.

Acceptance: Generic scheduler/runtime do not link/include AV1 data/codec; actual codec operation registration, legal variants, admitted hardware profile and ABI regression. Shared contract ownership and versioned compatibility frozen for parallel consumers; executable link/include boundary check.

Reuse: R4 Continuous/Residency and current CMake

## C01 — 原生 AV1 I/P Session 与语义生产基础

Complete actual native CPU closed GOP I/P Session, separate normative decisions and pure numeric operations; preserve existing controller interfaces. Do not consume or independently define neutral scheduling contracts here.

Acceptance: Actual 640x384 and 1080p 4/6-frame native CPU same-strategy exact output with fresh dual decoder, padded edges and motion; no Python runtime. C01 owns codec controller/algorithm sources, not neutral contract or scheduler.

Reuse: R4 N02/N03 and R2/R3 exact algorithms

## C02 — AV1 语义图适配与能力注册

Integrate actual native controller with frozen neutral contracts via codec graph adapters; register exact variants, conditional dependencies, commit domains, legal split/batch ranges and data versions. Keep controller semantics unchanged.

Acceptance: Real codec graph fragments and native CPU encoding consume common contract; identical decisions/output, independent scheduler build; no hardcoded hardware placement in graph producer. Adapter-only write set, no mutation of S01 contract without approved change.

Reuse: C01 native Session and S01 contracts

## R01 — 独立持续执行运行时与 CPU Provider

Separate worker/event/lease runtime and CPU provider dispatch from codec math; initial real resource-derived workers and bounded host/pinned pools. Full scaling/SMT search in Q01.

Acceptance: Actual numeric requests on at least two admitted CPU configurations where available, exact results, ownership/faults, no one-CPU performance restriction. No complete scaling plateau prerequisite for X01.

Reuse: R4 S01/D01/CPU score

## R02 — CUDA/DMA Provider 与驻留数据空间

Generic driver/event/DMA primitives, codec adapters with current fixed-pair exact score and selected gather; resource-derived bounded slots/batches and physical leases sufficient for initial mixed integration. Persistent multi-frame pools/direct reference update belong to X02.

Acceptance: Actual V100 exact supported numeric score/gather and cleanup; plan changes slot/batch cap within admitted envelope; physical byte/lease accounting. No full cross-frame or padded/fractional GPU coverage prerequisite for X01: explicit legal CPU variants for unsupported operations.

Reuse: PR31/32 and R2/R3 CUDA kernels

## S02 — 弹性执行图生成器

Build planner using neutral operation fixtures and existing actual numeric descriptors, not depend on final C02 graph; initial measured or conservative cost model and bounded legal alternatives.

Acceptance: Executable neutral and actual numeric descriptor tests generate legal CPU-only/mixed plans; cost, capacity, explicit transfer and dependency checks; bounded overhead. Actual full codec integration at X01, no claim from fixtures.

Reuse: R4 dependency and cost contracts

## X01 — 真实原生异构编码纵向闭环

Integrate actual semantic producer and planner/runtime/provider adapters; early mixed exact path using admitted primitives; no wait for final tuning.

Acceptance: Actual native two-frame mixed vertical slice first, then 1080p 4/6-frame same-strategy CPU-only/mixed exact canonical/IVF/recon and fresh dual decoders; useful work on both, legal variant and data lease accounting. Unsupported GPU ops use preplanned CPU variants, never silent fault fallback. No final residency/tuning prerequisite.

Reuse: R4 N03/S01/D01/E02/D02

## S03 — 运行反馈与有界在线重规划

Calibrate real task/copy cost, critical path and resource pressure, adjust unsubmitted frontier and safe epoch plans, eliminate unnecessary head blocking. Publish resource/plan version; preserve already submitted work and data versions; resource loss drains or fail-closes per contract. Scheduler overhead and replan count observable.

Acceptance: Actual same semantic codec graph runs with different resource admissions and runtime adaptation; exact output, no in-flight migration, bounded planner overhead and no thrashing.

Reuse: R4 continuous runtime and physical counters

## X02 — 跨帧并行与端到端数据驻留

Persistent multi-frame/ref/intermediate pools, real producer/consumer-driven frame and block concurrency, overlapped DMA/compute, direct selected reconstruction publication. Includes GPU padded geometry/fractional prediction only where qualified and beneficial; direct device reference publication with exact filter dependencies or explicit transfer.

Acceptance: Actual closed GOP sustained execution, useful overlap and reference reuse, real bytes/frame and wait reduction, exact output; no artificial window drain. Compare same-strategy baseline; physical overlap only where eligible and measured. No requirement to force overlap that degrades throughput.

Reuse: R4 D02 resident pair and selected gather

## I01 — 原生 FFmpeg 集成

Native ABI adapter and actual multi-GOP FFmpeg path, ownership, timestamps, flush and errors.

Acceptance: CPU path actual FFmpeg and dual decoder; final mixed integrated qualification at Q02.

Reuse: R4 I01 and Session

## Q01 — 资源扩展与实际吞吐寻优

Staged resource sweep: physical cores/SMT, GPU cap and batch/depth/stream/placement, host/pinned memory; compare actual full-codec plans.

Acceptance: Pinned paired actual FPS/latency/exactness, useful CPU/GPU/DMA overlap, bytes, waits, costs and memory; find near-best tested feasible configuration, report residual bottleneck and unknowns. Prospectively freeze finite candidate budget, repeat count, uncertainty rule, minimum meaningful improvement and plateau criterion; report tested configurations and confidence, no global optimum claim.

Reuse: R4 B01/R3 physical methodology

## A01 — 实测瓶颈定向优化

Only remaining critical-path optimization; scalar/SIMD/ISA, CUDA fusion, data flow or control as evidenced.

Acceptance: Exact regression and controlled full-pipeline benefit or justified no-change. Remeasure affected plan using Q01 protocol within this node; no backwards live DAG edge. Material scope change uses approved DAG mutation.

Reuse: Prior validated algorithms and physical evidence

## Q02 — 最终完整编码与产品验收

Native mixed FFmpeg representative multi-GOP, independent content, admitted Q points, single-stream and separately aggregate throughput; freeze verified best policy.

Acceptance: Prospective owner-confirmed gates, exact outputs/dual decoder, resource safety and fault/compatibility, measured throughput and reproducibility; no promotion if unmet. Recheck final exact integrated HEAD and plan against the frozen protocol, independent qualification/required checks; preserve scoped evidence only where current.

Reuse: All scoped R5 evidence
