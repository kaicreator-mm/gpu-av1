# Hardware-aware implementation Task DAG R1

Authoritative machine-readable DAG: TASK_DAG.json. Parent #28. Preserve existing mainline work. Dependencies apply to full-node completion; runnable slices and preparations can overlap. No extra review gate.

| Task | Dependencies | Environment | Acceptance |
|---|---|---|---|
| HW01 Hardware profile and stage measurement | — | offline_then_v100 | CPU capabilities, stage timings and reproducible baseline; device trace qualification pending |
| HW02 AV1 operation and dependency contracts | HW01 | offline | pure request identity, ordered commit and reusable G05 invariants; actual task frontier |
| HW03 Algorithm registry and qualification | HW02 | offline | scalar/AVX2/SM70 variant requirements, exact vs strategy, evidence scope |
| HW04 Hardware-aware bounded scheduler and cost model | HW03 | offline | actual dispatch, ready frontier and memory bound; measured-cost selection |
| HW05 CPU SIMD and native algorithm specialization | HW03 | offline | SSE/SAD then measured projection/entropy hot spots; exact parity |
| HW06 SM70 sparse transform and Warp specialization | HW03 | offline_then_v100 | size-specific TX16/32 first, exact integer semantics, compile/resource inspection |
| HW07 SM70 dependency-safe batching and fusion | HW04, HW06 | offline_then_v100 | batch independent requests; fewer launches, no early commit |
| HW08 Resident frame data and asynchronous pipeline | HW07 | offline_then_v100 | bounded device memory, epochs, transfer/overlap and cleanup |
| HW09 Physical V100 qualification and tuning boundaries | HW01, HW05, HW08 | v100 | prepared transaction delta, baseline and each substantive variant; ABBA and timeline |
| HW10 Native 1080p, real video, quality and throughput | HW09 | v100 | actual geometry/multi-GOP, RC, standard decoder, quality and speed |
| HW11 FFmpeg integration and delivery | HW10 | offline_then_v100 | usable integration, reproducibility and cumulative acceptance |

## Execution order

1. First vertical slice HW01–05: runtime CPU capability detection, exact byte SSE operation registry and dispatch, AVX2 implementation, CPU codec parity; stage measurement hooks.
2. In parallel offline: HW02 ready frontier, HW06 SM70 sparse variants and HW07 bounded batching; maintain deterministic reference commit.
3. HW08 residency; when GPU idle perform incremental HW09 evidence including previous prepared transaction. Do not wait for every offline node before testing a useful slice.
4. HW10 real 1080p, multi-GOP, RC and video quality; HW11 FFmpeg. Geometry/RC/interface preparation may proceed earlier.

No node is complete merely because a design or emulated GPU test exists. See the versioned execution receipts for partial statuses.

## Slice 01 implementation progress

- HW01: partial: CPU ISA and affinity; compact host stage and device-event hooks; full topology and physical timeline pending.
- HW02: partial: byte SSE operation semantic contract; candidate identities, dependency frontier and ordered commit migration pending.
- HW03: partial: extensible exact operation/variant registry; CPU reference and opt-in AVX2; SM70 and measured qualification pending.
- HW04: partial: one operation actual eligibility dispatch; cost model and dependency-safe bounded batch scheduler pending.
- HW05: partial: AVX2 byte SSE, native microbenchmark and full CPU codec parity; further SIMD kernels pending.

HW06–HW11 remain pending under HW-R1. Prior validated codec remains baseline, not a new qualification. Evidence: research/g06i/results/hw-r1-slice01.json. Next implement actual pure candidate identities and dependency-ready batching, then SM70 size specialization. Physical V100 timing remains deferred until idle.

## Slice 02 implementation progress

- HW01: partial: stage timing supports compact and frontier event paths; physical timeline and topology pending.
- HW02: partial: immutable root-plane numeric requests with frame/leaf/qindex/plane/ordinal and exact pixel/coeff snapshots; ordered scoring/commit unchanged; child/cross-leaf dependency graph pending.
- HW04: partial: actual bounded ready root-plane batches, max 3 groups/6 candidates; explicit experimental policy, hardware cost model and broader ready frontier pending.
- HW07: partial: mixed-size shared-group CUDA ABI and actual root-plane dispatch, 980 fewer requests in host-emulated I/P; physical execution, SM70 size variants and broader fusion pending.

Evidence: research/g06i/results/hw-r1-slice02.json. HW06 remains pending; HW07 partial runnable slice is allowed before HW06 full acceptance. Next HW06 size-specific sparse kernels, then extend pure inter subtransform readiness and measured-cost policy. Keep physical verification for idle V100.
