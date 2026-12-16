# B01 / D01 — physical matched HME and native ME/RDOQ ablation

Status: COMPLETE_DIAGNOSTIC for both measured experiments. GPU native routes NOT_ADOPTED as defaults. A resident large HME group is promising within its measured shape, not a calibrated live route. No production code change or entire DAG node closure.

## Attempts
- job_01M9ZBF14C00D1017JXGWNX9BF: V100 idle 0MiB used/16145MiB free, no compute apps, pswpin60/pswpout2265 (pre-existing), previous native baseline and matched GPU executable available.
- job_01M9ZBFKE600682JP7C0T7J5CX: verified exact executable SHA256 3ca3fd846a36226868ce57b840ce82a5c7166f50ab15ef5ceb93bc55f83c3312 and pinned ME PTX SHA256 2df64bb0ab20e902e7e22ab4cb086b92c8b7c04f834c9093e40471b14fd3ef2e; acquired shared/project leases, no foreign apps. Real CUDA, nice10/taskset0-3. Matched resident and cold arms, 64 timed +1 warm-up each for each group. 39260/39260 native SAD/MV checks exact on302 distinct captures, terminal0. Logged matched-hme-physical.log under /home/cc/build/r9-full.ZNRBFb. Released both leases, GPU0MiB after run, swap unchanged.
- job_01M9ZBH5RY00FC2KRWM6RAHDC7: independently reacquired both leases and verified inode identity, no foreign apps, pinned SVT/DSO/four PTX/long YUV/IVF hashes. Two 180-frame 1080p30 CRF36 lp2 panels BBB P10 and Misty P8. 2 repetitions with reversed order, native/ME-only/standalone RDOQ-only/combined; nice10/taskset0-7; native direct fallback enabled in GPU arms. ME route uses HME cap256 and Fullpel cap256, RDOQ-only/combined cap4096, no fused/residual mode, no locality veto, no shadow; all unsupported/busy/cap paths remain original native. ME-only disables coefficient bridge, RDOQ-only disables native ME bridge. Confirmed positive actual GPU consumption only in intended modules, all other module counts zero, all16 complete streams exact pinned native IVF, terminal0 and failed0, no foreign apps between arms. No new independent decode needed for byte-identical already dual-decoded streams. No claim of complete GPU coverage or equal selected TXB tasks across arms. Output /home/cc/build/r9-ablation-1797422361857565362, results.json SHA256 c90dff39e2edf186b24fc780a06cde3a0af7a7d5f0bf612feb4ab775865662bb, summary.json SHA256 883fd59a651d9e3f40bc4ef7e53d102aa2a771623355220862c95d1de123e605. Raw records copied to D01_NATIVE_ME_RDOQ_ABLATION_RESULTS.json commit a8789fbb4ea0ff9193cb7b5cd2b936ff4592222d. V100 released0MiB/16145MiB free, swap unchanged. No actual failure/retry. 
- job_01M9ZBMQ7Y008XMRR76GDQ68TD: reran exact same native AVX2 executable (SHA256 d9d2c6decfd87119cda5efdc696bbf8d862497265aa0caf4b6c8ff7cc8408aab), CPU nice10/taskset0-3, after releasing GPU to avoid relying only on previous busy-host CPU measurement. 302/302 initial checks and39260 warm-up/timed result checks exact. Logs matched-hme-native-post.log. Final V100 idle0MiB, swap60/2265 unchanged throughout current work. No new C++/CUDA code; prior75/75 host tests inherited. Relay transfer only.

## HME same-input results
Median batch microseconds; GPU resident service includes descriptor packing, H2D/D2H and synchronization, excludes initial pixel upload; cold includes upload and wave, excludes retire/verification. Native CPU timings include persistent pool synchronization and output writes. Current CPU run sequential after GPU, not simultaneous/exclusive-host experiment.

| Group | AVX2 1 worker | AVX2 2 workers | GPU resident | GPU upload | GPU cold | GPU resident p95 | GPU cold p95 |
|---|---:|---:|---:|---:|---:|---:|---:|
| BBB small39 |6.944|9.619|73.0395|207.791|289.863|85.15|296.277|
| BBB large8 |11.304|10.646|197.320|111.431|316.909|198.934|325.947|
| Misty large255 |368.183|183.750|139.195|2066.660|2221.180|145.692|2300.010|

Misty255 resident throughput approximately1.320x current two-worker CPU (previous busy-host median266.224us would suggest1.913x; use more conservative current baseline). Cold throughput0.083x current CPU. BBB small and large strongly favor CPU; best measured CPU batch cost vs GPU resident 6.944/73.0395 and10.646/197.320. No interpolation/extrapolation into a universal break-even threshold. Packed captured arena transfer is not full native frame traffic, and 255 simultaneously-ready searches not established in live encode.

## Four-arm native encoder ablation
| Panel/rep | native ms | ME-only ms | RDOQ-only ms | combined ms |
|---|---:|---:|---:|---:|
| BBB 0 |1777.167|2027.684|2124.005|2680.323|
| BBB 1 |1970.723|2020.596|2269.390|2372.207|
| Misty 0 |4537.114|4236.051|4727.447|4831.091|
| Misty 1 |4286.897|4439.633|4883.933|4931.195|

Paired ratios (native wall/arm wall):
- ME-only:0.876452,0.975317,1.071072,0.965597; median0.970457.
- RDOQ-only:0.836706,0.868393,0.959739,0.877755; median0.873074.
- combined:0.663042,0.830755,0.939149,0.869343; median0.850049.
16 full streams (2880 aggregate encoded frames;360 distinct input frames), four native and12 physical GPU runs. Across physical runs:6496 HME searches,1011 Fullpel searches (85935 partition results),32768 RDOQ TXBs/13115392 coefficients. Actual requested ME pixel upload4209105024B, coefficient H2D309711864B/D2H104988672B, joint waves0, terminal0 and failed0. One Misty ME-only repetition beats CPU7.11%, other does not; no route meets1.10x target. Fullpel/ME and coefficient interactions remain limited by actual readiness and movement. No significance claim from two repetitions or claim of same selected GPU tasks. All three default choices NOT_ADOPTED; previous physical residual modes also NOT_ADOPTED.

## Experience and next
- Actual resident large HME group can beat AVX2, while cold upload dominates even on larger work. A shape-specific positive result is not enough to make GPU default. Keep CPU for small/cold/unknown work. GPU execution only explicit diagnostic, until native-ready resident sufficient-size group proven. Native multi-owner windows and combined physical paths produced no actual joint ME/coeff waves here.
- Rechecking native baseline after foreign GPU work ends materially changes apparent speedup; use current measured CPU rather than optimistic older baseline. No repeat of completed residual variants. Record the exact measured negative end-to-end outcomes.
- B01 matched HME physical gap and C02/C03 native ablation experiment now completed. Remaining original gates include matched Fullpel native optimized baseline, isolated full native RDOQ cost/context evidence, broader prediction/reconstruction chain coverage, and actual live-ready profitable route or bounded negative closeout under existing contracts. Keep B01/B02/B03/C01 IN_PROGRESS; C02/C03/D01/E01 formal prerequisites unchanged. No production adoption, independent material receipt, holdout, #188 budget, or release. R9 remains3/13.
