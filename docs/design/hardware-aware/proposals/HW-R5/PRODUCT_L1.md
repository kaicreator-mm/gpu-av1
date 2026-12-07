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
