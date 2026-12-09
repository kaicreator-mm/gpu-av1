# HW-R5 R4 V02 — SM70 shared prediction input qualification

Status: scoped actual data sharing and correctness PASS; throughput HOLD. R4 unchanged, V02 remains open. Existing defaults retained.

Source 4e62fd609a57997cd8c1301b00d7ae81a59044a6; tested native tree a14e7645f5c791968d6c8bc7a500710ead35da52; raw evidence 334b75394b02ad9b297e2e13e284916e9e41e298 (sm70-shared-real-small-raw.json and sm70-shared-real-hd-raw.json). New opt-in SM70 implementation 7314, immutable per-batch packed input version: 20-byte descriptors with byte offsets, shape-sized dense int16 coefficients and exact byte-content interned prediction pool. Existing fused arithmetic reused via templated input view, output ABI unchanged. Host validates offsets and extents; plan uses actual packed byte size; persistent backing admission covers maximum packed size. Dedup compares complete byte strings, not hashes. No generic planner changes; no cross-batch or frame-wide resident input, no automatic route selection, no async overlap. This is a batch-local shared data layout; padding removal contributes most of measured traffic savings, not dedup alone.

Actual V100 job job_01M9CQXCKP00XW030QTSF95FNS exit 0, evidence /home/cc/build/hw-r5-r4-o04.szjiV4/v02-shared-validation.kVgME2. Exact source native tree and pinned CPU algorithm/input hashes verified. NVRTC 12.4 source SHA256 f01043afc6da853acfaf19b08813858e6ea1fe7a164bb1ae7db76db5d57a44d9, cubin SHA256 74719cf161cb97df410d43455be4fa0630a55a2b2248acde9bc2ed3c9d1871af, 7055016 bytes. Both geometries use previously qualified real frame pairs, not new media. Three rotated rounds of five arms CPU, SM70 fixed single, shared single, fixed 4-SB, shared 4-SB. 30/30 actual encodes exact frozen IVF/YUV/ledger/proposal/tile and key artifacts, 20 fresh exact libaom/dav1d decodes. 56/56 owned and 58/58 integrated CTest passed. Shared route retains full independent CPU status/reconstruction oracle; actual first group launch fault passes, no partial GOP, quiescent, retry rejected, zero completed inverse batches, four allocations/frees. Swap unchanged; follow-up GPU 0 MiB/0%, no compute apps. No new standalone malformed-descriptor suite.

| Geometry | Arm | Encoder median ms | Checked inverse executor median ms | H2D bytes | D2H bytes | Launches | Exact shared prediction hits | Shared prediction bytes saved |
|---|---|---:|---:|---:|---:|---:|---:|---:|
|640x384|CPU|108.540|n/a|0|0|0|0|0|
|640x384|fixed single|151.326|12.700|5577336|3718224|24|0|0|
|640x384|shared single|151.781|12.759|1311176|3718224|24|526|395776|
|640x384|fixed 4-SB|159.687|8.429|5577336|3718224|12|0|0|
|640x384|shared 4-SB|162.984|8.324|1310920|3718224|12|527|396032|
|1920x1080|CPU|727.398|n/a|0|0|0|0|0|
|1920x1080|fixed single|905.407|84.717|34892208|23261472|167|0|0|
|1920x1080|shared single|904.828|84.520|8267984|23261472|167|3330|2505984|
|1920x1080|fixed 4-SB|975.177|44.563|34892208|23261472|51|0|0|
|1920x1080|shared 4-SB|974.267|43.516|8244688|23261472|51|3364|2529280|

HD shared single vs fixed single H2D -76.30%, total DMA -45.78%, encoder -0.064% (no material improvement). HD 4-SB shared vs fixed 4-SB -0.093%; grouped shared remains slower than shared single. Phase counters HD fixed single / shared single / shared 4-SB, median ms: planner 9.680/9.577/3.173; host narrow expansion 14.814/14.799/21.040 (included in checked executor, do not double count); CPU oracle 86.597/86.543/86.242; explicit shared pack n/a/4.127/4.300 (fixed arm packing not separately timed). These counters do not exhaust encoder time, not kernel-only profiling or sustained full-process FPS.

Experience: actual sharing is useful but byte reduction alone is not throughput. Next prioritize eliminate full-width host output expansion and input draft construction; introduce shape-sized result views at codec consumption boundary; then frame/plane residency with actual offsets and GPU candidate preparation, and bounded async overlap. Preserve ordered RD and independent CPU correctness evidence. No production promotion or whole-frame residency claim. Keep fixed and shared variants as contextual candidates.
