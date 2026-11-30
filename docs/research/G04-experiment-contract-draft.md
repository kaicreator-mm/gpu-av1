# G04 preliminary experiment contracts — X03–X07
State: DRAFT, pending G05 independent oracle and G07 architecture selection. This document authorizes no execution. See wave 1 and wave 2 evidence.

## Common protocol
Freeze input hashes, source revisions, build flags, algorithm parameters, supported feature profile, CPU/GPU and driver, independent oracle expected values before implementation comparison. Distinguish model-only, CPU simulation, CUDA compile, GPU actual and end-to-end encode. Each variant reports correctness, elapsed time, candidate count, scratch bytes, PCIe bytes, and stage time; only compare identical work or explicitly measure RD/quality differences. Use at least 3 timed repeats after warmup, median/range, no hidden fallback. All failures retained. Test one stream, then multiple independent streams separately. No speed claim from CPU simulation.
 
## X03 — bounded partition search / exact-context RDO
Variants: serial exhaustive tiny legal tree oracle; greedy; surrogate top-K plus full private replay; sparse overlay replay. Freeze candidate IDs and tie key; same candidate universe for recall/regret. Cases: constant image, checkerboard, strong edge, chroma-only edge, repeated texture, forced edge partition, sibling-dependent prediction, repeated-context tokens, identical cost ties, overflow and exhausted budget. Sweep K=1/2/4/8/16 and mode shortlist 4/8/16; reserve a legal fallback before expansion. Count all proposals, valid and rejected, exact evaluations, candidate regret (Jchosen-Joracle), top-K recall, state bytes and rollback. Exactness: when given same ordered candidate list and same cost convention, full-copy and overlay must match winning syntax, reconstruction, final semantic/CDF state and cost; zero mismatch. Tiny oracle must use separate implementation and independently specified vectors, not GPU output as expectation. Approximation error is a research outcome, not a conformance failure unless emitted syntax/recon invalid.

## X04 — exact commit ownership and dispatch
Compare B (CPU commit and GPU candidate batches), C1 GPU full-copy, C2 GPU sparse overlays; first single-tile ordered commit, then multiple legal tiles or independent streams. Use generation/epoch assertions and randomized ready order; inject stale ref, losing candidate write, queue overflow, repeated token, no legal candidate and cancellation. Validate no partial publication or stale state, no hangs and deterministic fixed-config output. Device-local worker must prove bounded progress given actual occupancy; no cross-CTA spin dependency. Measure event/launch/copy timings, per-SB service and tail, ready-frontier width and GPU/CPU idle. Report CPU entropy stage separately.
 
## X05 — Tensor Core scoring
Integer SAD and SSD baseline, FP16/FP32 WMMA SSD, heuristic, optional CNN (training separately approved; dataset split/license required). Generate identical candidate patches, compare ranking against exact SSD and then exact RD separately; do not compare SAD as though it were SSD. Include packing, norm, matrix padding, reranking and top-K. Near tie and high magnitude stress; include exact integer tie ordering and fallback. Reject variant if no Pareto benefit in throughput/recall/quality after overhead. No tensor core use for required normative integer recon.
 
## X06 — entropy and context service
Independent scalar symbol/CDF oracle derived from approved spec; tests repeated rows, counter thresholds 15/16/31/32, alphabet sizes 2 and legal maxima, boundary symbols, frozen and adaptive modes, tile start/end, frame-end context selection, termination/carry, malformed tokens. Compare CPU reference vs GPU candidate CDF transition for exact same input; zero CDF/state mismatch. Full tile stream writer must decode with independent decoders and exact recon. Separate R1 fractional estimate vs R2 coder state replay vs actual completed tile bits. Never treat a local prefix byte count as finalized bit cost. Measure symbols/s and critical path; GPU entropy serialization optional only if actual gain at matched quality. No CABAC or ANS substitution.

## X07 — bounded resident scheduling
Compare CPU round-trip per SB, host graph batching, GPU-local bounded worker; distinguish kernel service from end-to-end time. Test reference slot reuse, late readers, queue capacity, cancellation, allocation failure, invalid epoch, long stream and independent sessions. Check explicit synchronization on Volta, compute-sanitizer and resource cleanup in actual GPU phase. Unsupported feature or resource shortage must fail closed or use explicit separately reported fallback. No device-wide barrier in noncooperative grid.

## Analytical feasibility (not measured)
4K 3840x2160, 64x64 SB grid = 60*34=2040; 60 fps needs 122400 SB/s. Single ordered frontier requires average aggregate service <=8.17 us/SB; 1080p grid 30*17=510 at 60 fps needs <=32.68 us/SB. This does not imply launch or tile independence, and includes all critical work. Parallel tile or stream throughput may hide latency but cannot reduce dependency chain arbitrarily.
Assumed scratch illustration: per candidate SB 6144 bytes 8-bit 4:2:0 reconstruction + 24576 bytes int32 coefficients (one coefficient per sample, conservative storage illustration) + 8192 bytes context/metadata placeholder = 38912 bytes. If all 2040 SBs have K candidates resident simultaneously, memory alone is:
| K | MiB scratch only |
|---:|---:|
| 1 | 75.7 |
| 2 | 151.4 |
| 4 | 302.8 |
| 8 | 605.6 |
| 16 | 1211.3 |
| 32 | 2422.5 |
This is not a bound for actual codec allocation: pitch, halos, private CDF full-copy, alignment, intermediate buffers, reference pools and queues excluded. Cap in-flight regions W, not whole frame count. With W=32,K=8 illustrative scratch=9.5 MiB; actual size must be instrumented. Limit W by readiness, memory and SM resources; do not maximize occupancy at cost of spills. Preflight checked arithmetic for every buffer and explicit byte caps; no unbounded speculative growth.
 
## Decision gates
G05 independent reviewer checks spec mapping, test coverage, cost convention, snapshot state completeness, baseline, resource/progress and experiment eligibility. X03–X07 not executed until approved. G07 compare A/B/C against correctness, matched-quality and critical path, select or redesign; no automatic C promotion. Separate code correctness from research feasibility. Source corpus is incomplete; no patent/novelty claim.
