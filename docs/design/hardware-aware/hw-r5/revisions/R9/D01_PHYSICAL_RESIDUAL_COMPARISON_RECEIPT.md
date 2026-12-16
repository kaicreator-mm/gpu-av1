# D01 — actual three-mode physical residual comparison

Status: COMPLETE_DIAGNOSTIC; all three candidates correct on tested scope, NOT_ADOPTED for default GPU execution. Native CPU retained. This closes the previously blocked three-mode physical comparison and native live residual physical shadow/replacement experiment, not the entire B03/C03/D01 or formal E01 qualification.

## Actual attempts and results
- job_01M9YW97RQ00VB0C1MQG9HZP90: V100 idle 0MiB/16145MiB free, no compute apps, swap counters0/2265. Prepared benchmark and pinned inputs available.
- job_01M9YW9RHX009EJYC5GS1P23BA: ran previously committed benchmark_residual_r9.py against existing pinned 13-file manifest, nice10/taskset0-7, shared/project exclusive leases, real CUDA and no foreign compute apps between arms. All34 planned invocations completed, status COMPLETE_DIAGNOSTIC, exit0. No source changes, no new variants. Output /home/cc/build/r9-residual-physical-1797406389; results.json SHA256 7750ca1c9e133b4ff7b88359bc9fb775b871dce30d74d9851c2e976f67445269; summary.json SHA256 7c0885b318a530020c5acb9e681833603f0f6debc82556f03fb66534afea3ef2. Final GPU0MiB/16145MiB free, utilization0%, swap0/2265 unchanged. Both leases released. Prior75/75 host CTest inherited. No formal #188 encodes, holdout or production adoption.

## Same-input physical replay
Two captures BBB68/Misty52, same120 exact-joined native transform/quantization pairs,43488 coefficients per mode per repetition. 3 modes x2 repetitions =720 chain executions/260928 coefficient executions, not unique inputs. All exact transform coefficients/q/dq and all five fused result fields. Each mode/repetition9 waves, H2D345296/D2H524256 requested bytes. Terminal0. Host service us includes packing/submit/poll/verification, excludes context init and does not isolate GPU kernel time.

| Mode | BBB rep0 | Misty rep0 | BBB rep1 | Misty rep1 | total us |
|---|---:|---:|---:|---:|---:|
| 0 scalar |8786|7728|7753|7729|31996|
| 1 Warp DCT |7253|7623|7205|7604|29685|
| 2 Warp DCT+quant |6862|7536|6828|7439|28665|

Mode1 total service time7.22% below mode0; mode2 10.41% below mode0 and3.44% below mode1. First replay process wall2219.3ms vs later approximately164ms: startup/JIT/order effects possible, not isolated; do not infer kernel timing from whole process. No achieved occupancy/register profiling.

## Actual native live physical encode
BBB P10/Misty P8, each180 frames,1080p30 CRF36 lp2; ME disabled, cap2048, explicit native adjacent residual/DCT/quant/RDOQ guard retained. Six physical shadow encodes and twelve physical replacements, four native controls. All22 complete IVF outputs byte-exact pinned native reference (3960 aggregate encoded frames, same360 distinct input frames). Physical native shadow9252 TXBs/5506560 coeffs checked DCT/q/dq/EOB/CUL,7353 waves, peak3, H2D59496328/D2H66285584 bytes. Physical replacements18504 TXBs/10998528 coeffs,14741 waves, peak2, H2D119063288/D2H132396328 bytes. Total27756 TXBs/16505088 coeffs,22094 waves. All terminal0 failed0, joint waves0 (ME disabled). BBB eligible1036 selected1036 per GPU encode; Misty eligible49184 selected2048 per GPU encode. Actual selected coefficients vary by arm due to concurrency; no same-task live performance claim.

| Panel / rep | native ms | scalar ms | Warp DCT ms | Warp DCT+quant ms |
|---|---:|---:|---:|---:|
| BBB 0 |1826.378|2624.234|2469.577|2385.293|
| BBB 1 |1771.853|2775.556|2676.252|2476.982|
| Misty 0 |4434.438|5488.392|5034.561|5187.873|
| Misty 1 |5047.735|5140.804|5341.650|4885.794|

Paired wall throughput ratios (native wall / replacement wall, same frames; exclude shadow):
- mode0:0.695966,0.638378,0.807967,0.981896; median0.751966.
- mode1:0.739551,0.662065,0.880799,0.944977; median0.810175.
- mode2:0.765683,0.715327,0.854770,1.033145; median0.810226.
Mode2 marginally best median, virtually tied mode1, and one Misty repetition exceeds native but not1.10x. Both Warp modes improve median relative scalar, but neither provides competitive end-to-end throughput; all three NOT_ADOPTED. No statistical significance claim from two repetitions per source. Native remains default; diagnostic modes retained as research assets.

## Experience and remaining obligations
Intra-TXB parallelism improves same-input host service modestly without extra transfers, but tiny native waves (peak2 replacement) and repeated round trips still dominate end-to-end. This experiment establishes physical native residual chain correctness for actual admitted scope, not complete prediction/interpolation/reconstruction fusion, all native RDOQ branches, or matched ME AVX2 shape cost. Prior full physical coefficient and ME results inherited, all negative performance evidence retained. Stop additional speculative variants. Next prioritize a matched native ME-only / RDOQ-only / combined ablation and isolated same-work CPU/device cost accounting, then finite engineering/no-adoption closeout; preserve acceptance gates. Three-mode physical blocker resolved; B01/B02/B03/C01 remain IN_PROGRESS and C02/C03/D01/E01 formal gates unchanged. DAG3/13. No independent material verdict asserted.
