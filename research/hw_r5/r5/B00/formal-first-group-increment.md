# B00 actual approved matrix first group

Inherited B00 claim #99/7556052099, exact Owner approval #99/7580895118 and independent holdout custody #99/7581733290. No holdout paths/media accessed. Approved protocol a53273c5b090057da6745ef73e11045738c1fa02e0efecf4c1e7b417c9e03857, tuning 970f342bb7160da6d1223029f7b0491d2aea18cfb09bb174ab8d790a8b402115, matrix 9eedaba908c5c3afc13dcc0b5fc1f8304fae045286e9416e6106ce216e4f7e03, custody 9121f114ed70d245c22aa3b19b0e5999a39ac393cf469ad2a03bc9a63902a4a8.

Implementation ed2a7446c879aee4aea38fee58c27dc50198fae7; formal_matrix_runner.py SHA256 e6df017d0caa2cf2c18b26151a62ed0adbb7df7ab728908d3246daaff66d30f9 actual and GitHub readback match. Actual V100-host CPU job job_01M9FTS3EM00GYTB3BFBHD8RRM exit0, py_compile, exact approved plan and actual source/tool pins, first ordered four arms BBB CRF28, each 1920x1080 YUV420 360 frames, 30fps GOP120 threads16. All four real AV1 streams dual-decoder exact, GOP [0,120,240], strict zero swap-in/out and cgroup 48GiB memory max/zero swap/16 CPU affinity/1024 task cap, peak 6410031104 bytes. Both original leases acquired for formal isolation, released on terminal service success, GPU no context, final 0MiB and no locks. Service runtime110.613s, not encode-only time. No benchmark interference or product qualification claimed beyond recorded guards.

| arm | encode fps | PSNR dB | SSIM | payload bps |
|---|---:|---:|---:|---:|
|svt-p10|142.001668|48.141071|0.992781|2059550|
|svt-p12|215.298782|47.636469|0.992392|2100732.6667|
|aom-good8|6.637184|46.995820|0.991638|2316331.3333|
|aom-rt8|70.230573|44.963638|0.988215|1876757.3333|

Evidence durable /home/cc/build/hw-r5-r5/b00-formal.AnJlnL/actual, envelopes ordinals0..3 SHA256 respectively 4be9aa297d15c71ba0d1992046a3a645b310040cfc085114735ed29339ce6b3b, 2eddda95833649f28ea5422aa8a2e1b7013ec1651fb475e1fec6dce818745b13, 4e4ecd85d47ac185884e3006c0c34607190361eb5e4cab6120b4fe3501f15345, 2d3c835e1ae25b0804c810c3543afca95d80ee5d1bd900a81a48ea1dcca91eb0. All actual jobs terminal.

Continuation: one ordered group per dedicated service, verified contiguous prefix and artifact hashes, never overwrite or auto-retry partial failed group. Execute from the exact staged directory on cc, not relay:
```sh
D=/home/cc/build/hw-r5-r5/b00-formal.AnJlnL
systemd-run --user --wait --pipe --collect -p MemoryAccounting=yes -p MemoryMax=48G -p MemorySwapMax=0 -p TasksMax=1024 -p CPUAffinity=0-15 -p RuntimeMaxSec=900 /usr/bin/python3 "$D/formal_matrix_runner.py" --protocol "$D/protocol-draft.json" --tuning "$D/tuning-manifest.json" --pins /home/cc/build/hw-r5-r5/b00-source.jT7wfr/tools.json --out "$D/actual"
```
Stop on first failure, preserve raw output. Do not treat prefix rehash as independent provenance; final full 144 receipt aggregation and independent review required. Per-group lease releases between services; do not hold GPU for CPU outside formal isolation. 4/144 completed, remaining 35 groups plus prospectively specified whole-BBB operating point and actual full comparator run, eligibility/curve checks. No same-quality throughput comparison from CRF28, no anchor selected. Full-clip exact operating-point rule needs prospectively recorded decision before execution, not inferred from this result.

Experience: separate encoding-only time from full verification wall time; compare identical quality rather than equal CRF. Actual strict GOP, dual decoders and cgroup peak are stronger than idle samples. Preserve per-arm receipt and matrix order, including expensive comparator. Avoid cutting slow arms or retrospectively selecting a favorable anchor. Formal isolation leases held only during bounded groups and released immediately, GPU not used.
