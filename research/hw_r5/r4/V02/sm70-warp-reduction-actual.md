# V02 SM70 hierarchical exact integer reduction — negative throughput result

Candidate commit 197272b1be89753cdbef668b683db321494b1363, source blob effd8c095cca9279c7ff9b7742e4f54bb1258a86. Baseline source blob db5befa3da1860754f8781b2dad36242e204bc23. Native tree unchanged 78632b9c35ddaaeec60bb77c71e555a807325fad. Revert default to exact original blob; candidate remains reproducible by commit, not promoted.

Change: sum128 fixed 128-thread CTA uses four full warps, 64-bit integer shuffle-down, four shared partial sums, two CTA barriers (versus nine). No change to candidate search, Q208, normative inverse, causal RD, public ABI or scheduler. All four warp sums are in signed 64-bit range for existing bounded inputs. Not SASS handcrafting, no Tensor Core claim.

Actual V100 job job_01M9DDM7SQ00DN1AKSXJGGAZ2N under both leases and idle check. Evidence /home/cc/build/hw-r5-r4-o04.szjiV4/v02-sm70-shuffle.qfMgOx. Original binary e1879a028814d1963586f24d2fef9c907f6b1caa6da9b7d5ff143bb02acbe068, baseline cubin 3aa893e034490757156bab2d5903ce065b810ee2fd5750df9747faef20f263ca, source 83fcf8409fb18a102044d274f49da503c3a90885957e10397a9ed36b6a35dcf6 all exact. Candidate NVRTC12.4 SM70 source SHA256 169918f0fdab9d4fa6ff3ed1ec29e5c5f41a8246dd554211180b3ed65e6fa087, cubin c9d80cd53c9acddcb6428907d59fc5c2cc58d12020bb3a85d601c26d33e9f374, 14644968 bytes, baseline unchanged. Three actual numeric witnesses intra/reference/parallel each 158 mixed 16/32/64 regions (derived four combinations of prior two qualified real frames, not independent source diversity); each independently verifies fused vs nonfused within candidate cubin and release. Not cross-cubin parallel strategy qualification.

Matched 32 GOP/64 frames per run, 100us depth2 width=lanes, shared loader, SMT above eight, repeated prior real HD pair. Owner-authorized incidental page-in diagnostic, page-out rejected. Six completed observations (192 GOPs, 384 frames, 1536 exact GOP file comparisons against historical reference, all 8 files per GOP). Candidate 16-worker first run fresh ordered 64-frame libaom/libdav1d decode matches reconstruction. Repetition order base/shuffle then shuffle/base. Final 16-worker repetition interrupted by post-run host-pressure check, no validated observation and no second 16-worker pair claimed. Stop without retry. Actual job exit1, not full sweep pass.

| Workers | Repetition | Baseline FPS | Shuffle FPS | Baseline proof wait us/group | Shuffle proof wait us/group |
|---:|---:|---:|---:|---:|---:|
|4|0|16.2096|16.0674|186.385|157.943|
|4|1|15.7167|14.9911|184.189|173.854|
|16|0|32.8475|31.8469|203.272|174.803|

4-worker two-rep median baseline15.9631 vs candidate15.5293 FPS (-2.72%). 16-worker single complete pair -3.05%. Candidate observed proof delay lower, but effective throughput lower. Group mix and actual launches vary, host-observed times not hardware execution. Not statistically conclusive nor evidence of isolated kernel slowdown; no hardware timeline. Keep negative result, restore default. Method: optimize on full workload; reduced sync or lower per-group proof delay is not sufficient to promote optimization. Next examine actual CPU causal RD and inverse bottlenecks and use timing of individual compute stages/qualified task-specific interventions. Changed codec strategy remains outside current formal qualification. 

Evidence SHA256 compile.json 1350547a533783461f15a2b7432bfeede02ad30acb523f10e5a31f3b2eaa460a; observations.json 003e749e8848546470d40d57e421adf20fb59c03bfb6e638dce7a82eaeaf6086. Terminal read-only check GPU0 MiB/0%, no compute apps, both leases idle, available RAM62412756 KiB, CPU PSI avg10 1.58%. No system changes or other-process termination. R4 formal13/16, V02 active; prior strict gate status unchanged. No promotion.
