# HW-R4 S01/D01 — native external completion and replica publication

Parallel implementation lane from exact Slice03
219fe22ee2c4b2dc2c143888d8206c27e7c49f0e. It changes the native
continuous runtime, not Python codec control or the concurrent N03
motion/Session implementation.

## Actual runtime contract

A bounded Job has exactly one CPU compute callback or ExternalEvent.
ExternalEvent start/ready/retire are single-owner provider operations.
start submits without waiting; ready proves actual completion; retire
must quiesce all accesses, including partial-submission failures, and
must not invalidate the result. Provider must quarantine unsafe
physical allocations internally if hardware completion is uncertain.
No device wait occupies a CPU worker. The owner services every ready
event and queries outstanding events independently of ordered commit.
A bounded 200us timed wait avoids tight polling when no commit is
ready; this is a provisional host mechanism, not tuned CUDA policy.
The caller services progress(false) after admission while producing
new work; no extra background owner or per-wave drain is introduced.

The optional on_completed owner hook publishes numerical/transfer
results before computed dependencies unblock; it must not mutate
ordered codec context. The original commit hook is still strictly
ticket ordered. The test host transfer publishes a registry replica
while an earlier CPU task has not completed, and an independent
provider reads that replica before transfer ordered commit.
Computed and committed edges keep different meaning. CPU/other
callbacks must express dependency waits in the graph rather than
block waiting for work not yet submitted. All provider errors poison
the pipeline, stop further commits, join live CPU work, and retire
started external work before caller-owned memory can be destroyed.
Duplicate live event objects and jobs with ambiguous execution kind
are rejected.

## Actual validation

Final Release CTest 8/8; final affected UBSan CTest 2/2 and actual
numeric replay. Earlier intermediate UBSan full 8/8 is not a final
full UBSan run. Actual fixed input inverse/SSE 24 tasks from existing
real 1080p source/reference, 12 CPU worker + 12 host event service,
four live jobs, peak two external events, 37088 declared live bytes,
49152 registered logical operands, zero live registry entries.
Release and UBSan produce exactly 49344 bytes with archived reference
SHA256 2b6f7371150cf302be7b79eb80daf6cee4fc16718d7680217184240ca48284a6.
Actual native fixed GLOBALMV I/P at 640x384 and 1920x1080, original
CPU continuous path, full IVF, visible recon, tile, canonical ledger,
proposals all match Slice03. Reuse decoder evidence only for exact
bytes; no fresh decoder execution in this lane.

## S01-M01 — completion and causal commit are separate boundaries

A transfer or numeric device event must publish data at actual
completion, not at an unrelated earlier codec commit. Numerical
tasks can then keep running across a stalled causal frontier, while
only the codec owner changes context and publishes ordered decisions.
Treat event submission as outstanding work, not a completion proof;
poison and drain before reclaiming bytes. The mixed native test
uses a persistent host service and real numeric workloads, not
CUDA. The registry test uses a host model for pinned memory, not
physical page-locked memory or DMA. No CUDA execution, physical
overlap, actual GPU transfer reduction or throughput claim is made.

## Next integration

E02 native CUDA driver provider binds actual stream/event and
DMA completions to ExternalEvent, D01/D02 bind physical allocations
and per-object transfer/recon ownership to on_completed. Add explicit
backend capacity/admission and placement; replace provisional poll
policy only with evidence. S01/D01 remain partial until these paths
consume the actual codec. E01 physical multicore and B01 gates remain
separate. No node closure/default promotion or DAG reordering.
