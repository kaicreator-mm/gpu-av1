# V02 real ready-only sparse I inverse diagnostic and grouping boundary

Status: ACTUAL_CAUSAL_KEY_DIAGNOSTIC_PASS / THROUGHPUT_HOLD. No production promotion or final acceptance. Tested source 990a473d5f09869a8092bd797f656a645c202bf0, tree e2b5f5e5539c37a6a7d809a9b87f12867e942e10, native aae440c2f04aed67c8cbe5a78bfe62d48c776b23. R4 formal13/16, V02 active.

Implemented 13de73df907dee655bd785b505eb500ca105e029 and compile fix 990a473d5f09869a8092bd797f656a645c202bf0. New explicit C++ encode_key_sparse_diagnostic seam; legacy C ABI unchanged, no modification to shared neutral executor or P path. Ready candidates only for one resolved constant DC prediction (0..2 AC candidates); skip dense 5123-int construction in opt-in path. Sparse 80B request and 4104B reconstruction-only response; keep exact status/failure interpretation and CPU SSE/entropy/RD/causal commit. Reuse existing EventBatchQueue and previously qualified SM70 sparse cubin. Diagnostic executable native/tests/codec-av1/intra_sparse_real.cpp shares a single CUDA context, two in-flight slots, pinned host input/output, bounded cap32 candidates, explicit per-thread context attachment, proof before output release, identity remapping and same-strategy result comparison. Host admission, explicit SMT above8, both physical leases. No nested CPU physical executor: intentionally isolated direct I-frame raster with CPU anchor analysis, not yet the full resident I/P graph. Fault injection/quarantine qualification and shape-aware output reduction remain pending. No default change.

Actual V100 read-only job job_01M9DFPQGM00DM5744PKDPT52J: connection recovered, GPU idle, shared/project leases idle, available RAM62618648 KiB, disk302G free. /home/cc/media still only VID_20251219_081113.mp4, no Big Buck Bunny reference; no new video download or comparison claimed. All experiments use two previously qualified real HD frames alternating, not independent new content.

Actual job job_01M9DFYTY5009DM23F9QVK462V initial exact native b77ae2bd896671029e8de8a241343e57502b63db; compile failed due diagnostic Provider name collision with hetero::Provider; fixed with SparseProvider rename. Actual job job_01M9DG1E8R00FKYVPQ1J7BHRTT exit0 after exact native sync aae440c2f04aed67c8cbe5a78bfe62d48c776b23; full owned/integrated CMake build PASS, focused 4/4 CTest. Binary SHA256 08522e7831bddd9aff6aeaa756e434db5bfeac750e65ed0ea580ec9f6143294d. Reused actual candidate cubin SHA256 48866e9a157d7f7143e70d6362921e8017406a9dbd5cf89d7973ae05b61490a7, source pair 50e9be7636f2f59050185734edd8f7d1eeee9d0c7810e5a6e70fada2826b962d and pinned CPU algorithm 3894789a975f48ff914d85ab224814a969fe97ee08d03e0e45373d7c7605cafe. All verified. Both arms use 16 frames with same input/CPU affinities, CPU then GPU, same key-only codec algorithm, byte exact packet, recon, tile, proposals, canonical ledger and counts versus independently generated two CPU key references. Group time includes worker setup/actual encoding/comparison; excludes one-time provider setup and independent reference preparation. GPU output reconstructed byte-for-byte equal to CPU reference. Published two-frame IVF from checked equal reference, independently decoded by libaom-av1 and libdav1d, both matched reference raw recon for 4 and 16 worker arms.

Actual job job_01M9DG3KP600HT3RMNC8Z933AJ exit0: additional three 16-worker windows, same output exact. Results (single run per config, fixed CPU-before-GPU order; no robust statistical superiority claim):
| Workers | Window us | CPU ns | GPU ns | requests | candidates | physical groups | merged groups | peak jobs | peak in-flight | input bytes | Swap-in pages (whole diagnostic) |
|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
|4|25|1108739778|1588285292|25992|45192|16750|7286|4|2|3615360|5|
|16|25|562910382|694350590|25992|45192|9434|7035|11|2|3615360|8|
|16|0|754561450|808113522|25992|45192|15664|4895|11|2|3615360|2|
|16|100|706779297|839680415|25992|45192|4878|4424|15|2|3615360|0|
|16|250|804498314|919818273|25992|45192|2319|2315|16|1|3615360|0|

Five actual diagnostic arms, 80 GPU I frames and 80 paired CPU I frames (plus reference preparations), 129960 ready requests and 225960 actual GPU inverse candidates. GPU candidate output consumed in true causal RD, no CPU inverse fallback. All 80 GPU key outputs exact vs independent CPU references. Larger window increases mean candidates/group: 0us2.89,25us4.79,100us9.26,250us19.49; however throughput penalty vs paired CPU remains in every arm. 16-worker 25us 28.424->23.043 FPS (-18.93%); 4-worker 25us14.43->10.07 FPS (-30.19%). 250us reduces launches vs25us by75.42% but stalls causal owners; not a universal best. Prior offline trace crossover is not a production ready-time crossover. Next increase ready candidates per leaf without changing causal semantics, first independent U/V planes (or all planes of a 32x32 leaf), then compact active reconstruction transfer and/or device-side candidate evaluation. Retain CPU for latency-sensitive cases, avoid simply expanding wait window. Need actual producer integration into resident shared I/P graph with explicit resource ownership, fault cases and measured end-to-end benefit.

Full CTest after actual diagnostic: owned67/68 (hetero_prepared_routes_real explicit swap quiet only), integrated58/58. No relabeling formal gate. Existing original --event-gops 4 run with exact current native, 4 GOPs/8 frames, all32 eight-file comparisons exact to historical qualified baseline, diagnostic opt-in incidental Swap-in. No default regression observed within this scope; not full qualification. Terminal actual job job_01M9DG4QP000EXZMG7X0ZEACDE: GPU0 MiB/0%, no compute apps, both leases idle, reference video still absent. No system config change, no deletion/other process stop.

Evidence /home/cc/build/hw-r5-r4-o04.szjiV4/v02-causal-sparse.YzHcti:
- build-owned.log 6dc76eabc9dbd5c6a1fbe1b0ee76d07c462047bc5c4887355258b173243baf05
- build-owned-fixed.log 954cdf4bef140125100890f5de2a083ab7d24abb5769eab5605a5b1d17fcec5c
- build-integrated.log e4d9030c5b7a99e3518144f0a06dac234b544d10b4f1371194833070570ae63d
- ctest-focused.log 787f2aacf761241b8bb8764bf84563dcde8c6157a693d7ae7e7caa0b28020f94
- key-4.log f253c0a7f786f8eadc9642a04780ab2b066e16ea7ba71ca5cce8f0c1e702d93f
- key-16.log cd49f9701c62e60ace37726b44faf60008898c169d0852a0c8914a63f5558d7f
- key-16-w0.log d65e85e2294c40f029eb3b8e71a048413a6095d11d6af4ef43f9335b9c0f29bf
- key-16-w100.log b7e62c173998144349b865ec4bcb94924199b062d42fac99c32a595322f34674
- key-16-w250.log 0b980877e2fa1e3b3f0a2c6934669c2671d51bcd5035d14364069802b22d1562
- ctest-owned.log 238d653dcf39db4aa3bf1770666d4d2e68fcdd49979ad32d8469a479be5eba68
- ctest-integrated.log 59b51be253ce93aa279b85bd11568beae57424ed759473535660880bef068681
- baseline-ip.log f6251ce46e396da67d2981e427eae194ef10548b67d6f0f246128b38ff5b5a87
- key-4/key-16.ivf same SHA256 01dd8ac7d9a3bce901646f8a81ae147b7be3b4691e3834f0857aacfb40ce68c2
- key-4/key-16.yuv same SHA256 82b3045e33b3331f4d785807b2abf19f822277460e35427a5e1b9f5e5d11fbbc
