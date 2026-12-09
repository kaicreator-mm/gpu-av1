# HW-R5 R4 V02 — direct packed reconstruction consumption

Status: scoped actual packed-result correctness and host materialization reduction PASS; end-to-end throughput HOLD. R4 unchanged, V02 open, existing defaults retained.

Source 586925636116ad3d6db2bd9929622b21142b0de1; tested native tree 9da18c0c99ad916af9d51f0e203f16249388dc5c; raw and summary evidence 2bffc1598c17cd1a024dd8f1c7f54ea8a6c5b5ac. New explicit packed_reconstruction result mode and execute_packed entrypoint use aligned word storage with two int32 headers and 4096 uint8 pixels, exactly 4104 bytes/block. Size validated; meaningful pixels selected by original shape, status identity and full independent CPU reconstruction oracle retained. Existing wide and full-result paths retained. Reuses exact SM70 shared-input cubin, shared prediction input, generic checked planner, proof-gated persistent backing, independent numeric windows, and ordered RD. Distinct host publication protocol 7315. No change to GPU arithmetic or DMA payload. The host still copies pinned result to a staged buffer and then to caller storage, so this is NOT zero-copy, shape-sized GPU output, cross-frame residency, or asynchronous overlap. It eliminates full-width expansion, not all host copies. Packed mode is explicit and limited to narrow GPU routes.

Actual V100 job job_01M9CR9XNN00JXMRBK8C59ND45 exit 0, host cc, evidence /home/cc/build/hw-r5-r4-o04.szjiV4/v02-packed-validation.nSMOmT. Exact native tree and prior CPU library/cubin/frame pair hashes verified. Mixed binary SHA256 45d6faae78b1326bea9da3ce0bbde8df748926afe02efa90bb7cab38274570a5; CPU binary 255ef49a8dbe0ea19e3cdd6600142b113cfb0f3c8cee57376f5d4d890a1dbc5c; unchanged shared cubin 74719cf161cb97df410d43455be4fa0630a55a2b2248acde9bc2ed3c9d1871af. Three rotated rounds of five arms in each of two previously qualified real video frame pairs. 30/30 encodes match frozen IVF/YUV/ledger/proposal/tile and key artifacts byte-for-byte; 20 fresh exact libaom/dav1d decodes. 56/56 owned and 58/58 integrated CTest passed. Packed 4-SB first-launch fault: no partial GOP, quiescent, retry rejected, zero completed inverse batches, four allocations/frees. Swap unchanged; subsequent GPU query 0 MiB/0%, no compute apps.

| Geometry | Arm | Encoder median ms | Checked executor median ms | Host result bytes | Peak two-result-buffer bytes | Host publication median ms | Process peak RSS median KiB |
|---|---|---:|---:|---:|---:|---:|---:|
|640x384|CPU|103.505|n/a|n/a|n/a|n/a|11408|
|640x384|shared single|150.226|12.693|33406032|4940848|2.504|124936|
|640x384|packed single|140.029|10.419|3718224|549936|0.348|118864|
|640x384|shared 4-SB|162.726|8.354|33406032|11135344|3.145|138124|
|640x384|packed 4-SB|135.834|5.397|3718224|1239408|0.374|125184|
|1920x1080|CPU|725.505|n/a|n/a|n/a|n/a|39748|
|1920x1080|shared single|903.849|84.343|208990496|5162080|14.779|150300|
|1920x1080|packed single|851.294|71.356|23261472|574560|2.143|149472|
|1920x1080|shared 4-SB|970.377|43.678|208990496|18804720|21.060|168684|
|1920x1080|packed 4-SB|794.511|24.369|23261472|2093040|2.430|152324|

HD 4-SB matched encoder reduction 18.12%, host result bytes reduction 88.87%, actual process peak RSS reduction 9.70% (168684 -> 152324 KiB). Packed 4-SB now faster than packed single by 6.67%, still 9.51% slower than matched CPU. HD 4-SB DMA unchanged H2D 8244688 B and D2H 23261472 B, 51 launches. Independent oracle median 86.129 ms wide and 86.712 ms packed 4-SB, included in encoder scope; do not subtract it to claim qualified speedup. Host publication is included within checked executor, not additive. Result bytes are logical host output payload totals, not measured memory bus traffic; peak two-buffer bytes excludes other allocations, RSS is whole process peak. Same input content across rounds, not independent media or sustained production benchmark.

Experience: batching previously regressed because it also enlarged wide result materialization; eliminating that materialization reverses the observed ranking. No isolated attribution of all timing gains to a single copy; maintain paired measurement and contextual variants. Next prioritize actual GPU source/reference-plane residency and sparse candidate descriptors with device-side preparation, followed by bounded CPU/GPU/DMA overlap using the existing framework. Evaluate window size under actual context, not hard-coded universal optimum. Keep exact correctness and real throughput gates; no promotion. No independent new malformed packed-result suite or later-batch packed fault test in this increment.
