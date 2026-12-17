# R9 architecture and reusable assets

Status: retrospective of completed scoped R9, not a new release or activated revision. Measured snapshot 7b34acca7cd33e218f5e468091cd6f88d2570cec.

## Ownership and data flow
SVT owns picture decisions, reference lifecycle, mode decisions, rate control, reconstruction and entropy/CDF. R8 owns typed device plans, credits, events, resource admission and versioned resident data. R9 adapts native-ready HME/Fullpel and TXB chains to those contracts; it must not create a competing global scheduler.

Native input -> SVT legal ready boundary -> resource/shape admission -> native SIMD OR resident upload + typed device frontier -> completion proof -> native consumer -> bitstream. The reference lease outlives every device reader; no eviction/recycle before terminal proof. On unsupported/busy work use native before dispatch. On admitted failure drain and propagate; never silently retry partially emitted output.

## Asset map
| Asset | Reuse | Boundary |
|---|---|---|
| R8 typed scheduler, event and credit ledger | All new device stages | Do not fork global scheduler |
| A01 build_pinned_svt.sh, smoke_pinned_svt.sh | Exact upstream and CPU smoke | Not full live GPU rebuild |
| A02 stage/trace captures and analyzer | Ownership, legal ready boundaries | Trace concurrency is not legal GPU batching |
| me/live and residency/resident_ready_me.hpp | HME/Fullpel descriptors, resident cache, owner | Current small native groups and segment lifetimes |
| rdoq/audit and rdoq/live | Native RD reference, supported TXB | Not all optimize_b variants |
| fused/transform | SM70 DCT/quant experiments | Selected intra luma TX16/32, not full reconstruction |
| residency/physical_mixed_me_rd.cpp | Matched serial/mixed physical replay | Independent capture, not native overlap |
| run_native_r9.py | Native default and explicit residual route | Busy fallback verified, direct admitted CLI not verified |
| evaluate_r9.py and E01 results | Paired useful throughput and quality | Two nonholdout panels, not formal qualification |
| F01_NO_CANDIDATE_FREEZE.json | Exact research provenance | No formal candidate |

Paths above relative to native/modules/codec-av1/svt_port except R8 and design receipts. See TASK_DAG.json for exact receipt names and Z01 runbook for commands. Preserve original capture and binary hashes, never treat a regenerated DSO as a historical measurement.

## Empirical lessons
- Native HME actual groups four searches; observed same-pair active jobs 8/24 on BBB/Misty is not proof of legal cross-owner aggregation. Resident Misty 255-window HME 1.320x CPU2, cold 0.083x. Model estimates 47 equal resident batches for local parity and 75 for 1.10x, not measured legal reuse.
- Matched Fullpel resident 0.509/0.694/0.280x CPU2; RDOQ 0.147/0.092x CPU2. RDOQ packing alone 1.70/3.52x complete CPU service. Do not promote these isolated routes.
- Independent mixed replay 1.11052x vs serial GPU, peak four operations in flight; no proof of simultaneous kernels, live joint waves absent in measured route.
- E01 live medians ME 0.970457, RDOQ 0.873074, combined 0.850049, residual modes 0.751966/0.810175/0.810226. All 24 paired comparisons below 1.10x. Two-panel exact bitstreams do not establish formal rate-distortion curves.
- Keep negative outcomes as reusable constraints. No new experiments performed in this documentation delta.
