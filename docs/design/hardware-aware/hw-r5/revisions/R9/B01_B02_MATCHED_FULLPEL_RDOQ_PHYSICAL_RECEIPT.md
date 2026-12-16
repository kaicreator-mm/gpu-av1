# B01/B02 — matched Fullpel and RDOQ physical cost comparisons
Status: COMPLETE_DIAGNOSTIC for both matched cost experiments. Native CPU default retained. No production adoption, formal node closure or new codec qualification.

## Actual attempts
- job_01M9ZPH6HH005M2XM5RXGBSVGQ: verified all five RDOQ artifact hashes, acquired both leases and no foreign apps, but launcher omitted the two PTX arguments; executable rejected usage before driver creation. Locks released on process exit. Corrected invocation, not a kernel failure.
- job_01M9ZPJ8RZ00N88CZ0EQ4X3WW1: all five pinned RDOQ artifacts verified, both leases acquired, no foreign apps. Exact same 255-TXB/panel groups as CPU baseline, 1 warmup +64 timed repeats per panel, 33150/33150 GPU qcoeff/dqcoeff/EOB checks on 510 distinct captures and 80592 distinct coefficients; terminal0. After GPU run remeasured native extracted optimize_b CPU with persistent 1/2 workers and verified all 66300 repeated results, 510 distinct captures. CPU nice10/taskset0-3, same host, sequential rather than simultaneous. Both leases released; 0MiB after, swap60/17674 unchanged. Prior B02_MATCHED_RDOQ_MEASUREMENT_RECEIPT pins exact source/executable/PTX/input hashes.
- job_01M9ZPKKGQ00WJ5R4VJYVNJ3QB: implemented physical_matched_fullpel.cpp using existing typed session, upload lane, ReadyFullpelBatch and original 85 initial best entries; no new kernel. Explicit physical target build and offline preflight passed 126 windows, no-lease rejected before driver. Both locks acquired and no foreign apps, real CUDA, same groups as native AVX2/SSE4.1 baseline, 1 warmup +64 timed repetitions per group for both resident and cold. 1392300/1392300 partition SAD/MV checks, 126 distinct windows/10710 partition outputs; terminal0. Repeated native CPU baseline with persistent 1/2 workers, 16380 repeated window checks, 126/126 exact. Both leases released, GPU0MiB; swap60/17674 unchanged. Relay only transport. No whole CTest rerun; new opt-in target build passed; prior75/75 inherited. Source SHA256 3ba8fe3fe7c2384e314ca129673ceb365087e9514db64704fe8dd8d6b4e11c5e, executable 712dd0a7fe829b8c14487777f4f7fb57aa6f5bd6a2f339d76242da75f7ae4ae4, PTX 738e6eaa48d3c53b69fed67f9a6ab8c0461b17d3506b2fe850a871ac97741950, inputs BBB 3a25e6bae1ee4147961c0884f1b66728d95c2970485b2c7a61020dfd21efe3fe, Misty a2122cdf0d268ad35808794468ff07ddb694a70b30cc77fa380c5ec6b2f09724 match B01 original capture/compile. Source commit a1ffda54dbaa39f49dcd45c1d080186862a543de, CMake 5bd3dd481beda2454ac67ee3a7ff10e9231edc61. Logs matched-{rdoq,fullpel}-{physical,native-post}.log under /home/cc/build/r9-full.ZNRBFb.

## RDOQ measured microseconds
| panel | jobs | coeffs | CPU1 | CPU2 | GPU pack | GPU wave | GPU total | GPU total p95 | H2D B | D2H B | rate/eob/quant tables |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|
| BBB |255|13392|124.335|72.687|123.536|369.341|492.974|858.193|243664|107646|8/7/9|
| Misty |255|67200|243.537|143.092|503.930|1055.06|1559.99|1570.08|1699416|538110|185/184/36|
CPU2/GPU total 0.14745/0.09173; GPU pack alone 1.70x/3.52x full CPU2 service. Wave includes dispatch, H2D, kernel, D2H and copy; not pure kernel timing. Original in-context RD accumulator equivalence and unsupported branches remain open. Distinct capture aggregation is not proof of simultaneous live readiness.

## Fullpel measured microseconds
| panel/shape | jobs | CPU1 | CPU2 | GPU resident | upload | cold | resident p95 | cold p95 | arena B |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| BBB sub |63|70.291|48.712|95.7985|138.275|239.120|101.263|268.823|540336|
| Misty full |35|86.790|58.794|84.7475|87.6065|179.644|125.927|181.310|305032|
| Misty sub |28|33.007|23.209|82.978|72.5845|162.221|84.097|170.561|238736|
CPU2/GPU resident 0.5085/0.6938/0.2797; cold 0.2037/0.3273/0.1431. All sampled Fullpel groups NOT_ADOPTED; do not extrapolate universal thresholds. Resident service includes descriptor/initial best transfer, scheduling and result readback; excludes initial pixel upload; cold includes pixel upload and wave, excludes retire/verification. Not actual full-frame traffic or live-ready grouping proof. HME earlier Misty255 resident benefit remains the only promising measured ME shape; no default route change.

## Experience / next
- Check invocation arguments explicitly in pinned launchers; failed argument attempt recorded and corrected. Both successful runs preserve existing correctness and release GPU immediately.
- Stop further standalone RDOQ kernel optimization unless a fused/resident route can eliminate the measured host packing and table movement. Misty has 185 distinct rate tables for255 TXBs, while BBB has8; table reuse is source/context-dependent, not a universal cache-hit assumption.
- Fullpel even resident is slower than current native AVX2 on all three captured groups. Keep native CPU for these shapes and for unknown/cold work. GPU is useful only if native-ready legal larger resident workloads or a different fused architecture are evidenced. Do not repeat broad encoder ablation already negative.
- B01/B02 matched cost gaps resolved as diagnostic; B01 broader live-ready/reference coverage and B02 original in-context RD/context evidence remain open; B03/C01 qualification dependencies unchanged. No #188 expenditure, holdout, release or candidate adoption. R9 remains3/13.
