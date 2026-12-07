# HW-R3 reusable engineering methods

This is an evidence-driven living record, separate from the task queue.
Use only applicable methods; do not turn them into redundant review gates.

## M01 — Separate numerical readiness from causal commitment
Evidence: HW-R3 slices 01–03. Map immutable source/reference inputs,
fixed prediction and numerical candidate preparation separately from
contextual rate, RD shape selection and ordered commit. First observe
actual execution, then reverse previously admitted requests, then derive
eligible requests online from present inputs. Confirm actual consumption
and exact final decisions/pixels; do not conflate captured replay with
online admission, or online admission with asynchronous execution.
Avoid speculative shape expansion until the dependency is satisfied.
Slice03 shows 14/14 online root/coarse requests consumed in each of a full
resized encode and native two-SB prefix; 120 deferred refinements in the
resized P frame remain causal. Scope each claim.

## M02 — Data ownership before parallel execution
Evidence: slices 02–03. Distinguish immutable numerical identity from
consumer/trial/location/ordinal identity. Admit consumers explicitly,
publish once, acquire only ready data, release after final consumer,
reject stale generation handles and enforce bounded capacity.
Exclude consumer metadata from shared numeric storage or rebind it.
A diagnostic serialized-payload cap is not a physical memory claim.
Production runtime must qualify actual concurrent event and buffer
lifetimes; do not use a single-thread model as proof.

## M03 — Migrate data contracts before migrating control
Evidence: slice 03 P01 initial ABI. Retain reference implementation;
start with small native typed boundaries that actually execute.
Canonical scan-prefix pack/unpack and visible-to-padded frame ownership
must match the original reference byte for byte. Use a real C client
plus differential tests, not a header-only mock or a stub encoder.
Record the bounded search scope and separate ABI, encoder and runtime
qualification. Do not enlarge coefficient coverage only to claim
generality.

## M04 — Separate performance measures and their provenance
Evidence: slices 01–02. Freeze strategy/input/build and collect repeated
uninstrumented baselines, then collect separate calibrated activity
traces. Interval unions/intersections and task consumer attribution
distinguish useful CPU/GPU overlap from submission or discarded work.
Track actual bytes by direction/object, distinguish logical payload
capacity from allocated memory, and never infer SM occupancy from
launch counts. Freeze thresholds before candidate timing. Unknown
physical measurements remain unknown; fixture accounting is not a
device activity producer.

## M05 — Fail closed, recover exact inputs, parallelize available work
Evidence: slices 01–03. Reject failed input digest, recover from
durable pinned data or actual archived output and verify complete
digest before extracting reference. Check shared GPU idle immediately
before any experiment. SSH timeout is unknown availability, not idle.
When occupied/unreachable, continue independent native CPU
implementation and tests. Jump host is temporary; commit durable
source, methodology and receipts to GitHub. Record actual failures,
limits and remaining gates rather than silently substituting easier
experiments.

## M06 — Qualify the boundary using real consumer state
Evidence: Slice04. Move typed task identity, candidate storage, committed
context and owned frame/packet boundaries into native code. Test actual
codec context at commit and neighboring reads, compare whole output to
reference and round-trip actual packet bytes/PTS, not just synthetic
layouts. Use a separate native core target and public data ABI;
retain independent Python reference. Make actual stage and ownership
limits explicit: single-owner contract is not an async runtime, data
ABI is not a working encoder. Do not export fake session success.
Use generation plus arena identity to prevent cross-owner handle
aliasing, bound stored results and admitted consumers, and delay
release until last completion. Use final exact library pin and repeat
differentials after rebuilding; run ordinary and UBSan tests.

## M07 — Fail performance experiments closed and diagnose the environment
Evidence: Slice04. An idle GPU alone does not imply an uncontended
heterogeneous workload. Six-frame repeat exceeded the original deadline
after one GOP; stop remaining repetitions, do not extend a gate to
manufacture a passing receipt. Preserve failed job ID, actual elapsed
and CPU time, completed scope and observed host state; do not attribute
failure to CPU load without evidence. A tool available in a package
index is not yet a qualified activity trace producer. Prefer pinned
isolated tooling with actual clock/consumer calibration. Reference
hashes should come directly from pinned receipts, not manually copied
strings: a missing digest substring caused an initial assertion;
corrected test then repeated exact full differential.

## M08 — Native migration must change the actual consumed result
Evidence: Slice05 P02. Use typed C ABI and native arithmetic output,
run the independent reference on copied rows, compare every symbol's
range, renorm, loaded bits and replay value, then return the actual
native bytes/state to the real encoder. Require complete IVF/recon/
ledger parity, not only unit-level arithmetic or a wrapper that
returns reference output. Retain bounded failure-atomic output.
Distinguish exact migrated component from still-Python syntax,
decision, assembly and session. Optimize workspace and hot-path
diagnostics only after correctness and measurement.

## M09 — Qualify concurrency with actual work and explicit execution affinity
Evidence: Slice05 P03. Use fixed admitted data dependencies, real
native worker threads and existing codec numerical operations;
compare serial vs concurrent result bytes and an independent consumer,
then commit and release by deterministic identity. Distinguish
computation completion from contextual commit; the current window
barrier is an intermediate contract, not final streaming runtime.
Check actual allowed logical CPUs, physical core topology and legacy
algorithm affinity constraints before claiming parallel scaling.
The original four-worker test rejected a two-CPU host; the older
OpenMP inverse entrypoint required CPU0 and rejected an unpinned worker.
Reuse the already qualified per-CPU inverse entrypoint with private
buffers and explicit worker affinity, rather than weakening checks.
Record true observed in-flight/completion order, not fabricated
hardware activity or a speedup from a single tiny sample. Failure
must join accepted workers before any dependent commit/release;
commit failure requires poison handling, not rollback assumptions.

## M10 — Move compact algorithm contracts without changing numerical decisions
Evidence: Slice06 P02. Reuse qualified symbol algorithm with an ordinary
C ABI and bounded typed sparse input/output rather than depending on
CPython object layout. Validate all context and symbol fields against
the independent reference, then feed the native plan to real encoding
and check full output. Preserve CDF and floating Rate semantics until
a separate exact accumulation contract is established. A language/ABI
migration is not a new ISA optimization or a performance result.

## M11 — Distinguish computed and committed dependencies
Evidence: Slice06 P03. Persistent workers should run ready immutable
numeric tasks independently of codec-owner commits. A task that reads
published context must depend on the commit event, not just numerical
completion. Commit ready results in deterministic order while unrelated
tasks remain active; explicitly test that a commit can unblock a running
task (a window-end barrier would deadlock that fixture). Reuse workers
across windows and validate actual candidate bytes, ordered retirement
and failure poisoning. A failure may race an already-started commit:
do not claim rollback; drain in-flight operations, block future
admission, and withhold incomplete product publication. Current window
executor remains bounded and owner-synchronous, not a device event
runtime. Record actual core topology and no scaling claim from SMT.
The recovered six-frame GPU experiment used unchanged bounds after
measured host conditions improved; it is one baseline observation,
not a controlled causal attribution or a substitute for repeatability.

## M12 — Compact cost first, materialize syntax only when consumed
Evidence: Slice07. Do not allocate or exchange full diagnostic syntax
for every candidate just to compute its cost. Pass a compact numerical
operand and typed probability profile; return scalar Rate/context and
the minimum result metadata. Keep normative row order for final
serialization and expand only when a real consumer needs it. Verify
unchanged candidate set, context and complete output. Native reference
composition reduced Python row materialization from158640 to19389,
not measured PCIe traffic or speedup. Retain immutable inputs, and in
production use compact profile IDs and data handles rather than copying
full profiles. Internal native row creation and repeated winner
planning are residual costs; measure before further optimizing.

## M13 — Pin exact numerical lookup assets and qualify the composition
Evidence: Slice07. An apparently equivalent std::log2 LUT differed
at Q15 width4247. Export exact reference binary64 values, store
reproducible hex constants and pin packed table digest; use compensated
sum in original order, disable fast-math and contraction. Validate
every legal width, random multi-term sums, full contextual profiles
and actual RD/whole-encode decisions. CDF tables can include unused
contexts beyond the initial observed range; admit the real table
domain rather than silently truncating. Test composition of actual
native candidate cost and native selected tile writer, not just
isolated component success. The complete Python reference remains
the independent oracle.

## M14 — Shared-device availability must hold across the measured run
Evidence: Slice07. Start idle guard is necessary but not sufficient
for controlled performance experiments. A second six-frame run
completed GOP work but another GPU job appeared before final guard,
so publication failed. Preserve that failure without counting it
as a valid baseline or blaming codec arithmetic. Coordinate
cooperative device reservations across projects where possible,
honor final resource/identity checks, never interrupt other workloads.
Keep successful and invalidated runs separate, continue independent
host implementation and do not relax acceptance to gain samples.

## M15 — Integrate the real ready frontier before expanding the scheduler
Evidence: Slice08. Use actual root and child requests admitted by the
codec, not a synthetic scheduler-only benchmark. Submit one bounded
wave, share immutable operands across its hypotheses, retain private
worker workspaces and publish ordered group results as ready.
Require exact whole output and original decisions, actual consumed
counts, retired ownership and stale/duplicate rejection. Report
out-of-order completion and pre-retirement consumption separately
from measured CPU/GPU overlap. Count logical payload vs a clearly
defined hypothetical duplication baseline, not an unmeasured PCIe
saving or a comparison to an already packed GPU implementation.
The two-worker full encode was slower on a single physical core;
do not promote it. Real performance requires cross-block batching,
resource-aware worker placement, device event completion, compact
result summaries and reconstruction lifetime, native control and
calibrated physical measurements. Three valid repeat baselines provide
a workload-specific noise reference, not a universal performance gate.

## M16 — Expand the actual independent frontier, not merely the queue capacity
Evidence: Slice09. Start from proven fixed prediction dependencies,
admit consecutive SB roots from current immutable operands, retain
exact request identity, batch and consume every original candidate
without changing RD/context order. Keep ordinary narrow admission
unchanged and introduce explicit bounded cross-root validation.
Measure actual candidate counts, consumed versus discarded, batch
sizes and whole-output parity; distinguish enlarged capacity from
observed launch size. Four-SB fixed roots replaced58 waves with15,
but overall only2598->2555, same AC and byte counts; single-core
timings were slightly worse. Do not mistake local reduction for
system throughput. Expand mandatory split/coarse work first, keep
conditional shape generation causal, avoid redundant computation,
and overlap independent producer/consumer with device events rather
than draining every prefetch batch.

## M17 — Obtain physical activity evidence before optimizing kernels
Evidence: Slice09. Use an isolated pinned profiler; target capture
can succeed while import/export fails. Preserve raw stream provenance
and resolve importer dependencies without rerunning encoding or
changing system environment. Validate exported kernel counts and
actual copy bytes against the independently produced codec receipt.
Keep sanitized reproducible activity intervals and distinguish kernel
union, copy union, memset union, intersections and host API spans.
Actual native4 trace shows only8.30% GPU activity time, zero
compute/copy overlap and AC grids1..6 on80 SM; prioritize useful
batch breadth, asynchronous event ownership and operand residency
before micro-optimizing arithmetic. Activity fraction is not SM
occupancy; instrumented elapsed time is not a benchmark candidate.
CPU scheduling, task dispositions and clock correlation still required
for full useful heterogeneous overlap qualification.

## M18 — Widen the useful work frontier using the existing exact kernel

Evidence: Slice10. Admit only proven mandatory fixed-prediction
numeric work across blocks, including split trials and coarse TX
whose evaluation is guaranteed; keep conditional refinements causal.
Use a separate bounded layout rather than weakening legacy operation
admission. Reuse exact packed kernel and measure actual grid,
candidate consumption and original output; verify no extra AC
work, no CPU fallback and full retirement. Wide fixed batches reached
63 blocks on actual V100, replacing19110 narrow waves by1344 wide
batches. Local launch reduction is valuable only if the complete
pipeline benefits; do not promote a slower/unqualified reference
adapter merely because a single GPU stage improves.

## M19 — Separate device efficiency, traffic volume, and system throughput

Evidence: Slice10. Compare real traces at equal candidate strategy and
input: kernel activity union decreased3.681->2.544s while logical
H2D rose slightly and D2H stayed constant. The device activity
fraction decreased8.30->5.88%; this is not an occupancy metric
or automatically a regression, because the same work can complete
faster. Tiny incidental copy/compute overlap is not an asynchronous
pipeline. Require deliberate overlap with independent useful work,
bounded event-driven lifetimes, resident operands and selected result
handles, measured end-to-end on controlled paired repetitions.
Reduce host serialization, per-candidate Python materialization
and waiting rather than inflating batch size or optimizing low
probability cases. Treat unpaired instrumented timing as diagnostic,
not acceptance. No default promotion without throughput and correctness.

## M20 — Use independent event-owned slots and deliberate producer overlap

Evidence: Slice11. Separate host-pinned and device buffers for each
in-flight generation, queue H2D/compute/D2H on its own stream and
record the event after the last transfer. Reuse only after event
completion, validated result identity and retirement. Apply bounded
backpressure rather than a device-wide barrier on every submit.
Submit chunks during actual preparation, not after building the
whole window. Bound combined scratch and allocations, preserve
ordinary causal context order, poison and drain accepted work on
failure; quarantine pinned memory when DMA completion is uncertain.
Use host emulation to check exact ABI and lifetime/fault contracts,
then actual physical codec consumption separately. The same output
and candidate counts are necessary but not sufficient for a
throughput claim. Outstanding counts are not calibrated overlap.

## M21 — Distinguish real asynchronous execution from measured overlap

Evidence: Slice11. The actual two-slot V100 encode completed with
1344 batches retired and exact reference output; observed wall42.312s
vs unpaired46.068s, promising but not paired evidence. A later trace
was blocked by another GPU job. Do not infer simultaneous execution
from submitted-but-unretired counts or API spans. Preserve separate
host/physical evidence, reject contested measurements, use the
available host product work rather than interrupt other workloads.
Measure actual CPU and device intervals, bytes and end-to-end
throughput; optimize selected reconstruction and frame residency
next because all returned bytes remain unchanged. The original
window drain still prevents full continuous RD/device overlap.

## M22 — Rebase the execution plan when local improvements do not achieve the system objective

Evidence: Slice09–11 and owner direction 2026-12-07. Wide CUDA
batching reduced launch count and traced kernel time, and actual
double-buffer execution preserved exact output, but the latest four
frames still took42.312s and cross-device traffic remained318.982MB.
Python still owns codec control and window barriers remain; actual
useful heterogeneous overlap is unqualified. Stop treating local
adapter improvements as the primary execution path. Preserve valid
primitives, physical receipts and independent oracle, then make native
controller, global dependency runtime and shared data ownership
parallel critical workstreams with a real mixed Session as their
integration point. Define actual product consumption and physical
acceptance before ISA specialization, rather than rewarding task
counts or isolated device metrics. HW-R3 graph frozen at Slice11;
HW-R4 is the sole active execution graph. Proposed practical metrics
are not retrospectively accepted or silently relaxed.
