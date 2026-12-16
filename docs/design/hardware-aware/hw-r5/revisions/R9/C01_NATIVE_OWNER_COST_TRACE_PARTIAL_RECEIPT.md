# C01 — native owner cost phase trace (partial)
Status: IMPLEMENTED_AND_ISOLATED_VERIFIED; physical measurement pending. C01 remains IN_PROGRESS.

## Code and attempts
- Native device service optional R9_COST_TRACE wall-clock counters: upload pack, upload submit-to-proof wait, ME preparation, coefficient packing, wave wall, retirement wall, per-lane enqueue-to-dequeue and admitted caller wait (HME/fullpel/coeff/retire). No new route, collection wait, GPU event timing, or changes to resource lifetime. ME preparation includes upload subintervals; wave wall includes launch, device completion/readback and finalization, not a disjoint GPU kernel timing. Caller wall includes queue/service/reacquisition; retirement caller counter begins after prior work drains, not total retirement admission wait. Failure-drained pending requests may have caller count but no dequeue count. Trace off by default. No direct per-DMA or per-kernel separation yet.
- Previous round observed physical device occupied14655MiB/68%, inspected synchronous upload and native service but no code change. This round initial GPU14667MiB/62%; nonpreemptive CPU-only verification via V100 host with nice15 and bounded CPU affinity, no CUDA physical admission or competing GPU allocation. Final GPU14667MiB/46%.
- job_01M9ZW3FMY00Y9X2HPT6KY4TXG strict initial build rejected misleading-indentation at coeff_pack/wave_start line; split statement onto own line, retained first-build.log. job_01M9ZW46FB00M5XFKSR7BXT15T strict rebuild of device DSO and native owner fault executable passed, all3 fault modes passed with trace enabled.
- job_01M9ZW5BJX00T3NV509WHZ6PV2 actual native owner encodes with isolated test DSO, BBB48f/Misty24f same input and exact original IVF. HME 184+200 jobs, selected groups46+50; coeff44+256=300 selected and shadow-checked, waves44+204=248; uploads41+40=81, retired81, cache hits111, evictions2, scope ends28, terminal0 both. One actual native owner joint logical wave in isolated test (BBB peak2), none Misty; not physical overlap. CTest75/75.
- GitHub base blob6dfe5704e60dd36bf3c2f453ff8c314081021046 verified exact before mutation; remote prior SHA256 98f4e3f70c8902c60bb08465436d7fe9e25467077907af34f95ee94d80beba6e. New source SHA256 de1b00361bb75e10b02737fa95760e431d5212b76675c123b83f66abf0d4aebd commit4d66382174927ec990950ed9ee549103050e9766. Logs in /home/cc/build/r9-full.ZNRBFb/c01-cost (latest_capture points at run directory). New DSO differs from prior pinned physical benchmark; re-pin new build explicitly for next actual physical measurement, never silently reuse old manifest.

## Isolated diagnostic values (not GPU latency)
| Counter | BBB calls/ns | Misty calls/ns |
|---|---:|---:|
| upload_pack |41/2292571|40/2629995|
| upload_wait |41/6901804|40/15507027|
| me_prepare |46/9308740|50/18246772|
| coeff_pack |44/250073|204/866874|
| wave_wall |89/12346375|254/29067192|
| retire_wall |13/32927|15/36846|
| hme_queue |46/2458769|50/2712931|
| hme_caller |46/25621662|50/40103846|
| coeff_queue |44/2095435|256/12713457|
| coeff_caller |44/8310434|256/46627520|
| retire_queue |13/346960|15/744382|
| retire_caller |13/534015|15/1091662|

Fullpel counters zero in this isolated test (existing physical-only gate). HME frame bytes16080896/13606912, coeff H2D230112/2011288 and D2H145440/2865784 B. Counts consistent with native bridge statistics; no numerical threshold inferred from mock timings.

## Experience and remaining work
Instrument owner wall and caller blocked wall separately; nested intervals cannot be summed into exclusive time. Avoid adding timed batching just for occupancy. Reuse existing R8 lifecycle/fault gates. When GPU becomes available, perform bounded same-native physical timing on explicitly pinned new DSO; distinguish actual asynchronous compute/readback aggregate from CUDA event component timings. Need physical cost trace and further C01 scoped closure, not a new broad operator ablation. Native CPU default retained. No #188 formal workload or holdout used.
