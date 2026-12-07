# HW-R5 R2 — L2 architecture decision and Freeze

Architecture planning owner: current Web designer/control-plane context,
following Owner-approved Product #28/7483047679 and explicit continuation
of the L2-to-DAG workflow after #28/7483261060. No change to Product scope,
resource authority, quality or success criteria. Frozen Product
1a255d961d2b8d8aa88c2733ff064e6cebe91ac8, ADS 4.19.0 exact pin.
Architecture normative design and migration baseline: unchanged
R2 DESIGN.md, PROJECT_STRUCTURE.md and TASK_DAG.json under proposals/HW-R5
at a21ec6ae361ba86b0084aaa97f6797fd05bfb568, independently accepted
#33/7482560654, 0/0/0 on six remediations. Reuse both accepted design
and subsequent real L2 evidence. No new broad independent design review
selected: no material new architecture pattern, implementation and
interface reviews remain selected by actual Task risk.

## Decisions and constraints

Choose in-process decoupled semantic task processing, generic elastic
scheduler/planner, runtime and CPU/CUDA/DMA providers with neutral typed
contracts and versioned capability registry; not static device assignment
or per-block exhaustive search. Alternative fixed pipeline (R4) cannot
derive schedule from resources; general distributed optimizer/RPC would
add hot-path overhead without supporting this product. Keep Monorepo
and stable C ABI, target-first incremental migration. Planner derives
legal placement, granularity, data locality, concurrency and resource
budgets from task/resource/cost graph; feedback only replans future
unsubmitted work or safe epoch boundaries. Codec owns exact search,
conditional expansion, tie-breaking, contextual RD, entropy and true
reference publication. Generic scheduler/runtime must not depend on
AV1 data or algorithm types. Providers own actual device execution.
Use the real Session -> semantic producer -> planner -> runtime/provider
-> ordered codec commit -> Session/FFmpeg output path; selected-path
acceptance at X01H, X01 and Q02, not a defined-but-unused API.

Versioned data, expansion seal/retained ownership, producer event,
actual readers/DMA completion, ordered semantic commit, retirement
and atomic multi-resource admission are distinct. Require a bounded
release path with capacity reserved for dependent select/gather/copy/
commit before any retained producer is admitted. No ordinary work can
consume reserved release credits. No early reclamation or in-flight
migration. On fault quiesce or quarantine unresolved accesses, count
resources, fail closed rather than silent CPU fallback. Legal CPU
placement when GPU unavailable is not fault recovery.

Initial mixed Session can use explicit host-mediated immutable reference
publication with completed reconstruction and required filter semantics;
do not depend on unproven direct device publication to first achieve
correctness. X02 must build and evaluate persistent multi-frame device
residency and direct selected-device reference consumption on supported
actual codec work with real filter dependencies where applicable.
Promote only safe and measured beneficial placement; explicit transfers
if necessary. This does not remove X02 or throughput optimization:
it makes the initial safe boundary and evidence-before-optimization
rule explicit. Zero-filter GLOBALMV research is not proof of nonzero
filter/fractional motion/device-reference production behavior.

## Material UNKNOWN dispositions

U1: EXECUTABLE_DEMO_REQUIRED -> scoped E3 PASS. Actual native fixed
GLOBALMV I/P AC proposals dispatched on V100, consumed by unchanged
RD and actual bitstream commit; 64 groups/85 candidates across 640x384
and1080p, all five artifacts and fresh dual decoders exact. Exact receipt
d2de324a13f759a6282a88493e0e790c06474d3f,
research/hw_r5/results/l2-actual-boundary/receipt.json.
Full motion/NEWMV, selected Session ABI, general semantic graph and
CPU-only/mixed plan remain UNKNOWN as implementation behavior. Bounded
selected-path validation assigned C01/C02/X01H/X01, using same-strategy
reference and no hidden fallback; not necessary to implement full
production before freezing architecture. A contradictory seam reopens L2.

U2: EXECUTABLE_DEMO_REQUIRED -> scoped E3 PASS for real retained
consumer and host-mediated reference sequence. Initial negative
0076fab1c26e8e7bed395466efc2dbf7ff8cfffb: 48 groups/53 candidates,
zero RD winners, exact 5 actual frames and pressure checks. Positive
437d93502525c42eb2c93aa43d93c85d8a187757: 46 groups/53 candidates,
one actual committed 64x64 luma AC winner (4096 bytes), 24 exact output
artifact comparisons, 3 reference-chain and 4 fresh decoder comparisons.
Small two live retained slots reject third reservation, invalid
selection and premature close; HD actual gather with one retained
slot, final P consumes previous complete host reconstruction. Distinct
witnesses, not a two-live-slot actual RD gather proof. Evidence
2395292a42fd849b9f43ef4f64467c5b065ccfb4,
research/hw_r5/results/l2-retained-positive/receipt.json,
SHA256 aa45c4668f763d8be2c800df97f5b6be95c17fc025d822b659c5af8ec54cc17b.
D02 actual two-slot rolling numeric gather evidence separately reused
(PR32 exact69140d5d9cb69a9e6b0f189fbdd77af5ff1adc00).
Combined scoped evidence supports the chosen retained result/event
boundary and safe reference baseline. General multi-resource progress,
two retained slots with actual chosen gather under competing tasks,
unexpanded successor seals, asynchronous fault/quarantine and direct
device filtered reference versions remain UNKNOWN in production. Safe
deferral with mandatory specific owner: S01 neutral contract/progress
negative tests; R01/R02 actual bounded provider and failure/ownership;
X01 actual constrained two-slot RD selection; X02 direct device
reference/filter and multi-frame versions; S03/Q01 live-credit replan.
No promotion without evidence for each used capability. Explicit
unsupported paths use qualified CPU variants or host-mediated publication;
unexpected execution failure fails closed. If legal release capacity or
version contract cannot be implemented, hold integration and reopen L2.

U3: STATIC_EVIDENCE_SUFFICIENT for selecting resource-driven architecture,
not for throughput qualification. R4 baseline and R00 isolated preflight
fa3e2fec1c1644cff6e55252c1d7e0d6972d2e4e establish real existing host
and numeric GPU primitives, not maximum throughput. Actual full-codec
performance, memory/bandwidth/SM scaling, scheduler overhead, overlap
and optimal resource configuration UNKNOWN. B01 freezes measurement
protocol before Q01; Q01 and Q02 bind same-strategy CPU/serialized/mixed
and final FFmpeg holdout. A01 only measured hotspots. The H1/H2
deliberately serialized, selected-case experiments are not FPS evidence
or 1fps milestone attainment. Retain negative results.

## Freeze disposition

Adopt reviewed HW-R5 R2 architecture and module boundaries, plus these
evidence-qualified safe initial composition and validation assignments.
The remaining unknowns are implementation/performance qualification,
not permission to choose another architecture. All are explicitly owned;
no additional pre-freeze demo needed for chosen initial architecture.
Do not merge entire research branches or mark source/product qualification
from this record. Actual Task DAG freeze and native issue dependency
materialization are subsequent separate steps. Existing HW-R4 execution
authority and historical receipts remain unchanged. R00 must reconcile
exact committed R4 sources; exclude uncommitted N03. No production Task
dispatch until legal native DAG, Task Pack, current base and accepted
claim. All material contradictions route to owning Architecture/Product
decision, no silent changes.
