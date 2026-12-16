# C01 — actual physical owner cost and scoped engineering closeout

Status COMPLETE_SCOPED_IMPLEMENTER. Native CPU default; bounded physical heterogeneous route diagnostic only. No independent material acceptance, speed or competitive qualification asserted.

## Actual execution
- Initial resource probe: GPU0MiB/0%, shared lease free. job_01M9ZXJ5SF00BNEAFK29RMR9S1 executed the existing pinned verifier with new DSO, both existing lease identities, no competing compute; 10-file preflight repeated, two physical mode2 shadow native encodes (BBB48f P10/Misty24f P8,1080p30 CRF36 lp2), both exact native IVF. No new code change. Output /home/cc/build/r9-full.ZNRBFb/c01-cost/physical-cost/results.json COMPLETE_DIAGNOSTIC SHA256 ac8a2b56ca43c293992430674a9ff551e3ceb8bdab20ed45c1a7304e1a2ebcdf. BBB IVF dd37530597781a151ca415fa7b26df3aa9bd44bd4e2bbf2b785959ccbae1a92c; Misty IVF 0a93bab8aa02d3a9d23d1f9a8fa1c3ea6fbd16346923e6265e592173d251d13a. Pinned manifest/runner from C01_PINNED_OWNER_COST_VERIFICATION_RECEIPT, DSO1ffc2ead31e86dda3859ddce682ff177b5c8e6fd455f9d76030e4a58f6cd81bc. Released leases on return, no retained compute, GPU0MiB, swap60/17674 unchanged.
- Prior busy attempts retained, including previous round actual shared lease rejection exit42. Prior 75/75 host regression and 3/3 native owner fault modes inherited on exact source; no new CTest run.

| metric | BBB | Misty |
|---|---:|---:|
| HME groups/jobs |51/204|21/84|
| Fullpel jobs |26|11|
| residual TXB/coeffs |44/12032|256/238336|
| frame uploads/retired |89/89|62/62|
| frame bytes |99345280|68258560|
| cache hits/evictions |65/16|2/1|
| native scope ends |15|28|
| coeff H2D/D2H B |230112/145440|2011184/2865688|
| coeff waves/peak |44/1|193/3|
| joint waves |0|0|
| terminal/failed |0/0|0/0|

| cost counter | BBB calls/ns | Misty calls/ns |
|---|---:|---:|
|upload_pack|89/13895102|62/10078729|
|upload_wait|89/12298895|62/11430712|
|me_prepare|77/26374749|32/21604653|
|coeff_pack|44/199511|193/653588|
|wave_wall|121/20678583|225/40380143|
|retire_wall|15/44041|28/56412|
|hme_queue|51/1097661|21/408388|
|hme_caller|51/16088473|21/9918964|
|fullpel_queue|26/338903|11/253754|
|fullpel_caller|26/23298557|11/18602405|
|coeff_queue|44/3383319|256/27321595|
|coeff_caller|44/17600083|256/80889853|
|retire_queue|15/286971|28/1092343|
|retire_caller|15/598933|28/2185504|

All14 counter kinds and coverage validator pass, 151 uploads/retirements, 167603840 frame bytes, 67 hits, 218 logical frame resolutions (30.73% hits),43 native scopes closed. 300 residual shadow exact,250368 coeffs. Aggregate upload pack23.973831ms, upload wait23.729607ms, coeff pack0.853099ms, wave wall61.058726ms. ME prepare includes nested upload time; wave wall includes launch/device completion/readback/finalization, not exclusive kernel or DMA time. Caller time includes queue/service; retire wait begins after admission. Do not sum nested counters or infer throughput from diagnostic selection. No actual ME/coeff joint wave observed; previous isolated overlap is not proof of physical overlap. 

## Closure
C01 deliverable is lightweight native SVT macro owner + R8 typed provider and bounded residency adaptation, not positive speed. Inherit C01 full host build, native arena mapping and segment cache, actual physical HME/Fullpel/residual lifecycle, native owner failure/drain test (27 blocked callers across three modes and late rejection), CPU-only/default and resource busy exact fallback, prior actual physical per-provider transfer results. Current diagnostic verifies legal per-reference/segment borrow, actual mixed owner work, versioned reader proof/retire and terminal resources, real timing of assembly/upload/aggregate readback/service/wait; separate event-level readback or kernel timings not claimed. Cross-owner retained lifetime and asynchronous upload/compute overlap not established; not part of current bounded negative adoption. C01 scoped engineering complete; C02 can proceed, C03 still depends on C02. D01 must not claim positive overlap or acceleration; prior matched negative retained. No #188 spend, holdout or release.

## Experience
The measured frame transfer and synchronous upload service remain material despite bounded residency. Current physical owner selects only small native-ready groups; do not chase occupancy by prolonging borrow or adding wait. Reuse these traces and existing exact streams for C02/C03 closure; preserve CPU route unless matched useful throughput justifies change. No additional low-value measurement-only iteration required for C01.
