# HW-R5 candidate — elastic execution graphs and independent task processing

Status: PROPOSED, not active; parent #28. HW-R4 stays active until owner
confirms prospective resource/acceptance contract and activates this revision.
Primary objective: maximize useful end-to-end encoding throughput within
admitted hardware resources; correctness, quality and safety are hard
constraints. Optimize single-session throughput/latency first; independent
session aggregate throughput is separately reported. No memory-fill,
occupancy, GPU-only or universal-optimum claim.

## Architecture

Task processing (AV1) owns semantic operation identities, exact variants,
input/output shape, true computed/published/committed dependencies,
conditional expansion, search and tie rules, contextual decisions and
reference publication. It provides actual ready task fragments and
capabilities, not fixed CPU/GPU placements.

Shared typed contracts contain opaque operation/implementation IDs,
versioned data handles, ranges, resource estimates, legal split/batch/fusion
and equivalence declarations, event dependencies and commit domains.
Codec-specific parameters remain opaque typed payloads interpreted only by
registered implementations. No AV1 CDF, sparse coefficient, motion-vector
or codec header in generic scheduler/runtime.

Resource discovery measures/adopts admitted CPU topology, ISA, caches/NUMA,
GPU SM/memory/launch limits, DMA/PCIe topology, host/pinned memory, I/O
and current pressure. Discovery and resource admission are distinct.
No GPU context while shared device unavailable. Record unknown counters.
Performance mode derives bounded budgets from available resources, safety
headroom, and task need. The R4 128MiB device+scratch / 2GiB process bounds
remain low-resource regression profile only **after** prospective approval;
they are not performance targets. No preallocation to fill hardware.
No active swapping, oversubscription, preemption of other projects or
unaccounted allocations. Capture actual allocations, RSS and scratch bounds.

Planner consumes semantic TaskGraph + ResourceGraph + qualified capability
and cost registry. It generates a bounded ExecutionGraph (placement,
granularity, batching, replica transfers, compute and event edges,
resource leases and publication dependencies). Initial plan/template per
session; expand real conditional frontiers online. Use locality and
critical-path-aware earliest feasible completion, queue pressure and
bounded alternatives. No exhaustive combinatorial search, per-block
whole-graph rebuild or per-operation independently fastest-device policy.
Data reuse and downstream effects are part of cost. Runtime executes only
legal planned tasks; persistent workers/streams, asynchronous transfer,
read leases and last-consumer release; separate data readiness from
codec commit order. Completion/reclamation independent of unrelated
ordered commits wherever legal. Codec callback owns actual publication.
Feedback calibrates compute/copy/launch/queue costs, with sample confidence,
bounded adjustment and hysteresis; replan unsubmitted work or safe epoch
boundaries, never migrate in-flight work or invalidate published versions.
No hidden fallback on execution fault; fail closed and quarantine uncertain DMA.
CPU-only admission is an explicit legal graph when GPU unavailable.

## Implementation strategy

Same Git monorepo, independent in-process CMake targets, not RPC/services.
Retain exact public gav1 C ABI and native/ build entry initially.
Split dependencies before moving files, migrate only with integration.
Use existing R4 code and receipts; do not repeat historical algorithm
qualification or new independent design gates. Build a real mixed I/P
vertical slice early with existing admitted primitives while planner and
codec graph mature in parallel. Do not delay actual integration until
all resource optimizations finish. Python remains oracle/test/compiler
tool, not production hot path. AV1 algorithms remain in codec package;
CPU/CUDA generic dispatch does not own score math or sparse coefficient
wire. Extend only supported codec scope required for real encoding
(640x384 development, 1080p Q208 8-bit YUV420 incl padded edges, actual
closed GOP motion/reference and FFmpeg); 4K and other profiles separate
unless required later. Native I/P strategy exactness maintained.

## Performance and acceptance

Freeze representative same-strategy real multi-GOP inputs, exact algorithm
and code pins, CPU-only/serialized/mixed comparator, paired uninstrumented
timing separate from calibrated physical traces. Compare per-frame and
session FPS, latency, useful CPU/GPU intervals, critical path, actual
transfer bytes by object, launch/waits, memory/cache/PCIe where available,
allocation/peak RSS/swap and scheduler overhead. Correctness: candidate
identity/count and ties, contextual decisions/canonical replay, exact IVF
and reconstruction, fresh dual decoders, failure/lifetime tests. Separate
opt-in changed strategy matched RD; never change quality to gain FPS.
Resource-varying execution graphs for same semantic workload with no
codec edits, prove graph legality and useful work. Compare physical-core
allocations (e.g. 1/2/4/6/8 then SMT), optional feasible GPU budget tiers
(4/8/12/14GiB are caps, not targets), batch/depth/streams/placement and
host memory by evidence; use staged bounded search not Cartesian sweep.
A resource is saturated only by evidence or an explained true dependency;
unknown is not fully utilized. Report near-best tested feasible policy
and residual bottlenecks, not mathematical global optimum.
The proposed R4 1fps/80% initial milestones remain unconfirmed. Product authority resolves binding success criteria before Product Freeze; authorized calibration is distinct from evaluation, not authority to set retrospective thresholds. B01 implements the frozen protocol and Q01 binds current full comparators.
No performance closure from fixture replay, resource allocation or queue
depth. Q02 checks actual integrated FFmpeg and representative throughput,
not just native numeric path.

## Reuse and branch reconciliation

Active implementation branch research/g06h-motion-inter-ac observed 219fe22ee2c4b2dc2c143888d8206c27e7c49f0e (R4 Slice03).
PR29 B01 877b9a046dd088695f5959b0e1c03ae1ac39835b.
Stack PR30 S01/D01 e4a5146571d14fc79b4fe695741d7bf101f513ef,
PR31 E02 2641e5ed1edae7c17264691868a42a7359d4c31f,
PR32 D02 69140d5d9cb69a9e6b0f189fbdd77af5ff1adc00.
They are open, not merged. Preserve original receipts and scoped claims.
Parallel N03 worktree has uncommitted changes; coordinate via committed
HEAD only, never overwrite or claim its completion. Reconcile exact
stack once approved, build and test affected integration; no broad
historical re-review. R4 history preserved on activation. All R5 node
statuses proposed; evidence is carry-forward, not automatic completion.

See TASK_DAG.json (candidate source of truth), TASK_DAG.md (generated),
PROJECT_STRUCTURE.md (module boundaries and incremental migration).

## R1 adversarial corrections

Separate CPU Session completion (C01) from neutral graph adapter (C02),
which depends on both C01 and S01. S01 owns the shared contracts; C01
owns codec semantics; C02 owns adapter/registration, with distinct write
sets. R01/R02 provide only actual admitted capabilities needed by X01;
full physical scaling and cross-frame residency belong to Q01/X02.
Do not require every GPU operation to exist before mixed integration:
preplanned exact CPU variants may handle unsupported operations;
execution fault never silently falls back. S02 can build on neutral
contracts and actual numeric descriptors; actual CPU full graph validation is X01H; mixed validation is X01. Measure costs as evidence; unknown costs use bounded conservative
legal plans, never pretend precise. B01 actual scoped baseline depends on R00,
protocol preparation can proceed in parallel. A01 remeasurement is
internal to A01, not a reverse live dependency edge. Q01 finite search
budget, repeat/uncertainty and plateau rule frozen before qualification.

Adversarial review is designer self-check, not Independent Review.
Candidate Product/L1 scope and L2/DAG evidence require exact independent
review then authority freezes under pinned ADS. Current inspected
project base has no .dev-standard/VERSION; ADS repository main observed
933c4fd3e0e1b9f1a73ed6a9b552077baaf5376c VERSION 4.19.0 is a proposed
reference, not automatically adopted or proof of released status.
Resolve project pin during ADS Intake; preserve historical R4 and avoid
materializing any implementation Tasks before the applicable freezes.

## Bounded progress and version lifetime

Neutral contracts distinguish producer completion, immutable version
publication, semantic commit-domain ordering, future-consumer expansion
seal (or explicit retained owner lease), actual reader/DMA completion,
and physical retirement. Zero current readers alone is not sufficient:
an unexpanded conditional successor may still legally consume the
version. Retire only after all future uses sealed or transferred into
explicit retained ownership, all declared readers/events completed, and
required publication/commit obligations discharged. Replan may not
invalidate a live version, reservation or pending release obligation.

Every admission atomically reserves all required resource credits and
dependency records, or rolls back without partial publication. Each
retained-result producer must reserve or otherwise prove a bounded
release-progress path for required dependent select/gather/copy/commit
operations before admission. Dedicated progress credits include task
slots, host/pinned/device/scratch bytes and execution capacity; no
ordinary producer may exhaust them. Reject an infeasible plan before
submission, not wait indefinitely. A ready release successor cannot be
blocked by admission credits held by its own predecessor; service ready
release work independently of unrelated ordered retirement. Codec commit
still obeys its true domain order. On cancellation/failure quiesce or
quarantine unresolved accesses, retain accounted allocations until proof,
poison incomplete product; no silent CPU fallback. Tests must use actual
retained score slots and dependent selection at constrained capacity:
S01 host contract, R02 actual provider, X01 actual mixed slice, X02
multi-frame/reference/filter seals, S03/Q01 replanning with live credits.
No claim current PR32 fixture deadlocks.

## R2 independent-review corrections

Host acceptance is independent: S01/R01 host only; C02 serial semantic
adapter witness; X01H actual CPU planner/runtime/Session and exact
4/6-frame encoding before mixed X01. S03 host feedback after X01H,
mixed adaptation validated Q01. R02 physical only gates mixed work.
Resource admission remains authority-controlled, not a throughput
calibration result. See Product L1 for pre-freeze distinction; B01 uses
scoped legacy baseline, Q01 requires final full comparator pins.
X02 must measure real tradeoffs, not force byte reduction at cost of FPS;
Q02 rechecks final FFmpeg ranking/holdout with bounded affected retest.
Independent review identified U1 real mixed semantic frontier, U2
retained-slot/cross-frame publication, U3 real throughput/overlap/cost.
During ADS L2, material viability questions U1/U2 use targeted actual
two-frame mixed/selection/reference witness after Product Freeze, or
explicit lawful owning-authority conditional disposition if truly safe.
Physical UNKNOWN stays UNKNOWN if device unavailable. U3 product
viability/targets routed before Product Freeze as needed; tuning
unknowns B01/Q01. No toy proof, no repeated prior arithmetic reviews.
