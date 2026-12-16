# E01 — matched useful throughput and quality negative closeout

Status COMPLETE_SCOPED_IMPLEMENTER / PERFORMANCE_TARGET_NOT_MET / ALL_TESTED_GPU_ROUTES_NOT_ADOPTED. Diagnostic quality gates pass on two exact historical nonholdout panels. Native CPU default. No independent material acceptance or competitive qualification.

## Actual work and evidence
- Inspected actual archived D01 matched native ME/RDOQ ablation and three-mode residual results, encoder logs and pinned input manifests. V100 occupied13553MiB/39% at inventory; no competing GPU dispatch or preemption. Reuse completed measurements instead of rerunning negative arms.
- job_01M9ZYP7ZG0064P7BDY2RZKY56: implemented evaluate_r9.py; Python syntax check and actual host evaluation nice15/taskset0-3 on V100 host. Validated original result hashes, all38 complete IVF hashes and matching configuration/180-frame summary/payload bytes/timing ordering; 16 ablation encodes +22 residual encodes (6840 aggregate encoded frames, 360 distinct input frames). Four native controls per experiment, 24 matched GPU replacement pairs across six routes, six additional residual shadow encodes, 30 physical streams total. No new timed encode. Extracted original process wall, SVT reported encoding and execution times separately; process-minus-execution and execution-minus-encoding are boundary overheads, not isolated IO. Actual decoded Y-PSNR against pinned raw source measured via libdav1d/FFmpeg psnr on the two unique byte identities; C02 independent dual-decoder output equality inherited. Quality evaluation decode+filter wall0.416381/0.516997s (not isolated decoder time or comparable encoding throughput). No separate pure IO latency/profiling, no Bigora or new longer-window run. BBB P10 and Misty P8 matched within each source; 180 frames each, 1080p30 8-bit YUV420 CRF36 lp2 AVX2, two GOPs. No extrapolation to other presets or sources. No new CTest; existing75/75 inherited.
- Source SHA256 32663803379d0f8c6a70b1c0fa4162bd715dca823e7b7db8450b078b20c3591d commit b31cb4b8dea25f2340420aacf645dcedebb80d27; results SHA256 387b5cfabbd39293ccfb9e5eb6a0ca150b3ce3bdd9332e6f997e05c8d84dd3d8 commit8c45554b44e2ee5a6d1b1bbcd2250e8aa2e3f796. Output /home/cc/build/r9-full.ZNRBFb/e01-eval/verified. Original source records pinned SHA256 c90dff39e2edf186b24fc780a06cde3a0af7a7d5f0bf612feb4ab775865662bb and 7750ca1c9e133b4ff7b88359bc9fb775b871dce30d74d9851c2e976f67445269.

| Route | Paired wall median | Paired encoder median | Best wall pair | Best encode pair |
|---|---:|---:|---:|---:|
| ME-only |0.970457|0.989879|1.071072|1.087359|
| RDOQ-only |0.873074|0.873290|0.959739|0.973554|
| ME+RDOQ |0.850049|0.851268|0.939149|0.957672|
| Residual scalar |0.751966|0.767276|0.981896|0.992341|
| Warp DCT |0.810175|0.822922|0.944977|0.947618|
| Warp DCT+Quant |0.810226|0.826391|1.033145|1.041042|

All24 wall pairs and all24 encoder pairs below1.10x. Median computed within same-source/same-rep pair, not a ratio of unrelated aggregate FPS. No claim of statistical significance or universal hardware threshold. Mixed-frontier replay1.11052x vs serialized GPU is not native end-to-end acceleration. Prior measured frame transfer/cache and no live joint waves, terminal resource0 and fault/busy paths inherited.

| Panel | Frames | IVF bytes | Payload bitrate kbps | Y-PSNR dB | minimum frame Y-PSNR dB |
|---|---:|---:|---:|---:|---:|
| BBB |180|520763|691.43|46.670476|40.45|
| Misty |180|1017683|1353.99|42.150448|40.95|

Within each panel all output byte identities match native, hence relative Y-PSNR delta0dB, bytes delta0%, new aligned frame loss>2dB count0; pass existing <=0.5dB loss, <=5% bytes increase and no new aligned frame loss>2dB diagnostic thresholds. Not formal BD-rate curves or matched PSNR qualification. PSNR stats hashes BBB19b522f643022dafe8a41822a388edab44d7c6b1e9e4c84d8908699e7b988985, Misty7c01489632687a7e41bb2a0c975cb64ef853de1e253a6622d629fb29000a97a1.

## Decision and experience
Current six measured routes not adopted. Stop further tuning of these configurations; the next research with material expected value is GPU-native readiness/data residence across legal ownership boundaries (avoid per-search frame uploads and per-TXB round trips), not arbitrary threshold or isolated kernel optimization. No additional live experiment is required to reject the existing candidates: no measured pair reaches target even after separating reported encoder time. Scope limited to two representative nonholdout panels and tested native configs; Bigora, longer runs, isolated IO and full quality curves remain untested, not implied pass. E01 complete as explicitly permitted negative outcome, not performance success. F01 admitted to freeze NOT_READY handoff and preserve all original #188 quality/54 encoding obligations; no formal candidate, no sealed holdout access, no formal budget consumption/reset, no release. 
