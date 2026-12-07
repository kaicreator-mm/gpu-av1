# HW-R4 D02 — physical pair residency and selected reconstruction

Base E02 2641e5ed1edae7c17264691868a42a7359d4c31f, stacked on PR31.
Native provider admits an immutable source/reference YUV420 pair,
640x384 or 1920x1080 visible geometry, once at an explicit synchronous
epoch boundary. Actual device allocations are registered as separate
DataId replicas and published only after upload completion. Per-batch
read leases retire at score completion. This scoped path supports
bounded integer-position source/reference crops, Q208 TX16/32/64
sparse coefficients, not fractional prediction or padded edge blocks.

New SM70 adaptive_resident_pair uses the existing score_group
arithmetic, 8-word descriptors with source/reference offsets and
strides, packed 12-byte summaries, and separate device recon storage.
adaptive_select_recon gathers at most one chosen successful candidate
per group (or skips a group), using a separate descriptor-driven kernel.
The slot is retained through summary consumption and selection event,
so delayed selection never observes a recycled reconstruction.
Both operations use existing nonblocking streams and final events.
No pixel upload per group and no full candidate reconstruction download.
The selected output is independently owned after retirement.
Two bounded slots; aggregate device plus scratch bound enforced.
No Python in runtime. NVRTC 12.4 compiler only.

## Physical evidence
Same 64 groups of real 1080p source/reference crops with differing
integer positions, repeated 64 times to isolate transfer behavior
at fixed pair residency; 8192 candidates per mode, 4096 chosen by
minimum SSE with deterministic tie break, no claim of actual RD or
encoding decisions. 128 baseline and 128 resident score batches,
plus 128 selection kernels. All baseline candidate recon/SSE and
all resident summaries/selected pixels exact to native CPU oracle.
Final rolling test refills first available slot without per-round
drain, 251 slot-pressure observations, peak two external events,
three live tasks; one final drain. Prior two-batch drain test also
exact and identical traffic/output. No physical overlap trace.

| physical payload bytes | full transport | resident selected |
|---|---:|---:|
| H2D including pair upload | 13795328 | 7089152 |
| D2H | 13205504 | 6651904 |
| total H2D+D2H | 27000832 | 13741056 |
| sentinel device writes | 13205504 | 98304 |

Resident H2D includes 6220800 B pair upload; D2H includes 98304 B
summary and 6553600 B selected pixels. Device 7543808 B, pinned
1060864 B, conservative scratch 4227584 B; device+scratch
11771392 B, below 128 MiB. Device cleanup errors zero and final
V100 0 MiB / 0%, no compute apps. Cooperative project lock plus
idle preflight; no claim of system-wide reservation. Host Release
8/8. Same newly compiled module also passes prior E02 164 candidate
physical replay with both historical exact output files.

## D02-M01 — retain operands and candidates until the real consumer
A descriptor-only launch is valuable only when transfer accounting
includes the original frame uploads, all summary/selection metadata,
and selected pixel downloads. Separate arithmetic from selection and
keep the candidate handle live until the consumer finishes. The
whole-frame upload is amortized over many numeric requests, not free;
small workloads may not benefit. Selection introduces an additional
kernel and causal round trip, so byte savings do not establish wall
time improvement. Use rolling slot admission rather than artificial
whole-window barriers; measure physical activity and full-codec
throughput before promoting. Reuse verified arithmetic and compare
every output to a pinned oracle when modifying data layout.

## Limits
Fixed integer crops, repeated same pair, no actual codec integration,
no fractional motion, no padded 1088 edges, no across-epoch frame
reuse/async epoch upload, no selected recon written directly into a
device-resident next reference, no physical timeline/FPS or product
gate. Not the proposed 80% whole-codec transfer target. Native
fault-injection/sanitizer remain outstanding. Initial source assembly
failed before NVRTC due to missing unrelated CDF fixture; compiled
source via extraction of existing pure cuda_source function without
importing codec. Corrected a transient uncompiled source edit before
successful NVRTC. N03 parallel uncommitted working tree not touched;
stacked branch not merged. D01/D02/E02/S01 partial, no node closure.
