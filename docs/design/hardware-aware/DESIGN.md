# G06-H successor — hardware-aware AV1 compute architecture (HW-R2)

Owner direction 2026-12-06. Parent Issue #28.
Active execution baseline: af1896e8b29bb382a491ed66effb7f6de3628971
(tree dc38b402e0700a8992c7edd6babc9ea056a0cab0).
HW-R2 supersedes the HW-R1 execution order; it does not supersede valid
implementation or evidence. The frozen R1 snapshot is in history/HW-R1/.
TASK_DAG.json is the authoritative active task graph; TASK_DAG.md is
its readable view. No second active R1 task queue.

## Governing principles

1. In unified AV1 semantics and correctness constraints, select or build
   algorithms, data layouts, task partitions, fusion and scheduling for
   actual compute architecture, ISA, memory hierarchy, interconnect and
   concurrency. Determine applicability from measured evidence, not peak FLOPS.
2. **Scheduling first, hardware-specific AV1 algorithms second, then
   co-optimization and delivery.** Establish real execution interfaces,
   data lifetime, dependency granularity and resource bounds with existing
   algorithms before introducing new ISA/Warp-specific algorithms. Do not
   bind new algorithms to a transient scheduler. Preserve working code.
3. Keep codec syntax, normative integer reconstruction, causal contexts,
   RD tie rules, ordered reference publication and encoder decisions in
   the common codec core. Exact optimization must preserve candidate set,
   ledger, IVF and pixels. Explicit opt-in strategy variants may alter
   search/candidates only with real-video rate-distortion, quality and
   speed qualification; never approximate normative inverse reconstruction.
4. An Operation defines semantics, input/output, precision and dependencies,
   not a kernel. A variant declares shape, capability, residency, scratch,
   correctness class, qualification and measurement provenance. A scheduling
   policy is independently replaceable: hardware specialization applies to
   both scheduling and algorithms. Neither hardware detection nor offline
   compilation implies measured performance or physical qualification.
5. Keep pure numeric preparation, context-dependent scoring and ordered
   commit separate. Identity includes exact inputs, frame/reference epoch,
   quantizer, leaf/trial and operation. Bound queues, batches, allocations,
   scratch and in-flight work. No premature state publication, stale
   reference consumption, implicit fallback after execution failure or
   resource release before completion. Reuse G05 lifecycle invariants.
6. Select qualified eligible implementations and policies by total critical
   path, transfer, launch, wait, compute and memory cost. Account for
   overlap and contention. Version evidence by hardware, driver, compiler,
   source, profile and workload. Missing/stale costs invoke a named
   conservative reference policy, not fabricated measurements.
7. Separate host marshal, H2D API, submission, synchronization, D2H,
   unmarshal, device event interval, native CPU and total wall. Overlapping
   intervals are not additive; a device event interval is not GPU busy time.
   Use same-host ABBA and separate instrumented runs; report CPU process
   microbenchmarks and actual video throughput separately.
8. Initial hardware scope: portable CPU, AVX2 with runtime OS/ISA support,
   and V100 SM70. Other ISA/accelerators are extension points only. Keep
   default physically qualified paths; explicit candidate policies remain
   opt-in until qualified. No generic heterogeneous platform, no unrelated
   directory migration, no new ordinary independent-review gates.
9. Work in the existing monorepo, incrementally integrating real runnable
   slices. Focus common 8-bit 4:2:0 TX16/TX32, real 1080p and FFmpeg; preserve
   all valid prior receipts. V100 busy: offline work and host tests only,
   no GPU context creation or competing workloads. Clean only own temporary
   builds after durable evidence is committed.

## Layer responsibilities and boundaries

- Codec Scheduler: AV1 causal dependency graph, trial/reference epochs,
  RD and ordered commit; no hardware-specific decisions in wire syntax.
- Compute Scheduler: pure operation requests, bounded ready frontier,
  algorithm registry, dependencies, execution plans and ownership/lifetime
  contracts; no speculative state publication.
- Hardware Scheduler: interchangeable CPU and SM70 policies choose eligible
  variants, batch granularity, placement, resource budgets, layout, fusion,
  synchronization and data residency. CPU policy considers ISA, caches,
  affinity and threads; SM70 policy considers SM/Warp, shared memory, device
  buffers, streams and transfer costs. Both use actual capability checks.
- Runtime: execute CPU/CUDA work, enforce bounds, verify identity/status,
  track completion and cleanup. Return results to the codec scheduler for
  causal commit. Feedback updates measured-cost policy, not codec semantics.

Keep existing research/g06i entrypoints, native/driver, normative reference,
hwcompute.py and candidate_frontier.py. Add modules when actual consumers
justify them. S01-S09 use existing native/AVX2 and generic compact/frontier
CUDA algorithms; changes required to expose scheduling, transport, ownership
or measurement are allowed. Do not start new specialized transform/search/
filter kernels before S09 host architecture acceptance.

## Stages and acceptance

**S (S01-S09) — scheduling architecture first.** Hardware/resource model,
operation/registry interfaces, actual dependency graph, residency and bounded
memory lifecycle, common planner, CPU and SM70 policies, measured-cost model,
then integrated validation using existing algorithms. S09 host acceptance
requires S01-S08 host criteria, actual scheduler consumption by codec, exact
CPU/host-emulated GPU decision ledger/IVF/reconstruction, fresh pinned
aomdec/dav1d, bounded resource/failure/cleanup tests and offline CUDA build.
The scheduler must demonstrate actual policy selection and safe batching,
not merely interfaces. Stage measurements must distinguish measured,
historical, emulated and unknown data.

S09 physical acceptance additionally requires idle V100 actual execution of
compact/frontier/prepared paths as applicable, same-host comparisons,
real stage timing and resource/cleanup evidence. Host and physical acceptance
are recorded separately: a host-passed S09 permits offline A-stage work
while V100 is occupied; it does not qualify a GPU path or close S09.
If S09 host is not passed, no new hardware-specific AV1 algorithms.
Physical S09 remains mandatory before physical A-stage qualification or
promoting new GPU scheduling policies to default. Do not bypass the idle guard.
This is an engineering dependency, not an extra independent-review workflow.

**A (A01-A05) — hardware-specific AV1 algorithms.** CPU SIMD and SM70
inverse transform/reconstruction, prediction/motion search, loop filtering,
then fused candidate calculation. Build against S-stage interfaces. Scope
"decode" here means normative reconstruction operations consumed by the
encoder (inverse transform, prediction, reference reconstruction and filters),
not a separate standalone AV1 decoder product. Evaluate exact variants by
operation parity, resource bounds, real codec and standard decoder evidence;
strategy variants separately by quality and performance. Compile-time size
specialization, zero-row pruning, Warp reductions, shared-memory layout and
ISA optimizations are candidates, not predetermined winners.

**I (I01-I03) — integration, tuning and delivery.** Combine scheduling and
algorithms, validate physical hardware applicability and resource bounds,
actual native 1080p/multi-GOP/rate control, real-video RD and throughput,
then usable FFmpeg integration and cumulative delivery acceptance.
Independent acceptance only at substantive delivery milestones or real
architectural risks per Owner policy. No default promotion without actual
qualification. No new production/merge claim.

## Inheritance

- HW-R1 slice 01: runtime CPU ISA/affinity, exact operation registry,
  optional AVX2 SSE and stage measurement. Evidence
  research/g06i/results/hw-r1-slice01.json.
- HW-R1 slice 02: actual root-plane frontier (3 groups/6 candidates),
  mixed CUDA ABI and stage measurement. 5583 -> 4603 host-emulated
  requests, all 9799 AC candidates, exact codec/dual-decoder output.
  Evidence research/g06i/results/hw-r1-slice02.json.
- 131 historical effective units are retained, not newly rerun. Existing
  physical V100 results retain their original source/fixture scope.
  AVX2, prepared Driver and frontier remain opt-in; no new qualification.
- HW06 new size-specific Kernel work is deferred to A02; no unpublished
  implementation is assumed complete. The S stage reuses existing kernels.
