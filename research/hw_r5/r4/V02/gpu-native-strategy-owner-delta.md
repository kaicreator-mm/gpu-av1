# HW-R5 R4 — GPU-native encoding strategy owner delta

**Owner direction confirmed (2026-12-09). Affected-scope formal freeze pending.** This is not HW-R6 or R5 revision, nor a replacement scheduler. Base R4 frozen `70241bc09b5e91e66cb7d4c5a78fc1f9495c75cf`; current V02 `9abcaf1d2c1524ffa06c20f706a7ae6fe4052466`. Parent #28, task #79. ADS 4.19 unchanged.

> 解除 GPU 与 CPU 编码算法精确一致的强制要求，将 AV1 标准正确性、画质、压缩效率和高性能异构流水线作为最终验收目标。使用适合GPU，适合这款硬件的算法。

The original Product/L1 and R4 Product Delta already distinguish same-strategy exact equivalence from changed-strategy opt-in rate/quality validation. This amendment makes changed GPU-native strategy the primary optimization path after the resident-chain integration; it does not waive standard correctness or permit a lower quality floor. Preserve frozen documents and historical exact receipts; this overlay is a proposed targeted amendment, not a retroactive rewrite.

## Correctness and authority

- Reference mode: original exact CPU/GPU implementation remains available for diagnostics, regression and neutral scheduler equivalence.
- SM70 Balanced / Throughput: codec-specific strategy IDs may change motion search, candidate generation, precision, pruning, RD ranking and bitstream. No requirement to match the old CPU search, ledger or bitstream. They are candidates, not yet implemented presets. Same quality floor; no silently degraded fast mode.
- Final selected AV1 normative inverse/rounding/filter/reference reconstruction, bitstream syntax, frame order/timestamps, independent libaom/dav1d decode and own encoder reconstruction agreement stay exact. Approximate analysis must not leak into normative reference publication.
- Neutral scheduler retains exact declared graph semantics and proof-gated data lifetimes, resource caps, fail-closed execution, legal equivalent transformations. Distinct algorithm strategies are selected by codec, not misregistered as exact substitutes or encoded into neutral rules.
- Keep current resource ceiling (GPU+scratch min(14 GiB, free-1 GiB), host RSS including pinned min(48 GiB, available-8 GiB), initial pinned <=1 GiB, no active swap, 128 MiB/2 GiB regression), V100 qualification and existing ABI. No new permission, no jump-host build.

## Affected acceptance only

| Task | Change |
|---|---|
| V02 | Actual generated plan and native mixed I/P encoder; integrate already verified resident chain, publish RD-ready eligible candidate data and exact normative recon; opt-in GPU-native semantic strategy may differ from CPU. Actual faults/decoder checks and generated plan evidence mandatory. |
| V03 | Full real-video native/FFmpeg, matched rate/quality plus prospective finite end-to-end throughput evaluation; same-strategy CPU/serial/mixed remains where supported. Report missing comparator, not invented equivalence. Independent inputs required for final claim. |
| V04 | Exact-SHA independent cumulative holdout with standard/decoder reconstruction exact, rate/quality and sustained throughput beyond noise, compatibility and safety. No cross-strategy IVF equality gate. No release/default promotion on missing evidence. |

Existing DAG nodes/dependencies and approved write scopes remain; V02->V03->V04. Any actual shared-path write remains serialized and authorized. No new task issue for each optimization.

## Implementation priority

1. **P0 — actual consumer integration.** Use existing `resident-chain-sm70.cu`, coordinate reference, packed result and generic generated execution. RD-ready eligible pixels/metadata, selected normative publication; no more unrelated standalone witnesses.
2. **P0 — GPU-native search.** Compare bounded independent candidate projection (FP16 input/FP32 accumulation, Tensor Core if actual shape/layout supports it), coarse-to-fine motion and adaptive candidate pruning, exact shortlist/refinement. Reuse historical slice40/48/49 results and preserve failures. Sequential residual projection is not automatically equivalent to one GEMM; treat parallel projection as new strategy, measure quality/rate. No Tensor Core speed claim until physical measurement.
3. **P0 — pipeline.** Shared source/reference residency and bounded rolling frames; independent closed GOPs 1/2/4, common CUDA context and allocator, unified credits and real asynchronous CPU/GPU/DMA overlap, ordered publication. Use real media `/home/cc/media`; GDS optional, not a dependency.
4. **P1 — measured hardware hot spots.** Shape-specific SM70 codegen, warp operations, coalesced layout, register/shared-memory tradeoffs, direct PTX where warranted. SASS is not main work.

## Rate/quality/throughput protocol

Reference Q208 remains. Pin a bounded calibration/holdout protocol using existing B01/Q01 rules **before** experiments; historical Q144/Q176/Q224 may seed rate points, not a new approved target. Same source, GOP policy, bit depth/geometry, input frames, hardware and resource budget for matched comparisons. Report PSNR per plane and per frame, SSIM, VMAF if available, actual bitstream bitrate/bytes, rate-quality curves and BD-rate only on valid overlap with sufficient points. Report clip-level and worst/tail outcomes; no average-only concealment. Compare matched quality bitrate and matched rate quality; equal Q index is not equivalent quality or rate. Preserve no-quality-degradation floor and >=1 FPS native 1080p engineering milestone; no new numerical quality loss allowance or 30 FPS SLA. Record single-session full-process FPS, latency, separately aggregate throughput, actual resource/movement, uncertainty and no-change baseline. Keep failed paths. If quality/rate comparison cannot substantiate preservation of floor, HOLD promotion.

## Reuse and governance

See adjacent machine-readable delta for historical exact paths and measured limitations. In particular prior half-precision and coarse-to-fine experiments are not new proof, and last resident chain has 114660 exact region checks but is not RD-ready/native integrated. No implementation or physical qualification claimed in this commit. One affected-scope independent material review and controller freeze/readback are pending under existing ADS 4.19; inherit accepted design/evidence, do not repeat earlier reviews or experiments. Existing admitted reference integration may proceed; changed-strategy qualification/dispatch follows freeze. No V03 early admission.
