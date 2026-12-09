# HW-R5 R4 V02 — workload placement policy and actual AV1 validation

Status: scoped implementation and physical correctness PASS; whole-GOP GPU residency / throughput NOT ACCEPTED. R4 remains in force; no new architecture or revision.

Source: 8dbcb10d6be23ef883b4b23a413046e32fa8f741, CPU ABI repair 949c6b6a5824e8e3cccd1d757f7cf360c6913051. Tested native tree: 7b6c9385a15a10103d6911eba654909445e661b7.

Generic planner: PlanLimits placement supports earliest_finish (unchanged default), prefer_cuda, prefer_cpu, minimize_transfer. Preferred kind and incremental transfer bytes rank legal candidates before estimated finish; no override of admission, capacity or proof. Bounded greedy selection, not globally optimal search. Tests cover preferred device, no legal GPU / capacity fallback, transfer minimization, invalid policy, and intermediate version retention in a multi-op GPU chain. AV1 inverse session declares CPU and CUDA implementations and selects GPU-first by default, with an explicit CPU-first control; generated plan determines actual route. Native CPU ABI must be called per block, not arbitrary physical batch.

Physical validation on V100, not jump host. Job job_01M9CM8WWS00A1HVK6PWQ6VNY8, exit 0. Evidence directory /home/cc/build/hw-r5-r4-o04.szjiV4/v02-placement-final.jqIVl8. Owned build and CTest 56/56, integrated build and CTest 58/58. All six actual I/P encodes on previously qualified real-video frame pairs matched original CPU reference and same-run CPU baseline IVF, reconstruction YUV, ledger, proposals and tile; key ledger/proposals/tile matched original; libaom and libdav1d decode each IVF byte-exact to its reconstruction.

| Resolution | Route | Encoder wall ms | CUDA launches | CPU inverse batches | H2D bytes | D2H bytes |
|---|---|---:|---:|---:|---:|---:|
|640x384|Pure CPU|108.163|0|n/a|0|0|
|640x384|GPU-first|205.775|24|0|18565752|33406032|
|640x384|CPU-first|199.768|0|24|0|0|
|1920x1080|Pure CPU|724.172|0|n/a|0|0|
|1920x1080|GPU-first|1220.217|167|0|116148656|208990496|
|1920x1080|CPU-first|1178.913|0|167|0|0|

GPU-first: 906 / 5668 blocks checked against full CPU oracle, zero failed wire, 96 / 668 GPU proofs, 60 / 510 normative RD commits. CPU-first: zero GPU launches and transfers, 48 / 334 CPU inverse proofs; still uses the hybrid session with CUDA context/pinned host allocation. These are single-run internal encoder timings, not production throughput qualification. Peak GPU inverse device bytes 4941116 / 5162360. Fault injection after actual GPU launch: no partial GOP, quiescent, retry rejected, committed inverse batches zero. Swap counters unchanged; no compute applications after each arm, final memory 0 MiB (instant utilization sample 8%).

Input SHA256: small d7933de4c2b238eda6ec51f0a6fbc86598a29c5997a46b2d206d13db72f8fd4f; HD 50e9be7636f2f59050185734edd8f7d1eeee9d0c7810e5a6e70fada2826b962d. CPU library 3894789a975f48ff914d85ab224814a969fe97ee08d03e0e45373d7c7605cafe; cubin 2799d9bd75e0fea97ae78be0470d5d0b1b0d248c6cb7e5f58af9318a2c32563c.

Retained failures: job_01M9CKY11T00GM6CPETGQ9M23H passed 56/56 and 58/58, but fresh media decode emitted errors and did not provide valid GPU evidence; job_01M9CM2ZF400EQ054KHXWA1PGQ passed small CPU/GPU-first exact output, failed CPU-first native batch ABI; fixed in 949c6b6a.

Remaining: actual AV1 integration still partitions inverse into host-committed batches; GPU preference alone does not remove wire copies or host round trips. Full GPU-resident compute chain and reference lifetime, task-wide policy propagation including online feedback, calibrated latency/throughput and real multi-frame windows are not qualified. Current inverse profile is restricted (64 MiB device cap), not the complete V100 utilization objective. No GDS evidence, no claims of direct storage access, no production promotion. Next target: actual multi-operation device-resident graph with minimal host-visible results; reuse existing R4 framework and evidence. Do not infer improvement from different input content or treat scoped correctness as performance acceptance.
