# B01/B02 — native Fullpel SIMD and extracted full RDOQ CPU cost baselines

Status: two CPU benchmark entries implemented and measured on exact existing captures. Physical matched Fullpel/RDOQ performance and independent native accumulated RD cost/context verification remain open. No new kernel variants or production route changes. R9 remains3/13.

## Actual attempts
- job_01M9ZC91E300SDG70HKRQ9N69Z: V100 occupied by foreign PID506637,13458MiB, total13461MiB/free2684MiB, sampled utilization71%, pswpin60/pswpout2265. No lease or CUDA dispatch. Reviewed native Fullpel eight-candidate and single-candidate paths, RTCD mapping and pinned generated optimize_b. One read-only grep attempt returned empty output; narrower repeat job_01M9ZCBFJQ00A2FG6A1RJK714B confirmed native function signatures and aligned scratch requirements. Prior actual HME and full encoder ablation complete; all measured GPU routes NOT_ADOPTED.
- Implemented me/benchmark_native_fullpel.cpp and build_native_fullpel_benchmark.py. Reuse exact upstream AVX2 leaf/parent eight-point search and AVX2 single-point leaf plus SSE4.1 parent reduction selected by original x86 RTCD. Reconstruct original Morton order, search order, prior 85 SAD/MV entries and original sub-SAD/full-SAD semantics on captured buffers. Additional guard padding and aligned scratch; no replacement SAD arithmetic or dummy unresolved functions. Verify source byte-identical to A01 pinned unmodified source, retain configured Ninja compiler flags, add function/data sections and link GC. This is the original native optimized compute path on packed captured windows, not the entire SVT ME pipeline or original physical memory layout. Persistent1/2 CPU workers,1 warm-up+64 timed iterations, group by source and sub/full SAD. Timing includes reset of prior result state, worker barrier and output writes, excludes capture parsing, verification and worker creation.
- job_01M9ZCD8S600FPP6JHKQSG3MEN: build succeeded,126/126 distinct native captured windows exact for all10710 partition SAD/MV results. Repeated warm-up/timed checks16380 windows /1392300 partition pairs (plus initial126/10710 checks). Pinned upstream AVX2 SHA256 31b55e5dfa94ccd1d871208edeb5ab24c2b065a1dea951ff125739b2955078f6; SSE4.1 SHA256 c11f0fb42b0ed01b2955b90ed86585b487e24f57d0573fd6f26e836c806be5c2. Output /home/cc/build/r9-native-fullpel-1797423280/results.log. Executable SHA256 0bd124777ee358179beadf622d64faa91960e922df64a14ca847b1cb0c004949. Foreign PID506637 unchanged, VRAM13460MiB, swap counters unchanged.
- Added rdoq/benchmark_cpu_rdoq.cpp and explicit r9_benchmark_cpu_rdoq EXCLUDE_FROM_ALL CMake target. Use pinned existing generated full optimize_b host implementation, not an EOB-only proxy, and exact original pre-RDOQ q/dq/EOB, coefficient, scan, dequant/iqmatrix and rate/context snapshots. Compare outputs with actual native saved post-RDOQ q/dq/EOB. Preallocated per-job output, reset each iteration, same persistent1/2-worker measurement method with1 warm-up+64 timed repetitions. This measures extracted upstream algorithm CPU cost, not the original in-context SVT optimize_b symbol or independently exported accumulated rate/dist. Prior original native captured final coefficient/context evidence retained without expanding scope.
- job_01M9ZCFTAC00FZ8TEX129PN648: strict incremental build2/2,510/510 distinct captured TXBs exact,80592 coeffs across distinct inputs,66300 repeated warm-up/timed TXB result checks (plus510 preflight), all match native q/dq/EOB. Logs /home/cc/build/r9-full.ZNRBFb/rdoq-cpu-benchmark{,-build}.log. Executable SHA256 f7a679498875ea4b66240ef4e0220577989bfc747d6bfbd84d2e0f7419e4a36b. Foreign PID506637 unchanged13460MiB; pswpin60/pswpout2265 unchanged. CPU nice10/taskset0-1 builds,0-3 benchmark; relay transport only. No new full CTest, prior75/75 inherited; no production C++ or CUDA algorithm modifications.

## Actual native CPU cost measurements (microseconds per complete group)
| Fullpel group | count | 1-worker median/p95 | 2-worker median/p95 |
|---|---:|---:|---:|
| BBB sub-SAD |63|92.657 /103.141|35.808 /111.956|
| Misty full-SAD |35|56.276 /81.852|37.183 /38.818|
| Misty sub-SAD |28|20.592 /21.336|18.242 /19.779|

| Extracted full RDOQ | TXBs / coefficients | 1-worker median/p95 | 2-worker median/p95 |
|---|---:|---:|---:|
| BBB |255 /13392|123.554 /139.883|73.594 /82.697|
| Misty |255 /67200|242.281 /256.923|146.797 /172.910|

CPU measurements taken while foreign GPU workload active, not exclusive host. Large BBB Fullpel two-worker p95 variation especially notable. Compare against same input/group and current CPU baseline when GPU idle, not previous mixed-service timings or unrelated selected native batches. Do not infer physical GPU speed or a universal threshold from these measurements.

## Source identities
- benchmark_native_fullpel.cpp SHA256 9938fa324f1ac5144d9992f1743320e605fdf91878723bd714eb31d917897fa8 commit 705ea4765b266d836e7bd85bbd2ccac7e2c036d2
- build_native_fullpel_benchmark.py SHA256 12ebfbae09ff1d04917b84f88cd2cc5bfd1c8d7f6ea57dcf090f8e07af7164c5 commit a9d831b2dd4518d01feb83729155ea5efe7375f9
- benchmark_cpu_rdoq.cpp SHA256 7f33bf2eff412141c9bdf4cefe500cf0f499cc73c08b704eb7db524345cb3bff commit b28897ecc44161790a21d41f1ebd17683b582da8
- CMakeLists.txt SHA256 c3bd6dde9337aec5a5b31f40c5f3e5eb326640edad9e741d351eec28a9123991 commit 551163b496401cbb4aa8e00dc907b636ca0b6aea

## Experience / remaining
- Match the upstream SIMD algorithm and native search state, not a project scalar reference; preserve the native initial-best state and eight-candidate ordering. Reuse verified pinned code and configured flags instead of duplicating optimizations.
- RDOQ complete extracted host algorithm is a meaningful matched compute baseline but does not certify separately exported original internal RD costs, unobserved branches, or production qualification. Keep native fallback. Previously measured native end-to-end GPU ME/RDOQ/combined and three residual candidates all NOT_ADOPTED.
- Next focus same-input Fullpel and RDOQ GPU cost against these CPU groups (including transfer/owner costs), then bounded negative engineering closure under unchanged contracts. Do not add speculative kernels or repeat the completed native four-arm ablation. B01/B02/B03/C01 IN_PROGRESS and formal gates remain open; no #188 expenditure, holdout, independent verdict, adoption or release.
