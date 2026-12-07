# HW-R4 E02 — native CUDA event frontier, scoped physical integration

Base: S01 event provider e4a5146571d14fc79b4fe695741d7bf101f513ef
on Slice03. Native C++ Driver API dynamic loading, no CUDA SDK header
or Python execution dependency. Reuse pinned R3 SM70 cubin
f699b6fe53433c8525726511d0e3b7f7e96be437c456d69f677307cf94ee2023,
adaptive_frontier kernel, Q208 sparse16 groups. Two independent
nonblocking streams and final events, device and pinned host storage
reserved once; one slot per reserved operation, no admission when both
slots reserved. Pack one shared source/prediction per group; caller
provides valid independent candidates. Copy H2D, sentinel, kernel,
D2H, record event. Owner queries event; validates identity/arithmetic
status/SSE before publishing owned results independent of reusable
slot storage. No CPU worker waits on CUDA. Existing Continuous owns
causal ordering. No implicit fallback.

Bound 32 groups, 64 candidates per slot. Aggregate allocated device
1060864 B, pinned host 1060864 B; conservative two-slot local/shared
scratch bound 4227584 B, device plus scratch 5288448 B <128 MiB.
Input/result bytes and sentinel bytes separately counted. Invalid
descriptor rejected before admission. Uncertain incomplete operation
poisons provider, prevents reuse; outstanding DMA targets are
provider-owned (not job data), retained until context synchronization
and teardown. If synchronization fails, no individual free of
uncertain pinned targets; process quarantine required. Explicit close
requires no live reservations and successful context destruction.
Only successful physical teardown qualified in this slice; full
native CUDA fault injection still pending. Owner-thread and exclusive
idle-device admission are caller contracts; no cross-project lock
guarantee from a cooperative project lock.

## Physical verification

Release host CTest 8/8. Physical V100-SXM2-16GB, preflight idle
0 MiB/0%, no compute apps, cooperative project lock and 45s bounded
process, exact pinned cubin, numeric library, source and oracle.
Initial fixed GPU and mixed actual replay passed. Final executable:
- GPU-only 24 fixed real input candidates, four CUDA batches.
- Mixed native CPU/GPU 24 fixed candidates, six GPU groups and six CPU
  groups, 12 candidates per provider, one continuous scheduler,
  identical complete 49344 B independent R3/S01 reference.
- Two full-width batches with 32 groups/64 candidates each, real
  source/reference crops including TX16/32/64; 128/128 candidates
  identical to actual native CPU score oracle, 205824 B.
- Both slots reserved simultaneously, third reserve rejected, peak
  two in-flight CUDA events. Final 12 completed batches / 164 GPU
  candidates, H2D 292304 B / D2H 280496 B / sentinel 280496 B.
- Context destroyed, cleanup errors 0; follow-up GPU 0 MiB/0%.
  No competing process observed at preflight/after.

## E02-M01 — validate real provider before moving codec control

Reuse qualified kernel arithmetic; move transport, scheduling, owned
slots and event-driven completion to native runtime first. Compare all
results against existing independent numeric evidence and full-width
CPU reference, not merely a kernel launch success. Separate physical
execution, outstanding concurrency, actual overlapping intervals and
whole-codec throughput. The first two are demonstrated; physical
overlap and throughput are not measured here.

Next connect the native controller's real mandatory/conditional
numeric requests (not fixed fixture crops) to provider and causal
runtime. Avoid returning every reconstructed candidate: D01/D02
need actual source/reference device residency, descriptor-based
prediction, compact summaries and selected reconstruction consumption.
Current transport still uploads shared host operands and returns all
candidate reconstructions. No traffic savings claimed. No whole IVF
mixed encoder, no fresh dual decoder, no B01 performance gate or
default promotion. E02 physical numeric subset is partial until actual
codec/provider integration and lifecycle qualification. S01/D01
remain partial; no task closure or DAG reordering. Branch is stacked
on PR30 to avoid concurrent N03 controller changes.
