# Follow-up optimization roadmap — proposed, not activated

Goal: improve useful end-to-end AV1 encoding throughput on V100 SM70 while retaining AV1 conformance, original quality gates and native CPU fallback. R9 stays 13/13 scoped closed; #188 remains NOT_READY. Do not activate R10 or spend formal 54 encodes from this document.

## Prioritized work
| ID | Priority | Proposed change | Evidence and exit |
|---|---|---|---|
| O01 | P0 | Reproducible private live build: ordered patches, generated headers, PTX, artifact manifest, native and direct admitted CLI smoke | Existing one-command full live rebuild and direct admitted CLI gap; clean build, exact short streams, configured tests, no stale artifacts |
| O02 | P0 | Picture/reference-epoch resident arenas and GPU-side pyramid; share legal read-only source/reference across segment owners | HME cold penalty and repeated frame transfers; prove retain/release, version, bounded VRAM, same-work upload bytes and reuse count |
| O03 | P0 | Ready graph at segment/SB granularity, asynchronous continuation instead of per-search blocking | Native groups four and live joint waves zero; prove legal dependency graph, native fallback, actual mixed readiness, reduced caller wait |
| O04 | P1 | GPU-native ME search using coarse-to-fine candidate generation, shared tiles, warp reductions and fused SAD/MV selection | Resident HME positive only on large Misty capture; compare actual ready shape against AVX2, not artificial 255-window batch alone |
| O05 | P1 | Keep prediction/residual/transform/quant/reconstruction intermediates resident across legal SB/TXB chain; return only required decision/context data | RDOQ packing exceeds CPU service; avoid standalone per-TXB transfers; preserve within-block dependencies and reconstruction/reference correctness |
| O06 | P1 | Bounded multi-picture/GOP pipeline with lookahead and backpressure; CPU entropy/control overlapped with GPU compute | Independent mixed replay positive but native joint waves absent; measure actual overlap, critical path, memory and quality; do not split dependent GOPs blindly |
| O07 | P1 | Simple calibrated CPU/GPU routing by ready work, residency and queue pressure; no second scheduler | Native default until same-work benefit, no arbitrary threshold tuning |
| O08 | P1 | Matched actual video validation and candidate decision | End-to-end >=1.10x diagnostic target, original quality gates, independent decode, resource cleanup; stop negative route before formal qualification |
| O09 | P2 | Further hardware tuning: SM70 occupancy, memory coalescing, pinned staging, CUDA event profiling, graph replay if justified | Only after actual critical-path evidence; no speculative PTX/SASS rewrite |

Dependencies: O01 enables reproducibility; O02 and O03 can proceed in parallel on separate private trees; O04 depends on O02/O03; O05 can explore independently but integration requires O02/O03; O06 depends on validated legal readiness; O07 consumes measured O04/O05/O06; O08 follows candidate integration; O09 is conditional, not mandatory. This is a proposed work order, not a frozen DAG.

## Architecture direction
Keep SVT as correctness/reference and CPU control plane, R8 as shared scheduler. Introduce a versioned resident picture/plane/pyramid store with explicit readers and bounded credits. Build device work descriptors from legal ready native stages, not from arbitrary queue inventory. Device completion publishes only the results required by the next consumer. Use GPU-friendly algorithms where they preserve AV1 and measured quality, rather than forcing CPU/GPU algorithm identity; initially keep exact reference mode for diagnosis. Do not move entropy coding or all mode decisions until profiling shows material benefit. For independent closed GOP parallelism, account for lookahead, reference reset, compression loss and output ordering.

## Measurement and stopping rules
Use matched source, preset, CRF, threads and actual work; compare optimized native AVX2 and proposed device path. Record process wall, encoder wall, decode separately; bytes transferred by stage, cache hits, actual ready sizes, caller wait, event timing where available, peak VRAM, CPU/GPU utilization and terminal ledger. GPU occupancy alone is not a goal. First use BBB/Misty existing nonholdout captures; then add Bigora and longer real clips only for materially changed candidates. Keep formal holdout untouched. Proposed local milestone: show reduction of same-work transfer and synchronization plus positive service benefit at actual legal shape before costly full runs. Diagnostic target remains 1.10x end-to-end, Y-PSNR loss <=0.5 dB, bytes increase <=5%, no new aligned frame loss >2 dB; these do not replace #188 original formal matched-quality/BD-rate gates. Stop if no plausible measured critical-path gain after the architectural change. Preserve all failed attempts and exact provenance.

V100 16GB: use simple shared/project admission, bounded buffers, CPU-only work while busy; no high-load work on relay. Avoid new infrastructure, unnecessary review and repeated known-negative tests. No new implementation, benchmark or authorization claimed here.
