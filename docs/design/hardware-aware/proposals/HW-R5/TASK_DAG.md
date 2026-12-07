# HW-R5 candidate Task DAG R2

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
  X01H["X01H 真实原生 CPU 弹性执行闭环"]
  X01["X01 真实原生 CPU/GPU 异构闭环"]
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
  C02 --> X01H
  R01 --> X01H
  S02 --> X01H
  X01H --> X01
  R02 --> X01
  X01H --> S03
  X01 --> X02
  X01H --> I01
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
| B01 | 资源与吞吐测量合同 | R00 | host_then_admitted_v100 |
| S01 | 中立任务契约与硬件能力模型 | R00 | host |
| C01 | 原生 AV1 I/P Session 与语义生产基础 | R00 | host |
| C02 | AV1 语义图适配与能力注册 | C01, S01 | host |
| R01 | 独立持续执行运行时与 CPU Provider | S01 | host |
| R02 | CUDA/DMA Provider 与驻留数据空间 | S01 | host_then_admitted_v100 |
| S02 | 弹性执行图生成器 | S01 | host |
| X01H | 真实原生 CPU 弹性执行闭环 | C02, R01, S02 | host |
| X01 | 真实原生 CPU/GPU 异构闭环 | X01H, R02 | host_then_admitted_v100 |
| S03 | 运行反馈与有界在线重规划 | X01H | host |
| X02 | 跨帧并行与端到端数据驻留 | X01 | host_then_admitted_v100 |
| I01 | 原生 FFmpeg 集成 | X01H | host |
| Q01 | 资源扩展与实际吞吐寻优 | B01, S03, X02 | admitted_idle_v100 |
| A01 | 实测瓶颈定向优化 | Q01 | host_then_admitted_v100 |
| Q02 | 最终完整编码与产品验收 | Q01, A01, I01 | host_then_admitted_v100 |

## R00 — 精确集成与迁移基线

Reconcile committed PR29–32 and any eligible committed N03 state; retain exact available scoped legacy comparator, even if key-only/fixed GLOBALMV; do not wait for uncommitted N03 or infer full native motion baseline. Execute only under separately authorized frozen admission.

Acceptance: Exact SHA/tree, conflict-resolved builds and affected regressions; no uncommitted-agent overwrite.

Reuse: R4 Slice01–03 and PR29–32

## B01 — 资源与吞吐测量合同

Implement frozen measurement contract; execute reconciled scoped baseline and authorized calibration, never first establish resource permission or retrospectively define product success. Pin full native CPU comparator after C01 and actual serialized/mixed comparator after X01 when available, before Q01 evaluation.

Acceptance: Exact available baseline and calibration provenance, resource/copy/task ledger, explicit unknowns; frozen product thresholds and safe admission already authoritative. B01 does not require future full comparator to close: Q01 requires current same-workload C01/X01 comparator pin before evaluation; calibration/evaluation inputs and receipts distinct.

Reuse: R3 physical traces, R4 PR29

## S01 — 中立任务契约与硬件能力模型

Freeze neutral graph, capability, event/completion/lease and provider submission contract; own shared CMake composition and interface; host discovery/admission with no CUDA context. Implement versioned lifetime, seal/retain, atomic multi-resource credits and bounded release-progress contract.

Acceptance: Host-only executable contract, include/link boundary, versioned interfaces, no AV1 data dependency; actual retained-result score→dependent selection/gather contract tests under constrained credits, rollback, expansion seals and no early reuse. Physical capability evidence R02/X01, not a host gate.

Reuse: R4 Continuous/Residency and current CMake

## C01 — 原生 AV1 I/P Session 与语义生产基础

Complete actual native CPU closed GOP I/P Session, separate normative decisions and pure numeric operations; preserve existing controller interfaces. Do not consume or independently define neutral scheduling contracts here.

Acceptance: Actual 640x384 and 1080p 4/6-frame native CPU same-strategy exact output with fresh dual decoder, padded edges and motion; no Python runtime. C01 owns codec controller/algorithm sources, not neutral contract or scheduler. Preserve existing C ABI behavior; new I/P behavior additive versioned entry/profile or explicit compatibility approval; no silent change to legacy key-only submit.

Reuse: R4 N02/N03 and R2/R3 exact algorithms

## C02 — AV1 语义图适配与能力注册

Adapt C01 semantic producer to frozen S01 contracts; own codec graph registration, conditional expansion and commit domains, consume fixed variant descriptors; no scheduler/runtime dependency for serial graph witness.

Acceptance: Actual native codec graph fragments consumed through serial adapter with identical semantics/decisions/output; registration and exact variant eligibility proven. Not full CPU planner/runtime integration; that is X01H.

Reuse: C01 native Session and S01 contracts

## R01 — 独立持续执行运行时与 CPU Provider

Separate worker/event/lease runtime and CPU provider dispatch from codec math; initial real resource-derived workers and bounded host/pinned pools. Full scaling/SMT search in Q01.

Acceptance: Host actual numeric requests exact on two admitted CPU configurations where available; if only one, scoped host proof and defer physical-core scaling to Q01. Ownership/faults, no single-CPU performance cap, constrained credit progress tests. No V100 dependency.

Reuse: R4 S01/D01/CPU score

## R02 — CUDA/DMA Provider 与驻留数据空间

Consume frozen provider interface; own CUDA-specific driver/stream/DMA and codec CUDA adapter only; real fixed-pair score/gather and dynamically derived slots under admitted budgets. Host work independent of GPU lease; physical qualification requires exclusive admission.

Acceptance: Actual V100 exact supported score/gather, accounting and teardown, including retained score slots and dependent gather at constrained capacity, plan-derived slot/batch limits. No full cross-frame prerequisite or implicit fallback.

Reuse: PR31/32 and R2/R3 CUDA kernels

## S02 — 弹性执行图生成器

Build planner using neutral operation fixtures and existing actual numeric descriptors, not depend on final C02 graph; initial measured or conservative cost model and bounded legal alternatives.

Acceptance: Executable neutral and actual numeric descriptor tests generate legal CPU-only/mixed plans; cost, capacity, explicit transfer and dependency checks; bounded overhead. Actual full codec integration at X01, no claim from fixtures.

Reuse: R4 dependency and cost contracts

## X01H — 真实原生 CPU 弹性执行闭环

Integrate actual native Session, semantic graph, planner and runtime with CPU-only admission, using real provider; no GPU discovery context. Own host composition and compatibility tests after prerequisite source handoffs.

Acceptance: Actual native CPU 640x384 and 1080p 4/6-frame I/P via same semantic producer and generated CPU plan, exact canonical/IVF/recon and fresh dual decoders. Prove genuine resource-derived plan across admitted host configurations; one-core host scope explicit; bounded constrained frontier and no artificial drains. No mixed or physical GPU claim.

Reuse: C01/C02 and R4 CPU exact references

## X01 — 真实原生 CPU/GPU 异构闭环

Integrate actual semantic producer and planner/runtime/provider adapters; early mixed exact path using admitted primitives; no wait for final tuning.

Acceptance: Actual native two-frame mixed vertical slice first, then 1080p 4/6-frame same-strategy CPU-only/mixed exact canonical/IVF/recon and fresh dual decoders; useful work on both, legal variant and data lease accounting. Unsupported GPU ops use preplanned CPU variants, never silent fault fallback. No final residency/tuning prerequisite. Real two retained score slots with constrained credits: dependent selection/gather, exact commit, no deadlock or reuse before seal/event; physical receipts distinct from X01H.

Reuse: R4 N03/S01/D01/E02/D02

## S03 — 运行反馈与有界在线重规划

Own planner feedback, cost/plan versions and bounded replan of future work, consume neutral runtime telemetry. Host implementation and actual CPU qualification independent of V100; do not edit shared lifetime/runtime semantics. Mixed adaptation mandatory later Q01.

Acceptance: Actual CPU same semantic graph under changed admission; verify replan preserves live leases/credits and plan versions, overhead and no thrashing. Mixed physical adaptation validated at Q01, not claimed here.

Reuse: R4 continuous runtime and physical counters

## X02 — 跨帧并行与端到端数据驻留

Own codec residency adapter, multi-frame/ref/intermediate pools and reference publication; runtime changes through designated runtime owner handoff, no concurrent shared writer. Preserve reference versions/filter dependencies and future-consumer seals.

Acceptance: Actual closed GOP sustained execution, correct multi-frame reference versions, filters, event/lease accounting and no early reuse or artificial window drain. Compare actual bytes/frame, waits, overlap where eligible, FPS; beneficial admitted tradeoff or justified no-change allowed, not forced traffic reduction.

Reuse: R4 D02 resident pair and selected gather

## I01 — 原生 FFmpeg 集成

Own FFmpeg adapter sources only, consume versioned Session ABI after X01H composition; no shared build root edits without integration owner.

Acceptance: CPU path actual FFmpeg and dual decoder; final mixed integrated qualification at Q02.

Reuse: R4 I01 and Session

## Q01 — 资源扩展与实际吞吐寻优

Staged resource sweep: physical cores/SMT, GPU cap and batch/depth/stream/placement, host/pinned memory; compare actual full-codec plans.

Acceptance: Use frozen product scope/thresholds and prospective finite calibration/evaluation protocol. Require exact same-workload current CPU-only, serialized and mixed comparator pins from C01/X01 before evaluation, resource-varying mixed adaptation, actual FPS/latency/quality, eligible measured useful CPU/GPU/DMA overlap, bytes/waits/costs/memory; finite search budget, repeats, uncertainty and plateau rule fixed before evaluation. No retroactive target tuning; report near-best feasible and remaining unknowns.

Reuse: R4 B01/R3 physical methodology

## A01 — 实测瓶颈定向优化

Only remaining critical-path optimization; scalar/SIMD/ISA, CUDA fusion, data flow or control as evidenced.

Acceptance: Exact regression and controlled full-pipeline benefit or justified no-change. Remeasure affected plan using Q01 protocol within this node; no backwards live DAG edge. Material scope change uses approved DAG mutation.

Reuse: Prior validated algorithms and physical evidence

## Q02 — 最终完整编码与产品验收

Native mixed FFmpeg representative multi-GOP, independent content, admitted Q points, single-stream and separately aggregate throughput; freeze verified best policy.

Acceptance: Prospective owner-confirmed gates, exact outputs/dual decoder, resource safety and fault/compatibility, measured throughput and reproducibility; no promotion if unmet. Recheck final exact integrated HEAD and plan against the frozen protocol, independent qualification/required checks; preserve scoped evidence only where current. Revalidate chosen plan on final integrated FFmpeg comparator and held-out content. If ranking materially changes, bounded affected retest under frozen protocol; no whole-Q01 repetition or threshold changes.

Reuse: All scoped R5 evidence
