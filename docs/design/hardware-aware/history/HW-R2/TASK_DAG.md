# Hardware-aware implementation Task DAG HW-R2

Parent #28. Active DAG: TASK_DAG.json. Replaces HW-R1 execution order; archived HW-R1 in history/HW-R1/. Inherits 131 effective units and both slice receipts; no new runtime qualification claimed.

## Stage S — scheduling first

| Task | Dependencies | Status | Acceptance |
|---|---|---|---|
| S01 Hardware capability and resource model | — | in_progress | Versioned CPU topology/ISA and GPU capability/resource profile, explicit unknowns; capability checks in runtime; no GPU access while occupied. |
| S02 Unified operation and algorithm interfaces | S01 | in_progress | Actual operation contracts for existing CPU and CUDA paths, variant capability/shape/residency/resource/qualification metadata, registry consumed by scheduler; portable reference and exact/strategy separation. |
| S03 AV1 compute dependencies and ordered commit | S02 | in_progress | Actual codec request identity, reference/trial epochs, ready dependencies and completion/commit rules; independent and dependent cases tested; no early commit. |
| S04 Data layout, residency and memory lifecycle | S01, S02 | in_progress | Typed layouts and ownership/epoch rules for host/device inputs and resident reference data, bounded allocation/scratch/queue, completion and cleanup; exercise actual paths using existing algorithms. |
| S05 Common AV1 compute scheduler | S03, S04 | in_progress | Bounded ready frontier and execution plan, result identity, resource accounting and ordered consumer; actual scheduling of existing operations, failure closed; no generic framework. |
| S06 CPU-specific scheduling policy | S05 | pending | Runtime capability-aware selection, cache/affinity and bounded batch/thread policy for existing CPU operations; actual codec parity; explicit conservative default. |
| S07 SM70-specific scheduling policy | S05 | in_progress | Select eligible existing kernels and launch/batch/residency policy using actual bounds, preserve dependencies and resource caps; protocol/compile tests, idle physical comparison required. |
| S08 Measurement and scheduling cost model | S06, S07 | in_progress | Versioned stage/workload evidence and cost-based planning on measured inputs, explicit unknown/stale policy; overlap-aware accounting; actual CPU and idle V100 A/B with separate instrumented runs. |
| S09 Integrated scheduler qualification with existing algorithms | S08 | pending | Host: S01-S08 host criteria, actual policy selection and dependency-safe dispatch, CPU/emulated ledger/IVF/recon exact, fresh dual decoders, resource/failure/cleanup tests and SM70 build. Physical: idle V100 real dispatch, same-host timing, resource and cleanup evidence. Record host/physical independently. |

## Stage A — hardware-specific AV1 algorithms (after S09 host acceptance)

| Task | Dependencies | Status | Acceptance |
|---|---|---|---|
| A01 CPU SIMD and native algorithm specialization | S09 | deferred | New CPU variants for measured hot operations, ISA checks and exact parity under S scheduler; benchmark applicability, preserve reference. |
| A02 SM70 inverse transform and reconstruction specialization | S09 | deferred | TX16/TX32 sparse integer transform, layout/Warp/ISA specialization as justified; exact error/recon/SSE parity, resource inspection, physical cost evidence. |
| A03 SM70 prediction and motion search specialization | S09 | deferred | Hardware-aware prediction, motion search and data reuse using S interfaces; exact or separately qualified strategy, actual codec integration. |
| A04 SM70 loop filter specialization | S09 | deferred | Exact deblock/CDEF/restoration operations, causal reference publication, actual codec/standard decoder parity and physical qualification. |
| A05 Hardware-specific fused algorithms | A02, A03, A04 | deferred | Fuse eligible candidate evaluation and intermediate reuse with S scheduler; exact or separate strategy qualification, whole critical-path cost. |

## Stage I — integration and delivery

| Task | Dependencies | Status | Acceptance |
|---|---|---|---|
| I01 Scheduler and algorithm combination tuning | A01, A02, A03, A04, A05 | pending | Physical S09 pass and A qualification, same-host stage/ABBA and workload-specific cost selection; bounded resources and exact/strategy contracts. |
| I02 Real video and native 1080p qualification | I01 | pending | Actual native 1080p/multi-GOP/rate control; standard decoders, real-video quality/RD/throughput and reproducibility. |
| I03 FFmpeg integration and cumulative delivery | I02 | pending | Usable FFmpeg integration, resource and failure behavior, actual end-to-end delivery evidence and cumulative acceptance. |

## Execution rules and stage boundary

- Scheduling-first: S01-S09 before new A-stage algorithm implementation; use existing algorithms in S stage.
- S01-S08 host criteria and S09 host acceptance permit offline A-stage work while V100 is busy. S09 physical acceptance remains mandatory before physical A qualification or default promotion; do not mark S09 complete until both pass.
- Dependencies govern acceptance; runnable slices within S stage can overlap, but no A-stage new implementation before S09 host pass. S04 and S03 can progress in parallel; S06/S07 independently after S05. I-stage delivery preparation may reuse existing assets without beginning A implementation or claiming acceptance.
- No fabricated measured costs or physical evidence; unknown costs use conservative policy; retain explicit opt-in and fail-closed resource/idle guards.
- No ordinary independent-review gates; implementation, tests, fixes, durable receipts; GitHub is source of truth.

## Immediate implementation

S01–S04 host-capable work first, then S05, S06/S07, S08 and integrated S09. Existing native/AVX2, generic CUDA compact/frontier and prepared transaction are inputs for scheduling validation. New TX16/TX32 Warp/sparse specializations and other new algorithms wait for S09 host acceptance. V100 unavailable: no GPU access, continue S host work. Physical qualification explicitly remains open.

## Inheritance by task

- S01: HW01 CPU ISA/affinity and existing SM70 admission.
- S02: HW02/HW03 byte SSE operation and registry.
- S03: HW02/HW07 immutable root-plane frontier.
- S04: Existing compact transport, bounded buffers and G05 lifecycle.
- S05: HW04/HW07 actual bounded root-plane planner.
- S06: Reuse prior AVX2 SSE dispatch as candidate algorithm, not a completed scheduler.
- S07: HW07 frontier 980 fewer emulated requests; existing compact and prepared Driver paths.
- S08: HW01 stage hooks; historical timings and local SSE benchmark.
- S09: Historical codec and physical receipts are reference evidence only.
- A01: HW05 AVX2 SSE already implemented and verified locally; further work deferred.
- A02: HW06 pending; reuse generic inverse and compact kernels.
- A03: Reuse prior motion and fractional prediction evidence.
- A04: Reuse existing native deblock/CDEF/restoration.
- A05: Reuse prior fused native anchor and compact score evidence.
- I01: Historical timing baselines retained.
- I02: Existing bounded geometry and stream receipts retained.
- I03: Existing integration preparation retained.

## HW-R2 slice 01 implementation progress

- S01: partial: actual CPU affinity/ISA/cache/core/package/NUMA; Driver SM70 attribute query code and labeled emulated profile; physical resource discovery and measured topology pending.
- S02: partial: existing full/compact/frontier score variant layout/capability/qualification contracts consumed by AdaptiveGPU; unified CPU/CUDA operation registry and policy pending.
- S03: partial: actual filtered reference publication and next-frame digest check; immutable frontier trial/reference epoch admission; general child/cross-leaf readiness pending.
- S04: partial: actual bounded synchronous pair-buffer transaction and ownership checks, poison/retire and validated completion; device resident frame/async lifetime pending.

Evidence: research/g06i/results/hw-r2-slice01.json. S01–S04 remain partial. Next unify existing operation admission and build actual bounded execution plan/ready scheduler S05; do not introduce A-stage algorithms. Both S09 gates remain pending.

## HW-R2 slice 02 implementation progress

- S02: partial: shared exact AC score operation and CPU reference/CUDA compact/frontier implementation metadata consumed by bounded execution planner; byte SSE registry retained; additional operation contracts pending.
- S03: partial: actual CPU/CUDA root-plane wave with snapshot identity and ordered consumption, next wave/frame publication blocked until complete; child/cross-leaf graph pending.
- S05: partial: actual bounded execution plan and ready/running/complete/poisoned wave state, policy dispatch, all-result validation and causal consumer; 599 waves/1579 groups/2629 AC in both CPU and GPU frontier paths; general scheduler/residency/cost pending.

Evidence: research/g06i/results/hw-r2-slice02.json. CPU scheduler opt-in and CUDA frontier actual root wave consumption; original compact default remains reference. No physical GPU or new performance qualification. Next extend safe numeric child-transform readiness and residency, remove repeated packing and develop CPU/SM70 policies; S09 gates unchanged.

## HW-R2 slice 03 implementation progress

- S03: partial: fixed inter child numeric readiness within one tree trial and reference epoch; disjoint child bounds, causal RD/entropy context consumption, 1663 child waves/3764 groups/6690 AC; cross-tree/leaf and intra dependencies remain ordered.
- S05: partial: actual CPU and CUDA root/child wave planning, one mixed ABI pack per dispatch, CPU validation without CUDA serialization; 2262 waves/5343 groups/9319 AC; scheduler plan timing separate from backend; broader scheduling and resource policy pending.
- S07: partial: existing SM70 frontier consumes prepared child wave batches, host-emulated launches 4603->2502 with unchanged AC set; no hardware-specific resource/cost policy or physical qualification yet.

Evidence: research/g06i/results/hw-r2-slice03.json. Next prioritize S04 residency, S06/S07 hardware policies and S08 cost model. No new algorithm, physical GPU speed claim or S09 pass.

## HW-R2 slice 04 implementation progress

- S04: partial: existing bounded pair buffers and immutable group prediction reused for paired Native descriptors; resident frame ownership and asynchronous lifetime still pending.
- S06: partial: actual L2/affinity-aware CPU pairing using existing two-candidate ABI and single worker; 5343->4999 scheduled native calls, 5583->5239 total native calls; multiworker resource ownership and measured policy qualification pending.
- S07: partial: opt-in SM70 block/candidate limit based on known SM/Warp/thread/scratch resources; conservative single-group unknown policy; actual fixture split 1/2/3 dispatches; full emulated 2502 launches, physical qualification pending.
- S08: partial: bounded workload-shape host elapsed observations, profile/artifact/runtime identity, 74 buckets/2262 dispatches per CPU and emulated CUDA resource arm; emulation labeled, no cost-driven automatic selection or calibrated device evidence.

Evidence: research/g06i/results/hw-r2-slice04.json. Resource-aware scheduling now consumes existing CPU/CUDA operations; no calibrated performance claim. S04 device residency and S08 measured-cost selection remain open. Next implement these directly, then S09 host closure. No new algorithms before S09 host pass.

## HW-R2 slice 05 implementation progress

S08: CPU actual matched ABBA calibration and measured-cost selection with conservative fallback. 32 shapes/1024 measurements, 1477 of 1632 multi-group waves covered. No paired shape qualified; preserve reference for all waves. Avoid optimizing call count in isolation. Evidence: research/g06i/results/hw-r2-slice05.json. S04 and S06 remain open; no physical CUDA evidence or S09 gate change.

## HW-R2 slice 06 implementation progress

- S04: partial: actual source-frame device residency consumed by existing score operation, exact crop identity and frame lifetime, one bounded reusable device buffer, 5343 resident groups and net H2D 7347112->5150176 bytes in host emulation; reference/prediction residency and async overlap pending.
- S07: partial: scheduler dispatches resident transport variant for existing root/child batches and singletons; bounded combined allocation and scratch; existing score arithmetic, physical qualification pending.

Evidence: research/g06i/results/hw-r2-slice06.json. Next S06 independent worker ownership and S09 host integration; retain scope of S04 and physical evidence. No A-stage algorithm.

## HW-R2 slice 07 implementation progress

S06: independent pinned CPU score workers, bounded ready waves and exact ordered publication; distinct physical cores preferred, SMT explicit. Actual 1-core/2-logical-CPU ABBA exact, 1632 parallel waves, no speed qualification. Evidence: research/g06i/results/hw-r2-slice07.json. Next converge S09 host integration using existing variants; keep remaining physical and cost gates explicit. No A-stage algorithms.

## HW-R2 slice 08 host integration progress

- S02: AC score operation contract and immutable implementation registry now actually admit all CPU/CUDA score dispatches; dense inverse, SSE and other existing codec operation interfaces remain separate; finish shared contract integration for real consumers.
- S03: host AC scope integrated across four changing frames and two GOPs; immutable nested trial identities, causal root/child scoring and epoch publication pass; dependent tasks remain serial by design.
- S04: host source-residency+resource combination passes four frames, epoch publication failure retains source, actual resident kernel scratch used; host LAST chain checked, GPU reference/prediction residency of existing motion/batch paths not integrated with adaptive runtime.
- S05: AC scheduler host integration passes CPU reference/scheduled, CUDA compact prepared serial and resident/resource variants; 4559 waves/11122 groups/21310 AC; no global default change.
- S07: compact/serial and resident/resource combination tested; 11602 vs 5039 emulated launches on same 4-frame input; physical resource/timing evidence pending.
- S08: recalibrated changed-source/native identity: 32 classes/1024 process-time measurements; 1 class qualifies, 15 actual paired waves, 2247 reference, exact parity; CUDA actual cost and wider scope remain.
- S09: in_progress: four-arm host integration of exact AC score scheduling on new I/P/I/P Q176 fixture, fresh dual decoders, resource and cleanup pass; 6 new/108 affected units and unchanged offline SM70 PTX. Full host gate remains pending existing operation/interface and reference residency integration; physical gate unchanged.

Evidence: research/g06i/results/hw-r2-slice08.json. AC host integration passes, not full S09 gate. Next finish actual remaining operation/resource and reference residency interfaces; no new algorithm before S09 host pass. Physical gate remains pending.

## HW-R2 slice 09: S09 host acceptance

- S01 host PASS: actual versioned CPU profile, SM70 Driver attribute query and labeled host fixture capability checks; physical attributes pending.
- S02 host PASS: registered AC ScoreWave and synchronous codec operations, actual variant admission and backend owned layout/resource validation; fixed motion strategy separate from exact numeric semantics.
- S03 host PASS: immutable root/child waves, ordered contexts, multi-GOP epochs, stale reference rejection and no early publication.
- S04 host PASS: bounded adaptive source resident buffer plus existing Motion/Batch source/LAST/prediction resident consumers, typed buffers/scratch, actual motion codec and batch protocol with managed epoch, teardown.
- S05 host PASS: actual bounded CPU/CUDA plans, ordered consumption, synchronous causal operations, failure/cleanup.
- S06 host PASS: CPU ISA/cache/affinity/paired/worker policies and actual host parity, conservative default; SMT scope only.
- S07 host PASS: actual existing compact/prepared/frontier/resident/resource combinations in host emulation, resource limits, offline SM70 build.
- S08 host PASS: actual scoped CPU ABBA cost selection with matching current identity; host stage accounting separates emulated/device/unknown, physical costs pending.
- S09 host PASS: cumulative current host integration and exact ledger/IVF/reconstruction against CPU, fresh independent decoders, resource and cleanup tests, unchanged SM70 PTX.

Evidence: research/g06i/results/hw-r2-slice09.json with cumulative receipt hashes. S09 host PASSED; S09 physical PENDING, S09 overall in progress. Offline A-stage implementation admitted by original gate; physical A qualification and default promotion remain blocked. Existing algorithms and default strategies preserved.

## HW-R2 slice 10: A01 scoped CPU SIMD specialization

A01 host scoped pass: exact AVX2 sequential AC projection and fused anchor consumption, 5880 real codec calls, local ABBA 2.21x/3.25x/3.38x TX16/32/64, exact ledger/IVF/reconstruction and fresh dual decoders. Existing reference remains default. Whole-encode single-run timings are not comparable because reference captured snapshots. Evidence: research/g06i/results/hw-r2-slice10.json. Next A02 offline size-specialized SM70 inverse/recon; physical S09/A qualification remains blocked.

## HW-R2 slice 11: A02 offline sparse inverse specialization

A02 host scoped PASS: TX16/TX32 compact/frontier/resident single-warp exact variants; 1840 shared arithmetic comparisons (171 exact errors), complete codec/dual decoder parity; 9295/9799 AC specialized and 2502 launches unchanged. PTX static shared 16644 -> 772 B, local array 256 -> 128 B; no actual occupancy or performance claim. Mixed TX64 batches retain generic reference. Evidence: research/g06i/results/hw-r2-slice11.json. A02 physical pending, S09 physical gate unchanged. Next A03 offline.

## HW-R2 slice 12: A03 offline motion and prediction specialization

A03 host scoped PASS: exact existing SSE/lexicographic search, warp reduction, parallel fine candidates and narrow fractional prediction with zero-phase fast path. Eight full-frame search comparisons and 1024 interpolation comparisons; 4-frame radius16/32 CPU vs host-emulated exact codec and fresh dual decoders. PTX score shared 512 -> 16 B; prediction 18176 -> 9088 B. Managed resident BatchMotion prediction protocol tested, no physical CUDA/throughput claim, adaptive partition motion remains CPU. Evidence: research/g06i/results/hw-r2-slice12.json. A03 physical pending, S09 physical unchanged. Next A04.

## HW-R2 slice 13: A04 offline exact loop filters

A04 host scoped PASS: existing Deblock/CDEF/Wiener/SGR GPU compute and registered adaptive codec filter operations, bounded resource ownership, two axes ordered, tiled Wiener/SGR intermediate reuse. Final shared-math host protocol exact on 49 layout/parameter comparisons and two fixed two-frame full codec/dual decoder runs; filter requests initial/final 218/62 Wiener and 230/36 SGR. Corrected compact-edge pixel-address defect before final verification. PTX 27 entries. Evidence: research/g06i/results/hw-r2-slice13.json. A04 physical pending; A05 offline fusion next, no physical qualification before S09 physical pass.

## HW-R2 slice 14: A05 fixed filter resident fusion

A05 host scoped PASS: fixed filter chain reuses three existing frame buffers, immutable pre-CDEF identity and exact final publication. Each two-frame case avoids six full frame uploads (2211840 B), retains all intermediate D2H ledger evidence; explicit waits Wiener 62 -> 6, SGR 36 -> 6, launch counts unchanged. Same-stream ordering, no physical asynchronous proof. Combined AVX2 projection + SM70 small score + resident filters exact ledger/IVF/recon/dual decoders (9280 specialized AC). Six new/137 regression/30 final affected reruns; unchanged 27-entry SM70 PTX. Evidence: research/g06i/results/hw-r2-slice14.json. A05 physical pending. Next guarded S09 physical and offline I01 preparation; no physical promotion.

## HW-R2 slice 15: physical comparison preparation

Added physical_hw_r2.py and six passing dependency-free contract tests. Six S09 cases and seven post-S09 preparation cases, uninstrumented ABBA separated from event instrumentation, exact source/decoder pins, actual consumption/capability/cleanup checks and archived pixel/ledger comparison. V100 idle probe succeeded, but complete exact checkout acquisition failed; no physical encode or new performance evidence. S09 physical and A physical gates unchanged; I01 remains pending. A03 motion/batch needs separate physical qualification. Receipt: research/g06i/results/hw-r2-slice15.json.

## HW-R2 slice 16: actual V100 S09 physical comparison

Restored truncated slice15 runner by normal Git commit 6efa95c; exact checkout/decoder SHA verified on V100. Six actual ABBA groups plus a separate resident instrumented pair (26 codec runs) exact archived ledger/IVF/reconstruction and fresh dual decoders, same cubin, bounded resource and cleanup. Root/child/serial candidate wall reductions 3.18% / 4.58% / 15.25% within groups; resident +1.62% wall despite lower H2D bytes, resource and operation comparisons no proven benefit. No cross-group ratios or default promotion. S01/S07 physical scoped pass, S04/S08/S09 partial; remaining stage comparisons and managed motion/BatchMotion reference lifecycle confirmation before S09 gate. A physical blocked. Evidence: research/g06i/results/hw-r2-slice16.json.

## HW-R2 slice 17: S09 physical scoped completion

Four remaining eligible instrumented pairs passed (root, child, resource, operations). Existing fixed motion radius16 and half-pel BatchMotion radius32 actual 4-frame I/P/I/P CPU/GPU exact ledger, IVF (6421/6658 B), recon and fresh dual decoders, each four published epochs and two consumed source/LAST pairs; four prediction/propose/recon chunks and 105 fractional blocks. Cumulative 36 actual physical codec runs, six ABBA and five instrumented groups. S04/S08/S09 physical scoped pass. S09 host and physical complete, actual A qualification allowed. No default promotion, new A algorithms disabled in S09. Evidence: research/g06i/results/hw-r2-slice17.json. Next A02, A03, A04, A05, I01.

## HW-R2 slice 18: A02 physical scoped pass

Actual V100 same-cubin A02 ABBA and separate stage pair, exact archived ledger/IVF/reconstruction and pinned dual decoders, 9295/9799 specialized AC. Physical compact math 1840 cases (1669 exact recon/SSE, 171 exact arithmetic failure identities), generic and small vs independent CPU. Loaded shared 16644 -> 772 B, local 256 -> 0 B/thread, higher registers, 64 -> 32 threads. Device event interval 234.12 -> 187.64 ms; wall median 2673.13 -> 2638.06 ms with overlapping samples. No default promotion; whole-session cap unchanged due to generic fallback. Evidence: research/g06i/results/hw-r2-slice18.json. A02 complete scoped; next A03 physical, then A04/A05/I01.

## HW-R2 slice 19: A03 physical comparison preparation

Added isolated fixed radius16/32 warp and half-pel BatchMotion warp/prediction ABBA runner with exact source/decoder pins, existing event timings in all arms, separate loaded-kernel resource probe and managed epoch checks. Five new runner contract tests and six existing runner tests pass. Three actual CPU reference encodes (6421/6681/6658 B, 105 fractional blocks in batch) exact archived ledger/IVF/recon and fresh dual decoders. V100 occupied (13897 MiB, active compute), no physical execution or A03 gate change. Receipt: research/g06i/results/hw-r2-slice19.json. Next four guarded physical cases when idle.

## HW-R2 slice 20: A03 partial physical qualification

Actual V100 12 encodes in fixed16-warp, fixed32-warp and batch32-warp isolated ABBA; exact archived ledger/IVF/recon and pinned dual decoders. Device score/reduce improve, wall does not establish benefit. Fourth batch32-pred refused before encoding by idle guard, retry refused after compile due to active training. No bypass/default promotion. Keep A03 partial; only remaining prediction ABBA, then A04/A05. Receipt `research/g06i/results/hw-r2-slice20.json`. Method: preserve per-case evidence across interruptions, recheck idle before CUDA context after CPU compilation, compare whole-path costs rather than kernel-only timing.

## HW-R2 slice 21: A03 physical scoped pass

Resumed only remaining batch32-pred ABBA. Four actual V100 encodes, exact archived 6658 B IVF/ledger/recon, 105 fractional blocks, dual decoders, resources and cleanup. Cumulative 16 A03 encodes across four groups. Prediction shared memory 18176 -> 9088 B; prediction interval 0.236 -> 0.249 ms; wall 1721.01 -> 1722.25 ms. No proven benefit/default promotion. Evidence `research/g06i/results/hw-r2-slice21.json`. Next A04/A05/I01.

## HW-R2 slice 22: A04 physical scoped pass

12 actual V100 encodes, fixed Wiener and SGR ABBA plus separate stage pairs; exact archived ledger/IVF/reconstruction and dual decoders. Wall medians -2.79%/-2.75%, both candidate samples faster in each group; no promotion. Filter launches 62/36 and exact transfer/wait counters; actual conservative scratch 15802368 B vs synthetic 524288 B, total session bound 17392748 B. Fixed receipt checker to separate hardware-derived bound from invariant counters, tested actual artifacts and mutations; no codec change. Receipt `research/g06i/results/hw-r2-slice22.json`. Next A05 then I01.

## I01 offline evidence preparation (parallel with A05)

Implemented `research/g06i/integration_cost_evidence.py` and five tests; consumed 21 actual archived comparisons from slices 16/17/18/20/21/22 (13 ABBA + 8 instrumented), artifact SHA256 and exact source/cubin/flags/workload, output digests, physical resource bounds and retirement verified. Machine-readable inventory `research/g06i/results/hw-r2-i01-offline-evidence.json`. No cross-group multiplication or summation, overlapping intervals retained, no runtime/default change; A01 physical and A05 and integrated workload-specific comparison remain pending. Five tests and syntax pass; this is preparation not I01 qualification.

## HW-R2 slice 23: A05 physical scoped pass

18 actual V100 encodes across Wiener/SGR fixed chain and combined ABBA/stage pairs; exact ledger/IVF/reconstruction, dual decoders and six receipt checks. Upload savings 2211840 B, waits 62/36 -> 6, unchanged filter session bound 17392748 B. Wall reductions 0.57%/1.02%/4.27% respectively; combined changes multiple flags and is not additive. No default promotion. Receipt `research/g06i/results/hw-r2-slice23.json`. I01 inventory extended; next same-host projection and integrated tuning.

## HW-R2 slice 24: I01 matched baseline runner

Implemented `research/g06i/integration_hw_r2.py` using 27 archived physical comparisons; 4 complete candidate configurations, common unoptimized GPU baseline per workload, 4 ABBA plus 3 stage plans (22 planned encodes). Serial has no instrumented phase. Four new host tests, five evidence and six runner regressions pass. A01 guarded attempt refused before compile/encoding because GPU occupied; no new physical evidence. Receipt `research/g06i/results/hw-r2-slice24.json`. Method: nominate complete measured configurations, not merged flags or added gains, then compare to matched baseline; preserve defaults.

## HW-R2 slice 25: I02 parallel host video pipeline

V100 occupied, I01 physical pending. Implemented `video_qualification.py`: pinned compressed source, 30-fps YUV420 conversion, native geometry, exact IVF structure and producer receipt, fresh pinned dual decoders, visible-plane SSE/PSNR, payload/container bitrate. Actual CPU fixed q176 native 1920x1080, four frames/two GOPs, 15.722 s, 117840 bps payload, exact reconstruction for simple static synthetic source. Five new tests plus nine regressions pass. Real video, target-rate controller and physical I02 not qualified; I01 dependency unchanged. Receipt `research/g06i/results/hw-r2-slice25.json`.

## HW-R2 slice 26: I02 rate feedback actual host evidence

Recovered slice25 into GitHub. Added `stream_quality.py` with actual per-GOP byte reconstruction/accounting, feedback replay and pinned dual-decoder/quality metrics. Actual matched synthetic motion 640x384 eight frames/three closed GOPs, fixed Q128 vs target 120000 bps feedback Q128/144/160. Measured feedback-accounted bitrate 186330 -> 166770 bps, target missed +38.975%; both decoders exact. Four tests and five regressions pass. Existing controller unchanged, no rate-control acceptance or GPU claim. Method: quantify controller failure against actual target before improvement; distinguish packet/container rates. Receipt `research/g06i/results/hw-r2-slice26.json`.

## HW-R2 slice 27: I01 partial physical

16 actual V100 encodes: A01 isolated projection ABBA/stages (6), I01 plain child ABBA/stages and serial ABBA (10). Exact pinned source per case, same cubin, exact archived IVF/ledger/recon, dual decoders and retirement. Wall -1.13% projection, -8.29% child, -2.76% serial; child launches 5583 -> 2502. No cross-window winner or default promotion. Four Wiener/SGR plans remain. Receipt `research/g06i/results/hw-r2-slice27.json`.

## HW-R2 slice 28: I01 scoped completion

12 actual V100 Wiener/SGR integrated encodes complete; cumulative 28 across nine groups. Wiener -7.14% and SGR -4.15% wall vs own matched baseline, exact codec/dual decoders and bounded resource retirement. 36 historical physical comparison groups consumed. Explicit `integration_selection.py` uses exact measured input/source/cubin, workload, budget, paired stage receipt and conservative within-ABBA improvement; unknown scope or insufficient evidence keeps reference, never grants execution admission/default promotion. Six selection tests and nine regressions pass. I01 scoped complete; I02 next, real video and target-rate qualification outstanding.

## HW-R2 slice 29: I02 partial physical native1080 and feedback

Actual V100 synthetic fixed native1080 q176 four frames/two GOPs, exact CPU IVF/recon and dual decoders, 4966.56 ms, bound 85677432 B/68 launches. Actual 640x384 feedback 8 frames/three GOPs target120000, exact CPU IVF/recon and feedback 128/144/160, 166770 bps (+38.975%), 6845.56 ms including idle checks; max bound16304904 B, all sessions retired. No cross-host speedup claim. Added pinned CC0 real corpus manifest and bounded acquisition/verification tool, three tests and five regressions pass, Commons HTTP429/Xiph timeout; real sources not acquired. I02 partial, controller improvement and real corpus remain. Receipt `research/g06i/results/hw-r2-slice29.json`.

## HW-R2 slice 30: opt-in bounded GOP trial control

Actual candidate implementation `rate_search.py` and `stream_cli.py --rate-mode bounded-search`, max 3 actual distinct trials/GOP, bounded cumulative debt, deterministic selection by actual bits. Original feedback remains default. Two synthetic clips, 8 frames/3 GOP each at 120 kbps: 166770 -> 121410 bps (+1.175%) and 173280 -> 120990 bps (+0.825%); CPU and V100 full IVF/recon, all 12 physical trial output hashes and feedback match. Fresh dual decoders exact; device bounds 16304904 B each, all contexts retire. CPU and GPU costs increased; no real-video or general rate qualification. GPU cooldown preserves strict idle guard between trials; initial path/idle refusals documented. 5 controller, 4 stream, 5 video tests plus 10 actual replay/mutation checks. Receipt `research/g06i/results/hw-r2-slice30.json`. Real corpus acquisition remains next; no default promotion.

## HW-R2 slice 31: first real-footage physical comparison

Acquired MDN CC0 flower source from immutable Git commit/blob and verified complete 1128375 B/SHA256. Actual 960x540 H.264 source explicitly resized640x384/30fps, eight frames/three GOPs fixed q176 CPU and V100, exact IVF/recon and fresh dual decoders, payload216780bps and aggregate PSNR30.756879dB. GPU bound16304904B and 30 launches across three retired sessions. FFmpeg copied actual IVF to MP4 and decoded exact pixels, interoperability smoke only. Shotstack native1080p download partial and not admitted. No real native1080 or multi-target qualification/default change. Receipt `research/g06i/results/hw-r2-slice31.json`. Method: immutable complete blob admission, real development separate from intended holdout, decoded-source RD and exact dual decoders.

## HW-R2 slice 32: real RD and native1080p

Four new flower CPU/V100 streams, exact results, q144/176/208 RD and target180kbps feedback +9.97% vs bounded search +2.67% with 8 attempts and increased cost. Full CC0 phone source pinned, lossless normalized input archived; real native1080 fixed rd-zero q176 four frames/two GOP CPU/V100 exact, dual decoders, PSNR23.824dB (Y22.104dB), 1137240bps payload, bound85677432B, 68 launches. Native quality limitation remains; independent real rate holdout/longer clip and I03 implementation next. No default change. Receipt `research/g06i/results/hw-r2-slice32.json`.

## HW-R2 slice 33: native1080 quality isolation and FFmpeg file adapter

Confirmed slice32 remote. Two actual CPU/V100 pairs on same native phone source, full RD and directional intra+RD, q176: payload1169220/1126500 bps, PSNR23.825530/23.834851 vs rd-zero23.824244 dB. All exact IVF/recon, fresh dual decoders, bound85677432B/68 launches each, contexts retired. No material quality gain; native adaptive edge syntax remains. Implemented bounded `ffmpeg_bridge.py` actual CPU real H264 MP4 to AV1 MP4, exact reconstruction/dual decoder, atomic output and 5 tests +14 regressions. File adapter only, no native libavcodec or GPU bridge qualification. No default promotion or I02/I03 completion. Receipt `research/g06i/results/hw-r2-slice33.json`.

## HW-R2 slice 34: native edge adaptive key and GPU file adapter

Implemented interior 64/32 key partition and legal bottom NONE, visible-height DC extension and weighted DC sign contexts. Actual real native1080 q176 two-frame CPU and mixed GPU fixed inter exact, dual decoders; developer parser 385/510 split, 0/30 bottom split, TX16/32/64. PSNR25.1728 vs same prior input prefix23.8585dB, 2153280 vs1140120bps; no equal-rate gain claim. GPU bound85677432B/34 launches. Actual real 640x384 FFmpeg GPU adapter eight frames/3 GOP, exact CPU normalized input/IVF/recon, MP4 pixels and dual decoders, all three contexts retired, 30 launches and16304904B bound. Four edge, seven partition and five bridge tests pass. No native adaptive inter/TX/GPU-key or native libavcodec acceptance, no defaults changed. Receipt `research/g06i/results/hw-r2-slice34.json`.

## HW-R2 slice 35: native edge GLOBALMV inter CPU and real RD

Native1080 CPU adaptive GLOBALMV inter with interior 64/32 and bottom NONE, visible edge sign weights, unsupported NEWMV/TX/filter/GPU excluded. Three real two-frame q176/208/224 encodes exact dual standard decoders and developer key/inter parser. Actual payload2173560/1244040/820200bps PSNR25.1769/24.8495/24.2548dB. Q224 vs prior fixed q176 same input prefix1140120bps/23.8585dB: -28.06% bitrate/+0.3963dB, scoped dominating point, not general RD. Incremental inter q176 vs adaptive key only +0.00409dB/+0.94% bitrate. 6 edge+6 inter+7 key tests PASS. V100 initially occupied, later idle, no GPU adaptive qualification. Receipt `research/g06i/results/hw-r2-slice35.json`. Method: one legal profile increment, exact standard decoding and actual RD on same input, separate incremental effects.

## HW-R2 slice 36: native adaptive CUDA and independent real rate test

Admitted native1080 GPU GLOBALMV adaptive key/inter using baseline compact/event policy only. Real q224 2-frame exact CPU IVF/recon and fresh dual decoders, 12093 compact AC (TX16/32/64 2876/7640/1577), 7478 launches, 180784B bound and retired context/frames. Same-host q208 comparison runner added but strict idle guard refused before encoding due to another task; explicit CPU AC fallback count/ledger still pending. Independent phone real source resized640x384 eight frames target180kbps feedback187440 (+4.13%) vs search179760 (-0.13%), CPU7.59/18.42s and 3/7 trials, both dual decoders. 35 unit/regression tests pass. No native NEWMV/TX/filter or experimental scheduler promotion, no general rate or speedup claim. Receipt `research/g06i/results/hw-r2-slice36.json`.

## HW-R2 slice 37: same-host native comparison and TX32 edge selection

Actual native q208 CPU/CUDA same host exact ledger/IVF/recon, native AC fallback zero, 12146 GPU AC/7652 launches, 180784B bound, 7018.54/4964.11ms single pair. Implemented native TX64->TX32 key and GLOBALMV inter, visible-row DC sign contexts and intra left extension. Real two-frame CPU/CUDA exact dual decoders; developer parser 336/11 TX splits incl bottom27/2, no bottom partition split. PSNR25.02297 vs24.84953dB, payload1280640 vs1244040bps, no equal-rate/general RD claim. 36 tests pass. TX16/local motion/native scheduler/longer footage remain, no defaults changed. Receipt `research/g06i/results/hw-r2-slice37.json`.

## HW-R2 slice 38: native integer NEWMV and multi-P chain

Implemented full visible current/reference bounds, integer NEWMV interior and bottom GLOBALMV; native half-pel/TX16 remain restricted. Same real q208 two-frame CPU exact dual decoders and parser 78 nonzero leaves (42 32x32), 1252800bps/24.86256dB vs baseline1244040bps/24.84953. Four-frame one-GOP actual CPU NEWMV+TX32 combined, 3 consecutive P frames, exact dual decoders/parser, 784320bps/24.96571dB. 46 tests pass after fixing boundary test fixture. GPU deployment SCP disconnected, later GPU occupied; no physical run. No general RD/default claim. Receipt `research/g06i/results/hw-r2-slice38.json`. Method: visible bounds first, isolated then combined multi-P validation, fail closed shared GPU.

## HW-R2 slice 39: native inter TX16 edge tree

Implemented visible-row sign weights for native inter TX64/32/16 tree, existing key TX32 unchanged. Actual same real q208 two-frame CPU exact dual decoders and developer parser; 152 luma TX16 leaves including 12 bottom and 6 last partial grid row. Payload1320240 vs1280640bps, PSNR25.045425 vs25.022968dB, no general RD gain. 42 tests pass. GPU occupied both probes, no physical native NEWMV/TX16 run; no defaults changed. Receipt `research/g06i/results/hw-r2-slice39.json`. Method: weight visible 4x4 sign contexts, verify unchanged key and actual partial-row tree, measure rate and quality together, no performance claim from CPU contention.

## HW-R2 slice 40: native half-pel and physical backlog

Implemented visible-domain half-pel candidate/seed legality and actual 1080/540-row C++ and scalar prediction clamping. Real q208 CPU exact dual decoders/parser, 210 nonzero/174 fractional-luma leaves; payload1263120bps/PSNR24.883247dB vs integer1252800bps/24.862559dB. 38 tests pass including poisoned padding/invalid seed. V100 initially occupied then idle: actual integer NEWMV, TX16, half-pel 3x2 frames exact archived CPU IVF/recon and dual decoders; 106960 compact AC/62987 launches, 180784B bound each, all retired. CPU motion search/interpolation remain delegated. Prioritize actual native launch reduction and longer multi-P chains; no general RD, default or timing promotion. Receipt `research/g06i/results/hw-r2-slice40.json`.

## HW-R2 slice 41: native TX16 scheduling ABBA

Explicit native root/child wave policy admitted without changing default. Actual same-host pinned q208 native TX16 2-frame ABBA exact full ledger/IVF/recon, dual decoders and zero native AC fallback all arms. 66530 AC each, launches36978->18381 (-50.29%), median wall17437.12->16428.21ms (-5.79%), both candidates faster; bound180784->312896B, 51171 child candidates. 36 tests plus plan check pass. Initial incomplete ABBA strict idle refusal excluded; reuse bounded idle confirmation, no relaxed threshold. No default promotion/general speedup; profile host candidate/projection and device costs separately, longer multi-P GPU next. Receipt `research/g06i/results/hw-r2-slice41.json`.

## HW-R2 slice 42: native TX16 AVX2 projection and stage profile

Root+child fixed, isolated AVX2 same-host q208 real TX16 ABBA exact archived CPU/ledger/IVF/recon and fresh dual decoders. Median16226.83->16104.47ms (-0.754%), both candidates faster, 48780 projections and zero CPU AC fallback each. Separate stage pair inclusive anchor2623.91->2368.37ms (-9.74%), CUDA event1726.05/1734.09ms and scheduler planning1257.17/1269.05ms; overlapping times not additive. Six GPU encodes/12 frames,399180 AC/110286 launches,312896B bound each, all retired. Six projection tests/four plan checks pass. No default/general performance promotion. Prioritize repeated TX-tree numeric work and scoped small-score/longer multi-P. Receipt `research/g06i/results/hw-r2-slice42.json`.

## HW-R2 slice 43: bounded TX-tree numerical reuse

Implemented opt-in numerical cache for one fixed inter prediction portfolio, max20 unique children; recompute causal entropy/RD per occurrence. Native real Q208 TX16 root+child ABBA exact ledger/IVF/recon and dual decoders, zero native AC fallback, 14280 anchor hits/22065 AC avoided. Anchor48780->34500, AC66530->44465, launches18381->13021, median16323.30->13212.86ms (-19.05%,1.2354x),312896B bound unchanged. Four physical arms/8 frames,221990 AC/62804 launches, all retired; 38 tests pass. No default promotion/general speedup or host RSS attribution. Next longer combined multi-P GPU and scoped small-score. Receipt `research/g06i/results/hw-r2-slice43.json`.

## HW-R2 slice 44: actual combined native multi-P CUDA

Actual real native1080 q208 four-frame one-GOP GPU half-pel NEWMV+TX16+root/child+numeric reuse, fresh dual decoders exact, CPU AC fallback0, 96.573s, payload801240bps/PSNR25.03504dB,313008 AC/83134 launches,122640 cache hits/193640 AC avoided,312896B bound and retired. CPU reference timed out at300s without publication; complete CPU/GPU ledger comparison pending. No speedup/default/general real-time claim. Method: atomic per-arm evidence, keep actual GPU result separate from unfinished comparison; prioritize motion/candidate cost and bounded reference recovery. Receipt `research/g06i/results/hw-r2-slice44.json`.

## HW-R2 slice 45: local immutable TX syntax-rate reuse

Implemented leaf-local root/tree syntax-rate cache preserving exact arithmetic order and causal entropy decisions. Ten tests pass; unit 72 expected uncached rate calls vs four measured cached. Actual native q208 two-frame CPU TX16 with numerical reuse exact Slice39 IVF/recon and fresh dual decoders, payload1320240bps/PSNR25.045425dB. No isolated speedup claim. V100 initially idle, subsequent SSH banner timeouts prevented four-frame CPU reference from starting and any GPU run; current state unknown. No default profile change. Receipt `research/g06i/results/hw-r2-slice45.json`. Method: cache only context-fixed invariant cost, retain exact arithmetic and order, distinguish pre-execution transport failure from actual execution timeout.

## HW-R2 slice 46: bounded motion prediction reuse and exact combined CPU recovery

Implemented leaf-local immutable seed/best prediction reuse with max two retained motion candidates; original search score/order and fallback preserved. 34 tests pass, actual native q208 two-frame CPU half-pel exact Slice40 IVF/recon and dual decoders. Recovered original Slice44 four-frame CPU reference on V100 host within 240s CPU-only limit (138865.075ms, peak180.4M); exact full ledger/IVF/recon/quality and counts vs actual CUDA96.573s,313008 AC/228853 DC/projections/122640 hits/193640 avoided AC. Original combined CPU/GPU parity complete, no controlled speedup claim. New Slice45/46 combined GPU evidence pending; no default promotion. Receipt `research/g06i/results/hw-r2-slice46.json`. Method: bound cache to fixed prediction leaf, preserve search order, recover original comparison using exact source/build, distinguish old feature qualification from new optimization.

## HW-R2 slice 47: latest combined CUDA and native small-score

Latest syntax-rate and prediction reuse actual native real Q208 four-frame CUDA exact recovered CPU ledger/IVF/recon and dual decoders, 95.364s,313008 AC/83134 launches, zero CPU AC fallback,20577/20577 RDO interpolated plane requests reused,6859 vectors/7290 leaf evaluations, peak1 of2,312896B bound and retired. Native explicit small-score root+child+numeric reuse ABBA two-frame TX16 exact ledger/dual decoders,44465 AC/13021 launches each,41440 specialized (29149 TX16/12291 TX32),3025 generic, median13187.53->13088.49ms (~0.75%), not both candidates faster. No default promotion. 47 unit executions (36 distinct)+2 plan checks. Next prioritize candidate search cost with actual RD/time and bounded multi-GOP, I03 dependency remains. Receipt `research/g06i/results/hw-r2-slice47.json`. Method: instrument consumer reuse, isolate kernel choice, avoid promoting marginal inconsistent gains.

## HW-R2 slice 48: coarse-error TX candidate search

Opt-in coarse TX32 then zero/one refinement shape, MSE64 heuristic, no default promotion. Actual native real Q208 four-frame CUDA dual-decoder exact, 80042.937ms vs prior95363.582ms same host separate time; PSNR25.030844 vs25.035039dB, payload800280 vs801240bps, shapes25221/43249, AC309844, launches82148, zero CPU AC fallback, retired. 42 tests pass. Pruned CPU/GPU parity, representative independent source and controlled performance/RD remain. Method: distinguish lossy candidate reduction from exact numerical reuse; actual shape counts, rate, distortion, time jointly, no general claims. Receipt `research/g06i/results/hw-r2-slice48.json`.

## HW-R2 slice 49: SSE motion portfolio preselection and parity

Opt-in sse-best retains GLOBALMV and minimum-SSE nonzero candidate before full RDO; search itself unchanged. 40 tests pass. Recovered Slice48 coarse native four-frame CPU/GPU exact parity; new combined motion also exact CPU/GPU ledger/IVF/recon, dual decoders, CPU87.855s/GPU59.068s. Native RDO vectors14490/21336, AC212365 vs309844, launches56867 vs82148, PSNR25.030397 vs25.030844dB/payload799980 vs800280bps, separate-time comparison. Flower resized640x384 CPU four-frame pair 31.834918 vs31.852195dB and137640 vs137460bps, both dual exact. No general RD or controlled speedup or default promotion. Method: use existing SSE for bounded RDO shortlist, exact parity per policy, second content reveals RD tradeoffs. Receipt `research/g06i/results/hw-r2-slice49.json`.

## HW-R2 slice 50: native adaptive closed GOP streaming

Native fixed-Q unfiltered closed-GOP adaptive entry integrated, per-group ledger and native counters. Real native Q208 six consecutive frames 3+3 CPU/GPU exact both ledgers/whole IVF/recon and dual decoders. CPU119.512s/GPU83.305s, payload960800bps/PSNR25.020846dB,288758 AC/78422 launches, zero CPU AC fallback, two contexts retired,312896B each, peak pool3 and no waits. Seven tests pass. Build-host CPU300s timeout after first GOP recovered on V100 host CPU only. Ephemeral jump-host worktree recovered from exact source/input pins. No controlled speedup/default/live/open-GOP claim. Method: bounded codec groups, global packet and timing accounting, verify per-group ledger and fresh whole-stream decoders. Receipt `research/g06i/results/hw-r2-slice50.json`. Next native GPU motion and I03 native libavcodec.

## HW-R2 slice 51: native CUDA batched integer partition motion

Opt-in radius16 nonzero full search, 32/64 leaves, five 510-block chunks per P frame, resident source/reference within frame pair and shared AC context/epoch. Actual full2550 vector/SSE exact CPU/GPU oracle, single same-host352.907/32.339ms (10.913x, not ABBA), allocated7001768B+conservative scratch75463680B=82465448B. Actual native real Q208 four-frame coarse-error+sse-best CUDA57966.210ms exact Slice49 CPU full ledger/IVF/recon and dual decoders,7650 computed/7200 consumed integer blocks,30 motion launches,212365 AC/56897 total, zero CPU AC fallback and retired. 49 tests, NVRTC12.4 compile pass after initial shell quoting error, no default promotion. Half-pel/RDO remain CPU; controlled overall performance and latest motion multi-GOP pending. Method: isolate pure frame-pair numerical search, batch under conservative scratch cap, compare full table and complete codec outcome, separate operation and end-to-end speed. Receipt `research/g06i/results/hw-r2-slice51.json`.

## HW-R2 slice 52: native CUDA batched fractional motion

Opt-in exact two-basin half-pel search and EIGHTTAP interpolation, five leaf waves sharing integer frame pair, skip bottom SB row. Physical2400-leaf table (integer/fractional vectors, selected SSE,2292 prediction triplets) exact, CPU3412.370/GPU81.606ms (41.815x single pair, not ABBA). Actual native real Q208 four-frame GPU48679.395ms exact Slice49 CPU ledger/IVF/recon and dual decoders,7200 fractional results/20538 RDO plane hits/0 misses,212365 AC/56912 launches, all retired. Allocated22730168B+conservative scratch75463680B=98193848B, fixed-stride fractional downloads47185200B across3P. 50 tests, actual NVRTC12.4 compile; initial edge admission mismatch corrected. CPU RD/anchor/entropy remain; no default promotion or controlled overall speedup. Method: preserve exact interpolation and search decision order, bound independent waves, compare actual consumed outputs and full codec, prioritize measured remaining cost rather than speculative micro-optimization. Receipt `research/g06i/results/hw-r2-slice52.json`. Next latest native multi-GOP, stage profiling and I03.

## HW-R2 slice 53: GPU motion multi-GOP and actual host attribution

Native real Q208 six-frame 3+3 full GPU motion exact Slice50 CPU both ledgers/whole IVF/recon and dual decoders,68.915s vs83.305s historical,9600 integer/fractional consumed,27309 interpolated plane hits,288758 AC/78482 launches, retired. Separate real four-frame exclusive host profile exact Slice52 output,52.045s: GPU submit10.154s, coefficient syntax9.573s, anchor projection8.013s, leaf RD other5.521s, TX tree other5.337s, GPU compact4.429s, motion0.232s/consume0.028s. 11 tests pass. Profiling includes overhead and API waits, not pure device time; no controlled speedup or default promotion. Method: check numerical equivalence across GOP boundaries; rank exclusive nonoverlapping selected spans, not inclusive sums, then focus on actual dominant cost. Next dispatch/packing, coefficient syntax, projection, RD, I03. Receipt `research/g06i/results/hw-r2-slice53.json`.

## HW-R2 slice 54: native coefficient symbol planning

S01-S09/A01-A05/I01 scoped completion confirmed, not exhaustive ISA optimization. Opt-in C++ coefficient prefix planning, existing Python CDF/rows/rate preserved, 918 exact row/context cases each on CPython3.12/3.14; initial invalid TX16 root test corrected to actual subtree profile. Direct synthetic CPU0 ABBA 306 cases/2448 calls per arm median491.981->385.489ms (1.276x). Actual native Q208 four-frame full GPU motion codec42982.996ms vs historical48679.395ms, exact prior ledger/IVF/recon and dual decoders,375494 C++ calls/3474899 symbols, unchanged212365 AC/56912 launches, retired. No new explicit SIMD/ISA or default change, no controlled whole-codec speedup. Method: native branch-heavy syntax first, preserve exact CDF/rows; isolate direct cost and verify actual consumption. Next dispatch/packing and anchor projection, native rows/rate, RD, I03. Receipt `research/g06i/results/hw-r2-slice54.json`.
