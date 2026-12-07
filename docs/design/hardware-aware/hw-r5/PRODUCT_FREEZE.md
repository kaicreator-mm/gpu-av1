# HW-R5 Product / L1 Freeze — owner-approved scope

Authority: Owner approval recorded #28/7483047679, following the
ADS_INTAKE decision packet fe8bc56db47b4583dfb3cc8cc204d7b71e541dd4
and #28/7482980550. Review evidence: #33/7482560654 ACCEPT_SCOPED,
0/0/0, exact R2 a21ec6ae361ba86b0084aaa97f6797fd05bfb568, tree
3040c043bfb4ba2d95f31c6018345ae4bd1c33c9. Reviewed product
scope unchanged; no assertion of runtime validation.
ADS adoption PR34 merged 09af809e5219406cad1c61c77b10673ae43c3ca9,
tree f2449b2cd26fa05158a30837f3eb3d3ad9e1bd13; exact pin
933c4fd3e0e1b9f1a73ed6a9b552077baaf5376c, A1 manual protocol.
This freezes Product authority, not the proposed L2 or Task DAG.

## Goal, consumer, scope

Maximize useful end-to-end encoding throughput on the admitted hardware,
not resource occupancy, GPU-only computation, or isolated kernel FPS.
Native AV1 Session and FFmpeg consumers; 1080p 8-bit YUV420 Q208
closed GOP motion and 640x384 development/compatibility first.
One semantic workload graph supports CPU-only and heterogeneous execution.
Codec owns candidate semantics, quality, normative decisions and publication;
elastic scheduling chooses legal execution plan from task and resource
capabilities. Actual output must preserve candidate identities/ties,
canonical ledger, IVF and reconstructed pixels for the same strategy,
fresh independent dual decoders. Changed strategy is separate opt-in
matched rate/quality, not a throughput shortcut. No quality degradation,
unbounded buffering, silent failure fallback, or resource interference.
4K, extra coding profiles, general-purpose distributed framework,
deployment and arbitrary realtime guarantee are out of scope.
Preserve public legacy ABI unless explicitly approved; additive Session
entry for new behavior.

## Resource authority (R5 only)

Resource ceilings, not fixed reservations. On the observed V100 host:
- All currently admitted CPU physical cores including control/owner/I/O;
  SMT only if measured beneficial; count all execution threads.
- Total GPU allocated bytes plus conservative scratch <= min(14 GiB,
  currently free bytes minus 1 GiB), with real headroom and actual
  cooperative exclusive lease plus idle/no compute apps checked under
  lease before creating any context. If no admission, CPU-only or host
  work; no preemption. Retain lease through verified teardown; accounted
  quarantine on uncertain accesses.
- Host RSS including pinned <= min(48 GiB, actual MemAvailable minus
  8 GiB), initial pinned <=1 GiB within host envelope. No active swap.
  Re-evaluate available resources and pressure; deny infeasible requests.
  On smaller host, use its actual safe available envelope, never the V100
  host's nominal allocation. Do not reserve merely to fill capacity.
- 128 MiB device+scratch and 2 GiB process remain low-resource regression
  profile and existing R4 authority. R5 approval does not retroactively
  alter R4 or other projects' resource constraints.

## Success / release boundaries

First engineering milestone >=1 FPS same-strategy native 1080p;
not a final performance ceiling or a claim of present achievement.
30 FPS long-term exploration, not a frozen release promise.
Historical 80% transfer reduction is diagnostic, not a hard gate:
admitted tradeoffs may increase transfers if actual throughput improves.
Report single-session throughput and latency and separately independent
session aggregate throughput. No numeric tail-latency SLA was approved;
bounded queue/lifetime and actual latency reporting are mandatory.
Final qualification requires real full native and FFmpeg encoding,
fresh dual decoders, exact correctness, failure/lifetime and resource
safety, reproducible near-best tested feasible schedule under admitted
resources using finite prospective comparison against pinned same-workload
CPU-only/serialized/mixed baselines. Demonstrate useful throughput benefit
beyond measurement noise or record unmet objective/block promotion;
do not claim mathematical global optimum. Resource saturation and every
remaining bottleneck/unknown must be evidence-qualified.

Bounded calibration and architecture feasibility runs are authorized
within the above envelope; separate calibration inputs/receipts from
evaluation. B01/Q01 measurement protocol (repeat count, candidate/run
budget, uncertainty, meaningful improvement and plateau) must be fixed
prospectively before evaluating qualifying results. Numeric latency
or other new product targets require separate authority, not inferred
from a measured result. R00 scoped legacy comparator is not a full
motion baseline. Current full same-strategy comparators must be pinned
before Q01. Required actual checks and applicable reviews cannot be
waived by this freeze. No code task dispatch before L2 and Task DAG
freeze/admission. Product viability is a measurable engineering
objective, no unconditional speed guarantee; material contradiction
routes to Owner, not retrospective target changes.
