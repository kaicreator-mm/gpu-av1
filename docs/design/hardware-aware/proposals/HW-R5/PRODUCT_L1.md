# HW-R5 proposed Product / L1 scope

Owner intent: maximize effective end-to-end AV1 encoding throughput
under available/admitted hardware, while preserving correctness, quality,
latency constraints and resource safety. Primary consumer native Session
and FFmpeg; primary scope 8-bit YUV420 native 1080p closed GOP motion,
640x384 development and low-resource compatibility. Same strategy
exact candidate identity, ties, canonical replay, IVF/recon and fresh
dual decoders; changed strategy separately matched rate/quality.
CPU-only and heterogeneous execution must consume the same semantic
tasks and produce equivalent outputs; resource configuration selected
by elastic scheduling, no fixed CPU/GPU partition. Shared V100 must not
be interrupted; use host work when unavailable. Report single-stream
FPS/latency and distinct aggregate throughput. No guarantee of universal
optimum, artificial occupancy/memory fill or expanded codec scope.

Acceptance: real native representative video and FFmpeg, tested resource
scaling/near-best feasible plan under a finite prospective measurement
protocol, physical resource and transfer evidence, robust lifetime/error
handling. The historical proposed 1fps/80% milestones are not owner
confirmed, not current achievement; freeze practical targets and
latency/quality/resource envelope prospectively before qualification.
Architecture design and task plan are candidate evidence, not frozen
Product authority. Owner must approve exact scope and resource contract.

## Pre-activation authority and calibration

Before activation, Product authority must approve exact semantic scope,
quality, latency/success criteria, safe CPU/host/pinned/device+scratch
resource ceilings, headroom/no active swap and shared hardware admission
policy, including any provisional calibration limits. Current R4 limits
remain binding for current R4 work; higher R5 limits are not authorized
by this document. If product viability or numerical gate is unknown,
use separately authorized bounded Product Research/calibration and an
Owner decision before Product Freeze, or later governed Product amendment.
Do not derive success thresholds from qualifying results. No freeze is
implied by a review or calibration receipt.

Resource discovery is a snapshot, not reservation. Acquire a cooperative
exclusive project GPU lease and verify actual idle/no compute apps under
lease before creating any context; recheck available memory and admitted
ceilings including scratch, host/pinned allocations and CPU owner/workers.
If shared admission cannot be established, use CPU-only legal plan or
host work; never preempt. Lease persists through confirmed teardown,
uncertain DMA targets remain accounted/quarantined and fail closed.
Bounded calibration must be separately authorized with inputs, maximum
resources and run budget; no hidden elevation. Separate calibration
inputs/receipts from evaluation. R00 is only the exact available legacy
scoped comparator. Before Q01 evaluation pin current same-strategy,
same-workload full native CPU-only and serialized/mixed comparators from
C01/X01 (X01H CPU runtime comparator as applicable); unknown comparator
blocks evaluation, not independent host development.
