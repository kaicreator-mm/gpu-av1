# D03 M01/M02 — actual Volta Driver API microbenchmarks
Date 2026-11-30. Separate research branch based on frozen G06-A 451289bd5c0e8c92f3a00d0c3fd1ea8b542af2bb, whose branch and #9 acceptance scope are unchanged. User authorized V100 diagnostics. No encoding algorithm, GPU G06 prototype, production acceptance, or architecture freeze.
 
## Evidence
V100-SXM2 16GB, SM70, driver 580.178.04, initial idle 0 MiB/0% at 37 C, no reported compute processes. Gateway via existing SSH route. Both runs checked no listed GPU compute consumers immediately before execution. No exclusive scheduler lock, so not a proof of uncontended host. PTX JIT .version 6.0 .target sm_70; Python ctypes Driver API, no toolkit installation. Actual executed source extracted verbatim from successful Gateway job heredocs (only terminal blank line normalization) into copy-launch.py and async-graph.py; corresponding logs are raw stdout. Job IDs job_01M8NSMPF700M96VG6WV3YKTNW and job_01M8NSPDKM004J8WK3MZJM12R1. Both exit succeeded; allocation/context cleanup in finally. No ongoing GPU job.
 
M01: 4KiB–64MiB synchronous H2D/D2H, pageable/pinned host, warmup, 3 repetitions, wall-clock median/min/max per copy, 4–64 copies per repetition depending on size. Entire roundtrip buffer checked against initialized byte pattern. Decimal GB/s.
| bytes | pageable H2D GB/s | pageable D2H GB/s | pinned H2D GB/s | pinned D2H GB/s |
|---:|---:|---:|---:|---:|
|4096|0.677|0.522|0.561|0.590|
|65536|3.491|3.475|5.243|5.607|
|1048576|6.321|5.111|11.623|12.140|
|8388608|10.921|8.128|12.578|13.042|
|33554432|9.222|8.657|12.706|13.164|
|67108864|9.038|8.749|12.726|13.183|
4KiB pinned H2D 7.3059 us + D2H 6.9383 us = 14.2442 us from separate measured medians, not direct combined roundtrip. Actual combined 64 serial pinned roundtrips measured in async-graph.py at 964.2872 us (15.067 us/roundtrip); queued same-stream async batch 541.005 us (8.453 us/roundtrip), ratio 1.782. For 64KiB ratio 1.370, for 1MiB 1.017. No overlap of independent streams tested; no PCIe negotiated link or theoretical maximum claimed.
 
M02: empty PTX 32-thread kernel, 1000 launches per batch, host elapsed incl synchronization median 2.8664 us/launch; CUDA event batch 2.8590 us/launch includes dispatch/idle, not pure device kernel time; host launch+sync each median 6.6542 us. Distinct Graph test uses ordered one-thread increment kernels, checks final counter for warmup and every measured series; repeated graphs instantiated once, no update/rebuild overhead in replay measurements. Three repeats, 100 batches for <=64 nodes, 30 for 256 nodes.
| nodes | ordinary host batch median us | graph replay median us | speedup |
|---:|---:|---:|---:|
|1|7.2794|5.7503|1.266|
|16|53.3520|22.0978|2.414|
|64|193.9184|74.3236|2.609|
|256|765.2560|284.3434|2.691|
Graph instantiation varies 27.73–354.024 us in this run (first graph includes one-time effects); do not treat as amortized free. Actual graph output counter checked for each chain; no codec algorithm executed.
 
## Architecture implications (provisional)
4K60 64SB one serial frontier has 8.17 us/SB aggregate budget. Even direct 4KiB roundtrip exceeds it before any encoding work; even batch-averaged 4KiB async transfer is 8.45 us per roundtrip in this particular test. This falsifies a naive design with that transfer pattern on a single serialized critical path, not all CPU/GPU hybrid designs. Favor GPU-resident candidate state, compact batched token/decision exchange, graph replay for repeated fixed-shape launch DAGs, kernel fusion and legal independent work. Graph speedup here measures launch-bound tiny kernels, NOT AV1 encode speedup; real compute, dynamic graph updates, CDF/recon dependencies and contention will reduce or alter gains. Device-local persistent scheduler remains candidate only; no cross-CTA spin. Initial experiment design should compare host graph, plain launch and fused kernels with identical actual work.
 
Full D03 remains open: true toolchain SM70 compilation/sanitizers, async independent streams, GPU clocks/load/PCI link trace, M03–M07 candidate algorithms and matched quality. No GPU algorithm gate bypass. Scripts are diagnostic only, run exclusively when resource coordination permits; no installation or changes to existing V100 projects. G06-A frozen design branch not modified.
