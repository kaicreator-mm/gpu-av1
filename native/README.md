# HW-R3 native implementation

Initial P01 data ABI. Build with CMake and a C++20 compiler:

    cmake -S native -B build/native -DCMAKE_BUILD_TYPE=Release
    cmake --build build/native
    ctest --test-dir build/native --output-on-failure

`gav1_data` currently implements owned immutable CPU frame storage for
640x384 and native visible 1920x1080 (bottom padding to 1088), read-only
plane views and canonical sparse 16-position coefficient pack/unpack for
TX16/32/64 in the existing bounded research strategy. The public C ABI
is versioned independently of the implementation. Input is contiguous
8-bit YUV420. A frame owns a copy; view pointers cease to be valid when
the owner is destroyed. Calls require valid caller-owned buffers and
non-aliasing input/output, and no concurrent destroy. No thread-safe
shared ownership, device allocation, full AV1 coefficient coverage,
encoder frame-to-packet implementation or production ABI stability is
claimed yet. C ABI status values report unsupported and invalid inputs
without throwing exceptions across the boundary.

Next P01 work: typed source/reference/candidate IDs, variant and policy
identity, native context grid and bounded arena ownership, encoder C
ABI contract and actual integration smoke without fictitious packet
generation. P02 implements real encoding; P03 implements readiness,
backpressure, events and deterministic commit. Keep Python as the
independent oracle and reuse existing native algorithm implementations.

## Slice04 P01 scoped native data and API contract

Native C++ execution data in `gav1_core` (static library) is separate
from public C data ABI in `gav1_data` (shared library).
- TaskId separates frame/reference, immutable operand BufferId
  (epoch, generation, slot), SB, partition, motion, leaf and TX
  geometry, plane, ordinal, Q, variant/policy and zero policy. Operand
  IDs must denote exact immutable numerical inputs or slices, not
  merely a whole frame ID reused for different crops. The owner and
  runtime must issue/validate IDs; no content hash is performed in the
  native hot path.
- CandidateArena preallocates bounded slots, each storing compact
  coefficients, scalar SSE and at most 4096 reconstructed pixels. It
  has explicit producer state and up to 8 explicitly admitted
  consumers/slot; handles include arena identity, slot and generation.
  Shared results exclude contextual rows and ordinal. Allocation
  reporting counts slot vector capacity, not complete process memory.
  This single-owner model is not a concurrent allocator. P03 owns
  synchronization, cancellation/poison, actual task completion and
  device event lifetime; read access must not survive release.
- FramePair owns source and published reference, checks consecutive
  local GOP epochs and profile, requires explicit read retirement
  before publishing reconstruction; reset is only allowed with no
  active source. The caller must certify actual completed readers;
  P03 implements that proof. Source/old reference are destroyed after
  publication; temporary reconstructed owner can coexist during commit.
- ContextGrid stores admitted 32-luma partition cells, three plane
  coefficient contexts and four 16-luma TX contexts. Validates all
  four cells before raster-order SB commit, no partially visible
  failed commit. Trial-local contexts remain a P02 concern. Out-of-
  frame/uncommitted cells are empty. Actual reference two-frame trace
  verified 120 commits and 1680 reads.
- Public encoder.h implements config validation for the initial fixed
  Q208/30fps/8-bit420 closed-GOP optional coarse-error+sse-best
  research strategy (640x384 or 1920x1080) and owned packet storage,
  with pts=dts, duration=1 tick and 50000-byte cap. It stores genuine
  supplied payload, does not validate AV1 syntax or generate packets.
  Four real archived IVF packets round-tripped exactly.

### P02 encoder session interface contract (not exported until implemented)

The P01 data ABI is actually linked and tested. The next native codec
must expose a separate versioned opaque session, not dummy success or
always-unsupported encoder symbols. Planned session boundary:

    create(config, out_encoder)
    send_frame(encoder, visible_yuv420, length, pts)
    receive_packet(encoder, out_owned_packet)
    drain(encoder)
    destroy(encoder)

Create validates the admitted profile and initializes native codec
state. Send copies/owns input before returning success, assigns a
local GOP epoch and monotonic global PTS, never publishes partial
input on error. Receive transfers a real owned packet only after the
corresponding codec commit; empty-but-not-drained returns AGAIN,
fully drained returns EOF. Drain rejects new input and retires any
accepted work; error poisons the session and no partial packet may
escape. Define AGAIN/EOF/FAILED status extension when implementing
the session; no unresolved or fictitious function exports now.
Destroy must safely retire actual resources. The caller owns each
received packet until packet_destroy; the data view is read-only.
The P02 vertical slice must first produce real exact CPU packets,
then extend the admitted profile. P03 implements actual asynchronous
execution behind the same boundary. No Python production hot path.

P01 scoped data/interface gate complete; P02/P03 can proceed in
parallel. No claim of actual native encoder, dynamic scheduling,
device memory, full coefficient syntax or product ABI stability.

## Slice05: actual arithmetic and native ready graph

P02 starts with `gav1_entropy_encode`: bounded native integer arithmetic
tile writer and replay state, consuming explicit CDF/symbol arrays. It
uses a bounded MSB-first bit vector and tail carry propagation rather
than Python arbitrary precision. Output bytes and per-symbol state are
published only after complete successful validation/replay. Current
implementation is correctness-first; the byte-per-bit workspace and
diagnostic replay are not optimized production memory/performance
claims. Actual two-frame 640x384 reference encode consumes native tile
payload, with 7642 exact arithmetic states and exact full IVF/recon/
ledger. Candidate search, coefficient syntax generation and OBU/session
assembly still use the reference; P02 remains open. Next port sparse
coefficient symbol planning and exact contextual CDF/rate with compact
rows, then actual key-frame CPU encoder and session, followed by inter.

P03 starts with `run_ready_graph`: fixed bounded topological window,
native worker threads, ready queue, dependency completion, exception
propagation and caller-ordered commit after a window barrier. Independent
tasks can execute concurrently and finish out of order. Dependencies
mean computed, not committed; tasks depending on committed codec state
must be in a subsequent window until an explicit commit dependency
runtime is built. No persistent workers, dynamic streaming submission,
GPU events, cancellation/poison integration or full bounded byte
accounting yet. Compute failure joins all workers before returning
and prevents any commit; a commit failure may have already committed
earlier tasks and must poison caller state. The callbacks must not
wait for unadmitted work. Actual 24 fixed inverse/SSE candidates on
pinned native source/reference across four SBs and three planes
consume the existing per-CPU inverse entrypoint using private buffers
and worker affinity; results go through CandidateArena and are committed
in original order, exact against independent Python reference consumer.
Two workers on two SMT logical CPUs of one physical core; peak two
in flight and observed completion 1,0,...; not physical multi-core
scaling or codec throughput evidence. P03 remains open; next bounded
persistent executor, explicit computed-vs-committed dependencies and
event/poison/retirement integration. No CUDA context in this experiment.

## Slice06: compact native coefficient planner and persistent CPU executor

P02 `gav1_coeff_plan` accepts the existing bounded 16-scan-position
coefficient ABI and produces typed field/symbol/context/ordinal/position/
level rows, plus coefficient context, without CPython. It derives the
numerics from the HW-R2 coefficient planner and retains the existing
scan and context tables. Fixed 512-row workspace; no partial output on
invalid coefficients or insufficient capacity. 918 independent reference
row comparisons and actual two-frame consumption (17333 calls, 158640
symbols), complete IVF/recon/ledger exact. The test adapter still
selects CDF and materializes Python rows. The original Python rate
uses version-specific compensated summation and exact precomputed
double values: port separately with a pinned accumulation contract,
not arbitrary reassociation or fast-math. No native encoder session.

P03 `Executor` owns persistent native worker threads and runs bounded
topological windows with separate computed and committed dependencies.
The submitting owner commits in original index order as each eligible
result becomes ready, while other tasks may still compute. There is no
window-end barrier before commit. Run is synchronous for the owner and
retires all in-flight work before returning or throwing; later windows
reuse worker threads. Invalid graph admission precedes execution.
Compute/commit failure poisons the executor; no future dispatch after
failure observed, no rollback of earlier or already-started commit.
Do not reenter the executor from callbacks or destroy it while run is
active. Candidate and frame lifetimes remain caller-owned; no CUDA
events, dynamic task addition, full byte budgets or asynchronous external
submission yet. A contract test proves commit can unblock an unfinished
independent computation and commit-dependent work observes publication.
The actual inverse/SSE driver executes 24 candidates per arm (serial
and two successive persistent two-worker windows), with private
worker buffers and explicit affinity, out-of-order completion, exact
results and ordered Arena retirement. Single physical core, two SMT
threads: no multicore scaling, controlled speed or GPU overlap claim.

## Slice07: compact candidate cost and selected syntax

The native `gav1_rate_sum` and `gav1_coeff_cost` use a frozen 32768
positive-Q15-width binary64 LUT (packed little-endian double SHA256
8a4ce5a9bc8fc4726b040e2f6f31a1ac2c830981d769663434e851560ca9e076)
and explicit compensated accumulation matching the pinned Python
3.12.3 reference. No fast-math or FP contraction. A runtime std::log2
table was rejected because of a first observed bit difference at width
4247. The reproducible exporter is reference-only; production C++ uses
checked-in exact hex doubles, not Python. Profile entries use 42 CDF
contexts per field, with width validation and bounded packed table.
The profile owner still selects actual normative CDFs; a typed native
profile registry and actual contextual selection remain to be ported.
The cost API returns bits, symbol count and coefficient context, without
passing individual rows to the caller; internal plan rows are still
materialized on the native stack. Caller must supply the correct profile.

Actual resized two-frame reference consumer: 17333 cost calls/158640
planned symbols; only 5230 calls/19389 symbols expanded into Python
rows (87.78% fewer materialized Python rows vs Slice06). Lazy expansion
still occurs in intermediate chosen tree/trial rows, not just globally
winning syntax; coefficient planning can be repeated on expansion.
Composed native rate and selected native arithmetic entropy (7642
symbols) produced identical complete reference ledger/IVF/recon.
All32768 widths,1024 random sum sequences and918 profile cases exact.
This is an opt-in actual reference integration experiment, not a
native encoder, controlled speed measurement, memory or PCIe claim.
Keep candidate numeric summary distinct from winning syntax and avoid
moving diagnostic objects between workers/devices. Native keyframe
control and real CDF registry are next P02 work; P03 must connect the
persistent executor to actual admitted codec numeric work rather than
only extending generic scheduler tests.

## Slice08: real codec asynchronous CPU score provider

`gav1_score` is a separate shared C ABI provider using the existing
persistent Executor and pinned inverse_native_on_cpu algorithm. One
live bounded wave, up to three prediction groups, two AC candidates
per group. Source/prediction copied once per group; sparse coefficient
prefix copied per candidate. Persistent coordinator and workers, private
legacy inverse ABI workspaces, ordered group publication and ticketed
consumption; the last consume waits for wave retirement. Destroy joins
outstanding work, no retained caller pointers. Invalid duplicate/stale
ticket rejected. Fault prevents later admission; any earlier consumed
result is tentative until the codec completes, no rollback. Single
owner, no concurrent API/destroy. CPU provider only, Q208, no CUDA Event
or device residency. Fixed-size output buffer copies include
reconstruction; logical payload metrics do not measure actual memory
traffic. Worker affinity may share CPU0 with codec owner; one-core SMT
host is not a throughput qualification.

Actual opt-in reference adapter attaches to existing root and child
frontier, not synthetic requests. Single and two workers each process
2598 waves (878 root,1720 child),5631 groups,9758 AC candidates across
two real resized frames. Whole output and ledger exact, two workers
855 reordered waves, peak2 in flight; 570 groups consumed before whole
wave retirement (not proof of physical compute overlap). Shared source/
prediction logical ingress6578232 bytes vs10684984 for hypothetical
per-candidate operand duplication; result payload5322976 bytes.
Not a comparison against current GPU packed frontier, which already
shares operands. Actual timings6.256/6.513s on one physical core;
two workers slower, no speed claim. CPU-only bridge still materializes
recon and Python results, legacy inverse input expands per candidate,
root path still drains before RD. Next prioritize cross-block bounded
admission, asynchronous device provider/event ownership, compact
summary and selected recon handles; port native codec control rather
than growing Python hot-path adapters. No default promotion.

## Slice09: bounded cross-SB fixed-root preparation and score batching

Native score capacity is twelve groups / twenty-four AC candidates,
still one live wave and at most three workers. Existing ordinary wave
validation remains three groups/six AC. Explicit cross admission
validates up to four distinct aligned SB roots, same inter frame,
published reference epoch and QIndex, GLOBALMV root-NONE only, no
child or nonzero MV hypotheses. The reference adapter prepares source/
prediction and root AC inputs online from the current immutable planes
for four consecutive SBs; no previous capture or future entropy state.
All prepared numeric results are consumed under exact original request
identity, no partial cache hit or silent recompute. Contextual rows,
TX tree expansion and RD are recomputed in original causal order.
The cache is bounded to twelve prepared groups/results and is empty
at each window end. Native score pool copies actual inputs/results;
this is not GPU/device-resident storage or a memory-usage measurement.

Actual two-frame resized differential: 180/180 preparations consumed,
123/123 AC groups and 163/163 AC candidates consumed, 58 ordinary
root waves replaced by 15 cross batches, max observed groups11 vs3,
overall2598->2555 waves, all5631 groups/9758 candidates and logical
input/output payload bytes unchanged. Whole ledger/IVF/recon exact.
Two full differential attempts completed; final elapsed6.739/6.818s
on one physical core/two SMT, no speedup or controlled timing claim.
This is a limited initial online cross-SB frontier; all cross-batch
results are drained before original contextual evaluation, so no
continuous pipeline or physical overlap claim. It covers a small
fraction of all work; next extend to mandatory split-leaf and
coarse-child numeric hypotheses, remove duplicated exact operands
where proven, then event-backed device batching and selected-result
residency. Do not admit RD-dependent refinements speculatively.

## Slice10: physical wide fixed inter frontier (opt-in)

The separate `--wide-fixed` research path reuses the existing
adaptive_frontier kernel and packed offset ABI. It explicitly admits
up to32 groups/64 AC candidates across at most four consecutive SBs,
same inter frame/reference epoch/QIndex, fixed GLOBALMV root and
mandatory split leaves plus the always evaluated coarse TX shape.
The ordinary narrow operation/implementation bounds remain unchanged.
It does not precompute conditional refinements or nonzero motion
hypotheses. Root and child operands are prepared online from current
source and published reference. Original contextual RD and syntax
order is preserved; exact prepared inputs and request identities are
consumed, with all results retired at the four-SB window boundary.
Capacity checks use a separate wide layout and existing aggregate
device/scratch guard. This is a research adapter in Python; not a
native streaming runtime or general untrusted admission API.

Two actual native1080 four-frame encodes, uninstrumented and
CUDA-traced, use exact code1f024e8234333ab35a7c5fbee5ff88e2c9f39421,
original pinned algorithm/motion/cubin/coeff extension, same candidate
strategy and input as Slice54. Both dual decoder/ledger/IVF/recon
exact. 51030 preparations,36123 groups/63866 candidates all
consumed,19110 narrow waves replaced by1344 wide batches, observed
max63 AC grid, 384 windows, peak140 prepared/138 results. Overall
212365 AC unchanged,56867->39101 AC batches,56912->39146 launches.
Narrow scheduler report intentionally excludes wide direct dispatch;
its groups plus wide_groups equal frame admission total115090.
Device+scratch conservative bound98609552B vs98193848B; all retired.
H2D160921528B vs160642968B, D2H unchanged158059876B. Wide host
packing incurs extra headers and still returns every reconstruction.
No residency/transfer-volume benefit. Uninstrumented wall46.068s
vs historical42.983s, not paired; no speed claim/default promotion.

Physical trace confirms wider grid and fewer launch/copy calls;
kernel activity union2.544s vs prior3.681s, but activity fraction
5.88% vs8.30%, trace window45.761s vs46.748s. Only7456ns measured
kernel/copy intersection (incidental, not designed overlap).
All wide prefetch batches drain before contextual processing; native
control, continuous independent CPU preparation, multi-slot device
events/pinned async copies, data residency and selected reconstruction
handles remain the throughput-critical work. Do not expand speculative
work or tune instruction sets until these bottlenecks are addressed.

## Slice11: real asynchronous two-slot wide frontier

The explicit `--wide-fixed --async-wide` path uses two extra
device input/output pairs (530432B per slot) and equally sized
pinned host allocations. Each slot owns a nonblocking CUDA stream
and final completion event. A single context-owning host thread
queues async H2D, sentinel memset, existing exact kernel, async
D2H, then event. Submit does not wait. Third admission consumes
the oldest slot before reuse; each result is checked by the same
decoder and transaction identity as the synchronous path.
The mandatory producer dispatches full chunks while preparing
later chunks, rather than preparing the complete window first.
Two-slot combined scratch bound and all device allocations are
checked against the original aggregate cap. Narrow work and motion
do not run while wide slots are pending. Failure poisons the pool
and session; context drain precedes pinned release; uncertain
completion quarantines pinned allocations until isolated process
exit. No partial encoded artifact publication.

Host protocol tests include deferred transport with actual native
CPU inverse, backpressure, immutable operand storage, identity/
submit/wait failure, budget, pinned API order and cleanup faults.
Actual two-frame 640x384 host reference: 2100 preparations, 1661
groups/2769 AC consumed, 836 waves->61 wide batches; 61/61
completions, peak2,59 slot reuses,1456 preparation calls while
another batch remained outstanding. Remaining native CPU provider
6989 candidates; total9758 and exact ledger/IVF/recon. Deferred
emulator is not GPU execution, pinned memory or overlap evidence.

Physical V100: initial busy, later idle; actual uninstrumented
native1080p4 using exact source127c6248b858d992600ae807432f52b7c243f38a
and previous pinned binaries/input/strategy. 1344/1344 async wide
batches, peak2,1342 slot reuses,30672 preparations while outstanding,
same212365 AC,39146 launches, exact wide group counts and all
H2D/D2H bytes as Slice10. Full exact ledger/IVF/recon, fresh dual
decoder, no CPU AC fallback. Device+scratch bound99670416B,
extra device/pinned host1060864B each; both slot transactions retired.
Wall42.312283302s vs previous unpaired46.068065730s and historical
42.982996471s. This is actual async execution and a promising
unpaired timing observation, not controlled acceleration.
CUDA trace preflight later rejected competing GPU workload; no
new physical activity timeline. Outstanding counts do not prove
simultaneous device/host work. Async submit and wait/decode spans
reported separately; existing device wall_ms excludes them.
Window still drains before contextual RD, all reconstruction
payloads returned, no persistent frame-resident source/reference or
selected reconstruction handles. Next prioritize compact score
and selected reconstruction residency, native producer/control,
physical overlap/task correlation and paired acceptance.

## HW-R4 Slice01: native continuous admission, replica registry, key CDF

The new C++ `Continuous` is a single codec-owner, persistent CPU
worker runtime. Submit dynamically assigns monotonic tickets, with
computed/committed dependencies on earlier tickets and declared live
job byte/slot budgets. Capacity pressure returns false without moving
the job; owner commits the next completed ticket and can immediately
submit again. Drain is explicit, not an automatic per-window barrier.
Compute and commit faults poison admission, wait for running callbacks
before reporting failure; cancel poisons and drains active callbacks
without further commits. No rollback of already started commit. Owner
must keep operands/callback captures alive through successful drain
or cancel/destruction; no callback reentrancy or concurrent owner use.
This first implementation scans bounded slots and serializes commit
in ticket order; it is not yet a global multi-provider scheduler,
transfer dependency/event interface or physical memory accounting.

`Residency` is an owner-thread registry of session/epoch/object/version
and location, with registry/generation-qualified replica handles,
separate host/pinned/device byte caps, allocation token identity,
published producer event, bounded active readers and final retirement.
It rejects foreign/stale handles, duplicate replicas/tokens, wrong
budget, unpublished reads and retirement while readers exist.
The backend still owns actual allocation, data pointers and proof
of producer/consumer completion. Poison prevents further access;
physical DMA quarantine, transfer accounting and actual replica
creation/transfer scheduling remain to be integrated.

The existing native runtime real-video driver now additionally
runs continuous admission with two workers/four live jobs on the
same 24 fixed AV1 inverse/SSE hypotheses as the independent R3
reference. Backpressure20, peak running2, peak declared job bytes
37088, registered logical shared operand bytes49152, all 24
committed, registry empty. Exact49344B SHA256
2b6f7371150cf302be7b79eb80daf6cee4fc16718d7680217184240ca48284a6.
The driver still retains the original full fixture and duplicate
operand vectors and allocates the original candidate arena.
Registered bytes are not measured process memory or traffic
savings; the declared job budget does not cover all allocations.
No full native encode, physical core scaling or GPU overlap claim.

For N02, `gav1_key_profile` chooses immutable Q208 key coefficient
profiles from neighbor levels, DC signs and visible-row weights.
42 compiled profiles, fixed pinned CDF asset, no Python runtime
dependency for the selector or coefficient cost. Supported root
Y64/Y32, UV32/UV16 and intra split Y32 only. The external Python
reference test supplies actual neighborhood inputs, consumes native
costs in real key-frame RD and independently compares every
selected table and cost. 720 context cases,1140 actual selections,
3491 actual native costs,37623 coefficient symbols, exact tile,
reconstruction and ledger. The reference still controls candidate
generation, partition and frame writing; this is not a native
I-frame/session or dual-decoder qualification. Next N02 implement
native intra candidate generation and causal I-frame controller
using these primitives. Release7/7, UBSan7/7.

## HW-R4 Slice02: actual native key encoder and C ABI session

`gav1_key` encodes real one-frame 640x384 or 1920x1080 Q208
8-bit YUV420 DC intra, with normative partition 64/32,
uniform intra TX depth (Y64 or four causally predicted Y32),
chroma32/16, exact anchor/short/full/zero candidate strategy,
contextual rate/RD and deterministic tie order, trial-local
reconstruction and ordered SB commits. The native code owns
all frame control, no Python runtime, no precomputed frame output.
Reuse existing qualified scalar native intra_anchor and
inverse_native_on_cpu from the pinned local native algorithm .so;
the fixed Q208 quantization/basis and syntax tables are generated
offline from pinned reference sources, independent of video.
The backend currently loads that native library explicitly and
requires a single admitted logical CPU affinity (test CPU0);
future product builds should integrate the backend directly.
The actual CPU numerical path preserves inverse failure identity,
range checks, and exact coefficient/profile arithmetic.
The native code emits sequence, key header, tile OBU and packet,
and the diagnostic CLI emits actual IVF/reconstruction/selected
canonical ledger and candidate admission identities. Actual full
key-frame outputs pass independent scalar reference byte equality,
including trial costs, selected leaves/coeffs, every syntax/CDF
and arithmetic state, all candidate proposal identities in order,
and fresh pinned aomdec/dav1d decoding. Native1080p first packet
and visible recon also equal archived physical R3 Slice11 key.

The separate `libgav1_encoder.so` C ABI currently exposes
`gav1_key_session_*`: explicit gop=1, one key frame per session,
Q208 strategy1 and two geometries, synchronous submit, owned
packet transfer, flush/EOF, fail-closed errors. General GOP
configuration validation now permits gop1; this scoped session
rejects all I/P gop>=2. The C client verifies real packets,
invalid length, duplicate submit, no packet before submit,
ownership survives session destruction, flush/empty and failed
backend poison/no packet. No fabricated output or silent fallback.
Ordinary session disables complete diagnostic candidate/ledger
serialization and diagnostic visible-recon copy. It still uses
syntax rows and full internal reconstructed frame. Not yet a
persistent multi-frame Session, globally scheduled numeric tasks,
actual resident registry integration, CPU scaling, GPU or FFmpeg.

Final release diagnostic: small60 SB/3668 proposals/1570 AC/
6720 emitted symbols, native156ms vs reference3.258s; HD510 SB/
26644 proposals/10022 AC/46761 emitted symbols, native1.138s vs
reference22.730s. Same exact candidate order, full output/ledger,
C ABI actual packet at both resolutions. Single observations
with different diagnostic overhead and concurrent build activity,
not controlled throughput or product acceptance. UBSan actual
key/Session at both geometries also exact, plus CTest7/7 each.
N02 scoped complete; N03 native I/P/GOP/reference/session and
S01/D01 actual native integration next. B01 gates pending.

## HW-R4 Slice03: native fixed GLOBALMV I/P with actual continuous scheduling

The internal native `encode_global_p` consumes a current visible
frame and the previous complete visible reconstruction, pads both
with the existing native frame owner, and produces real P packet,
reconstruction and optional diagnostic ledgers. It is an explicit
fixed GLOBALMV intermediate, not the full strategy1 motion path.
No integer/half-pel NEWMV search, reference stack/NEWMV syntax,
multi-GOP public Session or filtering extension is claimed.
The diagnostic CLI chains a real native key to a real native P
frame, at 640x384 or 1920x1080 Q208, no Python execution.
Existing key Session continues to reject I/P; no new public
partial-strategy Session or silent change to the full strategy.

The native inter anchor uses the existing qualified scalar
library, exact unique residual table and nearest five-plus-zero
portfolio. Shared numeric preparation no longer reads CDF/context.
Immutable result carries DC/short/full/zero proposals, successful
reconstruction/SSE, status and numeric identity. The consumer
rebinds native immutable coefficient profiles (81 families incl
the 42 historical key profiles), real 16-pixel TX grid, split
syntax and contextual RD. Numeric reuse is scoped to root trial
and fixed prediction; mandatory coarse shapes are always admitted,
TX16 refinement of root64 is conditional on actual coarse errors,
and the exact prior coarse-error policy is retained. Contexts
and selected decisions are never reused as numeric results.

Actual P path uses four live SB jobs on one admitted CPU.
Producer prepares independent root+split leaf and mandatory coarse
TX work for each SB; raster owner consumes, binds contexts,
evaluates conditional refinements, commits exact state, and
releases actual source/reference frame read leases. Next SB
admission follows capacity/earliest commit, not window drain.
Every prepared numeric group is consumed; no speculative TX16
refinement. Source and reference backing are real native owned
padded frame allocations, registered once per P frame (two host
replicas); frame views remain immutable through job commit.
The registry does not allocate or resolve physical device memory
yet. Cache storage still owns vectors; source/reference cropped
copies, duplicate reconstruction copies and per-frame padding
remain. Per-job 512KiB declared capacity and checked numeric
vector payload are not whole-process memory accounting (map/
temporary/entropy/etc allocations separate). Failure cancels/
drains live callbacks before backing frames are released.
One persistent CPU worker per P frame and owner on the same
admitted logical CPU, not physical multicore/CPU-GPU overlap.

Actual native 640x384 I/P: 60 SB jobs, 4 live, 2100 mandatory
+828 conditional numeric groups,33 reuse,8394 proposals/4296
AC,749 P syntax symbols, registered737280B, peak numeric payload
110360B. Native1080p I/P:510 SB jobs,4 live,17010 mandatory
+6848 conditional numeric groups,96 reuse,68982 proposals/
34022 AC,6060 P symbols, registered6266880B, peak numeric
payload121376B. Both 2MiB declared live-job budget, all retired.
Exact serial/continuous/independent reference candidate identity
order, trial costs, selected coefficients, syntax/CDF/replay,
whole two-frame IVF/recon, fresh pinned dual decoder.
Single diagnostic 1080p I/P continuous3.764s vs native serial
2.972s vs Python reference64.744s; small0.571s/0.338s/8.063s.
Different overhead and concurrent host activity; no paired
performance claim. Single-CPU scheduling did not improve
observed wall. Keep serial comparator. Real multicore and
device providers/placement needed for throughput, not more
queues. Key exact frozen regression at both geometries, C ABI
packets unchanged; Release/UBSan7/7, UBSan actual I/P at both
geometries exact. No new GPU run or B01 gates. N03/S01/D01 partial.
