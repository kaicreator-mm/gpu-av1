# R4 V02 — GPU prediction-independent intra anchor analysis, two-context baseline

Scoped native integration PASS; throughput HOLD (regression). Source 707944b05ae86ee5d6a3901d870d640ab5ade3ac, native 832dec8b176a26534a865c9c92f7cd61890b8d31, V100 job job_01M9CXJ1QX003F1BVRB43NGFY1 exit0. 12/12 real I/P encodes exact reference IVF/YUV/ledger/proposal/tile and key artifacts, 8 fresh libaom/dav1d decodes, 56/56+58/58 regressions. Actual P first/late fault passed (0/1 completed batches); no intra-specific fault witness. NVRTC12.4 compiled actual SM70 cubin 5a8e05313ff9964770846dbaf994314b0e7091959d4dec66bfb3c8a59f2ab0f0; source hash c7bcb5e5fbc3a7eb6842305eb907459e6fc82be66d1f04aca2b9a9e51f64889d. Same two previously qualified real frame pairs; no new media. Swap unchanged, follow-up GPU 0, 0. Evidence /home/cc/build/hw-r5-r4-o04.szjiV4/v02-intra-validation.jvXk70.

The Q208 integer residual level tables cover [-255,255], adjacent gaps <=4/2/1 for 16/32/64. The nearest clipped DC reconstruction lies within half the gap of the source mean; calculate source sum/squares and exact AC projections for at most five candidate DC pixels independently of the causal predictor on SM70. Once actual predictor is available, CPU exact DC choice/tie, cached AC, CPU inverse, ordered RD and normative reconstruction are preserved. A sealed intra_prepare callback executes generated provider plans before CPU intra RD, no nested ledger. One source/static pool upload, bounded four-SB frontiers and exact 324 B/region outputs. Actual I and P sessions are sequential, separate contexts; extra initialization is included in encoder interval. Current strategy is algorithm-preserving (not changed FP32 policy). GPU I-frame inverse, prediction and RD are not migrated.

| Geometry | Arm | Encoder median ms | Intra checked provider ms | Unique I regions | Consumed I analyses | I H2D B | I D2H B |
|---|---|---:|---:|---:|---:|---:|---:|
|real-small|reference|101.474037|0.000000|0|0|0|0|
|real-small|intra|232.823980|9.919724|900|1140|758704|291600|
|real-hd|reference|547.106779|0.000000|0|0|0|0|
|real-hd|intra|603.361621|53.442479|7410|9330|3653704|2400840|

Both geometries regress. HD 7410 unique I regions/9330 actual uses, 128 I launches; P remains 15090 regions/512 launches. No production promotion. Separate context creation/teardown is a plausible major overhead (not yet isolated). Next test same-context transition and backing reuse. No full-layer or multi-GOP claim. R4 unchanged, changed-strategy formal freeze still pending.
