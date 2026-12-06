# G06-I aligned HD and bounded continuous implementation

Owner implementation-first rules in #1/#28. No separate admission or review issue.

Actual source e8d4a0c25fc7aaf3f6a2fef7daea2305b95ab379 / 550f4a04e4624ba751a746c3bc4d6515cc1173d7. Actual CPU job job_01M8YY3ND300Z8JJ42EXFND2C5 succeeded. Native library SHA256 2de2d79dae197ebce5925219c54641c6771243717032bcdca0e3f88a32cd78aa unchanged, motion library 258ab631ac36b64e615847c1cfde8d56e46ee24a1e0afbe9e1abfaa3040bdecd. Actual existing pinned decoder/CDF setup. Explicit 1920x1088 aligned geometry (not native 1080/cropped or render-size claim), AV1 Main8bit420 Level4.0 seq_level_idx8/tier0, 11/11 bits dimensions, one tile, 30x17 SB64=510 SB/1530 TXB. Fixed Q128, single LAST, GLOBALMV/NEWMV, sparse AC. Frame max4 at HD and new explicit max8 at 640x384; previous entry points/default limits unchanged. Preserve fixed frame/entropy and reference guards; HD symbol work cap510*878=447780, arithmetic upper bound ceil((15+13*447780)/8)=727645 bytes, actual packet50000B, group1600000bits, CPB12000000bits; decode rate77856768/display62668800, Annex A CR >=22/5 under resource availability schedule, Annex E decode duration2088960/77856768s, peak decoder pool<=10. 640x384 continuous group cap800000bits, actual packet12500B. All actual bytes checked before reference publication. Codec holds bounded input/output in memory, not arbitrary-length streaming. Compact selected-block ledger only after entropy replay. Internally owned ordered raster prefix uses validated accessed neighbors instead of revalidating all prior blocks per SB; default exhaustive stack validation retained. Coefficient scan membership frozenset (unchanged domain).

Actual test fixture generated from independent deterministic smooth translated source (not decoder-derived); no performance population claim.
- HD 1920x1088 I/P, two frames, 279 NEWMV, 25 joint0, 15346 bytes, encode wall 40846.190ms on single CPU core aliyun-sg; IVF SHA256 031b82cd7bf20bf4366f2ff662ce4dd72247ef67b28c2d56afdc660be5e6a302, recon 78e44c1dcb6f2d52c8ae095a0b8fd126b3d603c2f77bc6d038ed18c0e7677607; peak buffer122320bits pool2. Raw report SHA256 bbd6d221ac33d1fe0264afa6cb4a2f417cb5cac4a5ee63708a9afb14d4ab3f7e.
- Continuous 640x384 I/P/P/P/I/P/P/P, 8 frames, 210 NEWMV, 41 joint0, 5270 bytes, wall23047.665ms; IVF 36dc84898badadae0817a57d7e62116ab79dcf65355fd3514e933906c4fbb3bd recon f507c26337cc3106371c582e43984dc52d95e2f5c0381f755e957a85c13c87cf; peak buffer41136bits pool4. Raw report dce30233fcd9a11368b11bb919ad576e0532feba2eb38e0cbe257f3282715170.
Both streams actual parser verifies emitted coefficients, MV, references, level/timing; uses same native inverse and shared stack model as encoder, not independent oracle. Both pinned libaom and dav1d reconstructed bytes match exact. Actual IVF and original JSON archived in results/hd and results/continuous commit 1e14dd5dce8a502f047359b42150dac33b0934e3 tree dc87ad210eefbb548000d1270f564da2719bee91.
Targeted regression job job_01M8YY7MRY00WD9JVZ2376JCY0 PASS: previous 192x256 motion IVF/recon exact hashes 72688a760077bb98e28e0101b1ecd0b0e8b99bb62934b1f8a524e78a115305df / 6c829d40c92f419c7fd0fcf0d67795ecaf6812461bf30ca8b71d957a5dac8a39; 582 full-vs-ordered-local stack comparisons across three geometries exact. Existing H03 contract test passed before actual jobs. No GPU launch or repeat old performance matrices.

Run after preparing pinned CDF and compiling native libraries as prior:
```
OMP_PROC_BIND=true OMP_PLACES=cores OMP_NUM_THREADS=1 taskset -c 0 python3 research/g06i/test_aligned.py --native /path/native.so --motion /path/motion.so --bin-dir /path/pinned-decoders --out-dir /path/fresh --case hd
# --case continuous for 640x384 8-frame sequence
```

Next direct implementation: native 1920x1080 bottom partial SB partition/transform and prediction (do not fake crop by render-size signaling); extend actual resident GPU motion provider to aligned HD, bounded resource checks and same-host real codec parity; consolidate frequent native residual analysis and reduce Python descriptor/pixel transfers. Actual GPU motion search at 640x384 is already working, but does not currently accelerate full encode. D02 representative real corpus and arbitrary-length streaming still open. No production throughput or quality claim, no main merge.
### Native deblock execution

With a nonzero `--deblock-level`, encoding uses the C++ NativeCPU
`deblock420` ABI on the visible YUV420 frame, then pads the filtered
reference only when necessary (1920x1080). The developer arithmetic parser
continues to use the Python scalar implementation. Zero level preserves the
previous unfiltered path. No new AV1 syntax or filter tools are introduced;
split maps and supported geometry remain unchanged. The ABI validates the
frame length, geometry, split map and filter parameters before writing.
Native builds must use the current `analysis.cpp`.

Focused parity tests, after generating the pinned CDF tables and building
the native shared library as described above:

    GPU_AV1_NATIVE_LIB=/path/native.so taskset -c 0 python3 research/g06i/test_native_deblock_units.py

The tests exercise exact scalar/native parity, signed narrow and wide
arithmetic, fixed/mixed partitions, luma-only filtering, aligned HD,
visible 1080 and invalid ABI inputs. The existing deblock smoke checks
actual decoder parity; this does not establish end-to-end performance
or physical GPU filter execution.

### Mixed-size half-pel motion

On aligned CPU profiles, combine `--adaptive-inter --partition-motion --half-pel`
in encode_cli.py or stream_cli.py. The 64/32 square partition trial uses a
native even-integer search seed, two bounded local refinement steps (one
pixel, then half pixel) around that seed and zero, and keeps zero, coarse
and refined distinct candidates through actual residual RD selection.
Motion syntax retains the same single-LAST spatial stack and RefMvIdx=0,
with half-pel differential components. Luma 64/32 and chroma 32/16 use
the same separable EIGHTTAP arithmetic; the developer parser uses scalar
prediction. Integer mode and existing fixed-block half-pel mode remain
unchanged. GPU mixed partition, visible 1080 partial-edge mixed
partition and quarter/eighth-pel are not supported by this path.

    taskset -c 0 python3 research/g06i/test_partition_half_units.py --native /path/native.so
    taskset -c 0 python3 research/g06i/test_partition_motion.py --half-pel --deblock --out /path/fresh --bin-dir /path/pinned-decoders

The second command requires the pinned CDF generation and CPU environment
described above. The synthetic I/P fixture tests actual fractional child
selection, filtered reference chaining and both external decoders; it
does not establish general RD or throughput gains.

### Independent inter luma TX selection (CPU)

Use `--adaptive-inter --tx-select` on aligned CPU geometries, optionally
with `--partition-motion --half-pel`. The inter header signals TX_MODE_SELECT.
A 64x64 prediction leaf evaluates TX64 against four TX32 luma transforms
(with sequential per-subblock residual RD, a shared chroma pair, and full
tree syntax cost); a 32x32 prediction leaf retains TX32. Skipped inter
leaves imply the maximum transform and emit no split syntax.
The committed cell map records individual luma coefficient and transform
size contexts, while prediction partition and MV stack remain separate.
Key frames retain TX_MODE_LARGEST. This is a restricted inter subset:
no TX16 luma split, mixed-depth trees, independent intra TX, GPU
implementation or native1080 partial edges. The deblock combination now
supports independent luma TX32 boundaries, with chroma unchanged.

    taskset -c 0 python3 research/g06i/test_tx_select.py --native /path/native.so
    taskset -c 0 python3 research/g06i/test_tx_select.py --out /path/fresh --bin-dir /path/pinned-decoders

The pinned synthetic DC quadrant fixture selects 40 independent luma
splits and decodes exactly in both standard decoders. Separate textured
half-pel smoke exercises the combined feature flags but selects no
independent split in that fixture. No real-video quality or speed claim.

### Transform-aware native deblock

The optional TX-only split map is distinct from the prediction split map.
The new native deblock420_tx ABI accepts per-SB flags 0=full, 1=prediction
split, 2=luma-only transform split. The existing deblock420 ABI continues
to accept only 0/1. Flags are validated before mutation; the Python
reference reconstructs the separate luma/chroma edge maps from wire syntax.
For the current >=16 transform-size domain, the filter length is unchanged.
A three-frame I/P/P fixture verifies active TX-only filtering and exact
filtered LAST consumption before the next frame's own deblocking.

    taskset -c 0 python3 research/g06i/test_tx_select.py --deblock --out /path/fresh --bin-dir /path/pinned-decoders

This is not yet a general smaller/mixed-depth transform edge implementation.

### Independent two-level inter luma TX trees

Use `--adaptive-inter --tx16` on aligned CPU geometries, optionally with deblock enabled.
This is an opt-in extension of TX_MODE_SELECT; `--tx-select` preserves
the earlier TX64/TX32 behavior. Prediction and motion use the existing
32-pixel cells; the new transform-size and coefficient context grid uses
16-pixel cells. The tree supports TX64, TX32 and TX16, including mixed
depth. For a 64 prediction leaf the bounded RD portfolio considers the
unsplit root, four TX32, all TX16 and each of four single-quadrant
refinements; for a 32 prediction leaf it compares TX32 with four TX16.
Each candidate is scored with actual tree signaling and sequential
coefficient contexts. DCT_DCT only, sparse coefficient prefix retained.
The native inverse and projection for TX16 are reused.
No exhaustive split-mask search, no independent intra TX, no TX8,
no physical GPU qualification.

    taskset -c 0 python3 research/g06i/test_tx16.py --native /path/native.so
    taskset -c 0 python3 research/g06i/test_tx16.py --out /path/fresh --bin-dir /path/pinned-decoders

The synthetic 640x384 fixture actually selects 400 TX16 leaves and 20
mixed-depth trees, with exact reconstruction in both pinned decoders.

### Mixed-depth transform-aware native deblock

The new deblock420_grid ABI consumes one luma transform size (16/32/64)
per 16-pixel cell, plus the existing prediction split map for chroma.
It validates a complete aligned dyadic cover and disallows TX64 across
split prediction boundaries before mutation, even for level zero.
The C++ filter visits actual transform boundaries; the Python reference
assigns transform identities independently. The previous two native
deblock ABIs remain available. All admitted transform sizes are at
least 16, so existing filter lengths apply. Native1080 adaptive
partial edges and smaller transform sizes are not admitted.

    taskset -c 0 python3 research/g06i/test_tx16.py --deblock --out /path/fresh --bin-dir /path/pinned-decoders

The three-frame synthetic fixture verifies the selected grid against
parsed syntax, active filtering, filtered LAST consumption, and exact
reconstruction by both pinned standard decoders.

### CDEF (aligned adaptive CPU)

Use `--adaptive-partition --adaptive-inter --cdef 5 12 2 9 2`.
Parameters are damping, Y primary/secondary, UV primary/secondary;
secondary strengths are 0,1,2,4. A single strength set is signalled
(cdef_bits=0), no tile index bits. Native CDEF reads immutable
post-deblock pixels, derives 8x8 luma direction/variance and applies
luma/chroma constrained filtering only to non-skipped prediction cells.
The parser independently applies the scalar implementation. Reference
publication follows CDEF, including all-skipped frames. Supports aligned
adaptive key/inter CPU only; no native1080 partial edges, multi-set
CDEF indices, GPU or quality/speed claims.

    taskset -c 0 python3 research/g06i/test_cdef.py --native /path/native.so
    taskset -c 0 python3 research/g06i/test_cdef.py --out /path/fresh --bin-dir /path/pinned-decoders

#### Frame-level CDEF strength selection

Use `--cdef-auto` (mutually exclusive with fixed `--cdef`). Each frame
compares a bounded five-entry strength portfolio including zero strength,
using actual YUV reconstruction SSE against the source after deblocking.
All options use the same 16 header bits and no per-SB index bits.
The selected strength is written to that frame's header; ties prefer the
earlier (weaker) candidate. Exact reconstruction and all-skipped frames
terminate at zero strength. The parser reads the selected header strength
and filters independently; the stream path validates actual GOP headers.
This is not multi-set per-SB CDEF, temporal joint optimization, or a
real-video performance claim.

    taskset -c 0 python3 research/g06i/test_cdef_auto.py --native /path/native.so
    taskset -c 0 python3 research/g06i/test_cdef_auto.py --out /path/fresh --bin-dir /path/pinned-decoders

### Restricted Wiener loop restoration

Use `--adaptive-partition --adaptive-inter --wiener 8`, optionally with
TX16, deblock and fixed or auto CDEF. The aligned CPU profile enables
luma Wiener, 64x64 restoration units, and no chroma restoration. Each
unit signals the Wiener choice and reference-subexponential coefficients.
The horizontal symmetric kernel is [0,0,t,128-2t,t,0,0], t=1..46;
the vertical kernel is identity. The 8-bit two-pass normative rounding
is retained. This restriction avoids vertical stripe-boundary dependence;
full separable Wiener, pre-CDEF stripe rows, SGRPROJ, chroma restoration,
and per-unit RD selection are not yet supported.
Native and scalar operate on immutable post-CDEF pixels and the result
is published as LAST, including on skip frames.

    taskset -c 0 python3 research/g06i/test_restoration.py --native /path/native.so
    taskset -c 0 python3 research/g06i/test_restoration.py --out /path/fresh --bin-dir /path/pinned-decoders

The three-frame 640x384 fixture changes luma in every frame, matches both
standard decoders, and verifies restored LAST consumption.

#### Full separable luma Wiener

Use `--wiener-2d 2 -6 12 3 -7 15` instead of `--wiener 8`.
The six coefficients are V0,V1,V2,H0,H1,H2; each triple uses the
normative ranges [-5,10],[-23,8],[-17,46]. The center tap is derived
as 128 minus twice the triple sum. Both passes use AV1 rounding
and clipping. The first stripe has 56 rows, subsequent stripes
64 rows (last stripe clipped). Internal stripe context uses two
deblocked rows extended to three; outer frame extension uses
post-CDEF pixels. Native intermediate storage is one stripe plus
six context rows. The original horizontal-only API and ABI remain.

All luma restoration units still use the same fixed kernel.
Chroma restoration, per-unit selection, SGRPROJ, partial-edge
1080p and GPU execution remain outside this profile.

    taskset -c 0 python3 research/g06i/test_restoration.py --full --out /path/fresh --bin-dir /path/pinned-decoders

The full fixture verifies actual nonidentity vertical/horizontal
filtering with differing pre/post-CDEF inputs, restored LAST,
dual standard decoders and one closed-GOP file-stream equivalence.

#### Per-unit Wiener RD selection

Use `--wiener-auto` (mutually exclusive with fixed Wiener options).
The luma restoration unit evaluates NONE and three fixed coefficient
candidates using actual filtered SSE plus lambda times the static-CDF
rate estimate for the actual reference-subexponential syntax. The
reference is advanced only for a selected Wiener unit. Selection is
greedy in normative unit coding order. Horizontal/vertical filter
inputs remain immutable, and all candidates reuse the Native filter.
Unit output regions account for the eight-row vertical offset and
the final extended unit. The encoder defers entropy output until
after deblock/CDEF/restoration selection; prediction and residual
coding run only once. The parser consumes the actual unit coefficients,
not the encoder's decision ledger.

    taskset -c 0 python3 research/g06i/test_restoration_auto.py --native /path/native.so
    taskset -c 0 python3 research/g06i/test_restoration_auto.py --out /path/fresh --bin-dir /path/pinned-decoders

The two-frame 640x384 fixture selects both NONE and seven-tap Wiener;
both standard decoders match and the restored LAST is verified.
This is a bounded luma-only portfolio, not exhaustive coefficient
optimization, temporal optimization, chroma restoration or SGRPROJ.

#### Fixed three-plane Wiener

Use `--wiener-yuv 2 -6 12 3 -7 15 0 -4 12 0 -3 10 0 -2 8 0 -6 15`.
The 18 values are Y, U, V six-coefficient groups in vertical then
horizontal order. Chroma outer taps are necessarily zero. With
YUV420, 64x64 luma units correspond to 32x32 chroma units; each plane
has independent reference coefficients. The shared Native plane
kernel uses 56/64-row luma stripes and 28/32-row chroma stripes with
the normative pre-CDEF internal boundary rows. The original luma
ABIs and auto profile remain unchanged. Invalid coefficient groups
are rejected before any destination mutation.

    taskset -c 0 python3 research/g06i/test_restoration.py --yuv --out /path/fresh --bin-dir /path/pinned-decoders

The 640x384 three-frame fixture verifies actual filtering on all three
planes, exact pinned decoder reconstructions, restored LAST and
closed-GOP file-stream equivalence. Per-unit chroma RD selection,
SGRPROJ, GPU execution and partial-edge native1080 are not admitted.

#### Radius-one SGRPROJ

Use `--sgr 10 32` in the aligned adaptive CPU profile, mutually
exclusive with Wiener options. The parameter set is 10..13 and the
second projection coefficient is -32..95. The first radius is disabled.
Every luma restoration unit signals SGRPROJ with the same fixed
parameter set and reference-subexponential projection coefficient.
The native and scalar implementations derive local A/B statistics,
apply normative weighted smoothing and projection, and reuse immutable
post-CDEF input with pre-CDEF internal stripe context. Chroma is copied.
The existing Wiener profiles are unchanged.

    taskset -c 0 python3 research/g06i/test_restoration.py --sgr --out /path/fresh --bin-dir /path/pinned-decoders

The three-frame 640x384 fixture validates active restoration, exact
standard decoder pixels, restored LAST and one closed-GOP stream API.
Radius-two and dual-radius parameter sets, chroma SGR, per-unit SGR RD
and switchable Wiener/SGR remain outside this profile.

#### Full luma SGRPROJ

Use `--sgr-full 0 -24 32` for dual-radius or
`--sgr-full 14 -32 95` for radius two only. All 16 normative
parameter sets are admitted: 0..9 use both branches, 10..13 use
radius one, 14..15 use radius two. Projection syntax coefficients
are xqd0=-96..31 and xqd1=-32..95; inactive xqd0 is zero and
inactive xqd1 is 95. The per-tile initial projection references
are (-32,31); only active coefficients have literal syntax.
The radius-two A/B statistics are computed on alternate rows;
even/odd output rows use the respective normative weighted sum.
Both branches use the same immutable stripe context and project
into one output. The old `--sgr SET XQD` and native radius-one ABI
remain available.

    taskset -c 0 python3 research/g06i/test_restoration.py --sgr-full 0 -24 32 --out /path/fresh --bin-dir /path/pinned-decoders
    taskset -c 0 python3 research/g06i/test_restoration.py --sgr-full 14 -32 95 --out /path/fresh2 --bin-dir /path/pinned-decoders

All 16 sets are covered by native/scalar tests; actual 640x384
three-frame dual-decoder and stream checks cover sets 0 and 14
in addition to the prior set 10. Fixed luma parameters only.
Switchable RD, chroma SGR and GPU execution remain unimplemented.

#### Switchable restoration RD

Use `--restoration-auto` for luma restoration with normative
RESTORE_SWITCHABLE frame type and per-unit NONE/WIENER/SGRPROJ
ternary syntax. The seven-entry bounded portfolio contains NONE,
three Wiener kernels, radius-one, radius-two and dual-radius SGR.
The existing causal RD selector estimates syntax cost from the
actual static CDF and reference-differential coefficients; Wiener
and SGR reference states are independent and only the selected
family is advanced. Reuses immutable native filter outputs,
stripe context, deferred entropy and independent parser composition.
The old `--wiener-auto` remains a separate profile.

    taskset -c 0 python3 research/g06i/test_restoration_auto.py --switchable --out /path/fresh --bin-dir /path/pinned-decoders
    taskset -c 0 python3 research/g06i/test_restoration_auto.py --switchable --test-lambda 1 --out /path/fresh2 --bin-dir /path/pinned-decoders

The default Q160 two-frame fixture selects 119 NONE and one Wiener
unit; a controlled low-lambda fixture selects 26 NONE, 38 Wiener
and 56 SGR units without injecting decisions. Both streams match
both standard decoders and the file-stream API. The low lambda is
test-only, not a new production default or real-video performance
result. The bounded portfolio is luma-only; chroma RD, exhaustive
coefficient optimization, standalone CLI and GPU remain unqualified.

#### Independent intra TX depth

Use `--adaptive-partition --intra-tx`. Luma intra 64x64 prediction
blocks compare TX64 and a uniform four-TX32 split; 32x32 prediction
blocks retain TX32. Intra TX depth uses the normative neighbor
context and three-symbol CDF (admitted depths 0 and 1 for 64).
Each TX32 DC predictor uses reconstructed preceding transform
samples, and coefficient contexts advance within the block.
Chroma retains the normative maximum plane transform size.
The original inter TX_SELECT and TX16 modes remain independent.
The committed transform map drives luma deblocking and is independently
recovered by the parser. The all-zero split candidate is excluded
from the encoder's admitted portfolio; skip defaults to root size.

    taskset -c 0 python3 research/g06i/test_intra_tx.py --native /path/native.so
    taskset -c 0 python3 research/g06i/test_intra_tx.py --out /path/fresh --bin-dir /path/pinned-decoders
    taskset -c 0 python3 research/g06i/test_intra_tx.py --combined --out /path/fresh2 --bin-dir /path/pinned-decoders

The 640x384 two-frame fixture selects 40 independent TX32 splits.
The combined profile tests inter TX16 signaling, CDEF, deferred
switchable restoration, restored reference and closed-GOP stream.
Intra TX16, directional intra combined with adaptive partition,
standalone CLI execution and physical GPU are outside the profile.

#### Adaptive CUDA AC inverse backend

Use `--gpu --gpu-adaptive --adaptive-partition --adaptive-inter`
for the experimental hybrid adaptive path, mutually exclusive with
the fixed-SB `--gpu-residual` batch mode. The existing ordered CPU
scheduler owns prediction, coefficient projection, DC anchors, RD,
entropy and in-loop filters. AC candidates use the resident
`inverse_blocks` CUDA kernel with the accepted inverse ABI, mixed
16/32/64 sizes, a two-candidate bounded reusable buffer, per-call
tickets, explicit synchronization and strict result validation.
The context is closed before successful publication; failures do
not silently fall back to CPU AC. The existing SM70 source is
unchanged. Both bounded and stream entrypoints accept the profile.

    taskset -c 0 python3 research/g06i/test_adaptive_gpu.py --native /path/native.so
    taskset -c 0 python3 research/g06i/test_adaptive_gpu.py --native /path/native.so --motion /path/motion.so --out /path/fresh --bin-dir /path/pinned-decoders

The host test uses an explicitly injected CPU-emulated Driver, not
physical CUDA. Its actual 640x384 Q160 two-frame encode matches the
CPU-only decision ledger, IVF, reconstructed pixels and both pinned
decoders. Dispatch counts cover all three transform sizes; the
reported fake scratch bound is not a physical GPU resource estimate.
The full inverse ABI currently transfers about 562 MB across 5583
launches for this fixture. This proves scheduling and transport
correctness only, not speed. Prioritize compact candidate transport,
device-side scoring and dependency-safe batching before V100S
throughput claims. Adaptive motion, projection and filtering remain
CPU; standalone GPU CLI, GPU stream execution, native1080 partial
edges and physical device qualification remain open.

##### Physical V100 correctness and same-host timing

The exact hybrid backend at 6509ac6 was executed on a Tesla
V100-SXM2-16GB (driver 580.196.07, NVRTC 12.4) in a dedicated
2 GiB no-swap scope, pinned CPU0. The physical check uses the
same Q160 640x384 two-frame fixture as the emulated check and
matches the prior dual-decoded IVF and reconstruction SHA-256.
The mixed-size probe covers TX16/32/64 and DC. The actual encoder
dispatches 9799 AC candidates over 5583 launches, with no CPU
AC candidate fallback. The context is destroyed successfully.
The subsequent same-host CPU encode and physical closed-GOP
file-stream API reproduce the same bytes.

Reproduction (in the existing V100 NVRTC 12.4 environment, from
research/g06i, with a fresh output directory):

    systemd-run --user --scope -p MemoryMax=2G -p MemorySwapMax=0 -- taskset -c 0 python3 physical_adaptive_check.py /path/fresh
    systemd-run --user --scope -p MemoryMax=2G -p MemorySwapMax=0 -- taskset -c 0 python3 physical_adaptive_stream_check.py /path/fresh

Set OMP_NUM_THREADS=1, OMP_PROC_BIND=true, OMP_PLACES=cores and
LD_LIBRARY_PATH to the existing NVRTC 12.4 library directory.
These scripts target the archived 6509ac6 fixture; source and CDF
identity are recorded in the evidence. No fresh decoder run is
claimed because the exact stream already has pinned dual-decoder
evidence. Actual timings: CPU 7.894s, hybrid 8.787s, file stream
8.780s. This one pair is not a production benchmark; the hybrid
is slower, so compact transport, device-side SSE and dependency-
safe batching are the priority. The standalone CLI and broader
real-video/native1080 qualification remain open.

##### Compact AC scoring (adaptive path)

Adaptive candidate groups now send one shared source and prediction
byte plane, plus sixteen signed sparse coefficients per candidate.
The CUDA `adaptive_score` kernel reuses normative inverse DCT
arithmetic and returns a ticket, arithmetic status, exact pixel SSE
and byte reconstruction, with no dequant/residual matrices transferred.
Legacy full inverse descriptors remain available for diagnostic use.
The ordered CPU scheduler, candidate set, syntax and RD tie-breaking
are unchanged. Launch count is unchanged: this optimization addresses
transport and host marshaling, not dependency-safe batching.

    taskset -c 0 python3 test_adaptive_gpu.py --native /path/native.so
    systemd-run --user --scope -p MemoryMax=2G -p MemorySwapMax=0 -- taskset -c 0 python3 physical_adaptive_compact_check.py /path/fresh

The 640x384 Q160 I/P fixture, on the same V100 host as the prior
validation, retains all 9799 AC candidates and 5583 launches.
Cumulative transport falls from 562109836 bytes
to 12871820 bytes; fresh physical reconstruction and both standard
decoders are byte exact. Two optimized encode runs are 6.066 and
6.046 seconds versus one same-host CPU run of 9.001 seconds and
the historical full-ABI GPU run of 8.787 seconds. These are bounded
single-sample observations, not a throughput or real-video claim.
The full inverse diagnostic buffers remain allocated; no claim of
lower allocation or launch count. Next: dependency-safe batching
and reducing CPU-side projection/entropy/scheduling costs.

##### Profile-guided host hot-path optimization

On the physical V100 compact AC fixture, cProfile identified repeated
strict coefficient validation, Python DC pixel clipping and ctypes
integer pixel arrays as the principal avoidable host costs. Coefficient
validation now uses C-level type mapping and zero counts, preserving
exact-int type, shape, coefficient caps and sparse-prefix rejection.
The DC reconstruction uses a bounded immutable byte translation table;
adaptive SSE reuses the native byte-domain API and the anchor score.
Integer sum difference replaces per-pixel subtraction for the same
inter DC mean. The candidate set, RD comparison and syntax are unchanged.

Baseline profiling at 760049b: 15.554s instrumented, 6.039s cumulative
validation. Optimized profiling: 6.960s instrumented, 0.709s validation.
Uninstrumented same-host optimized CPU 4.969s, GPU 3.899s and 3.846s.
Historical compact GPU mean 6.056s; no claim of a contemporaneous A/B
baseline. Both physical runs match the archived stream and CPU ledger,
and fresh libaom/dav1d output matches physical reconstruction.
The unchanged 9799 AC candidates / 5583 launches / 12871820 bytes
show this improvement is host-side, not a CUDA launch optimization.

Reproduce with the recorded NVRTC 12.4 environment, CPU0 affinity
and dedicated 2GiB no-swap scope. Run `profile_adaptive.py` on the
baseline source (760049b, copy the harness without runtime changes)
and `compare_hotpath.py` on the optimized source in the same workspace
with the unchanged compiled CUDA/native artifacts under profile/build.
The latter writes optimized-confirm. It retries the existing strict
GPU idle check for residual sampling only; it does not override
active-process or memory admission. Use fresh output directories.

Next optimize measured remaining projection, inter scoring, symbol
construction and driver dispatch; preserve decision parity before
dependency-safe batching. The synthetic two-frame fixture is not a
real-video throughput benchmark.

##### Fused adaptive anchor

The native adaptive_anchor interface fuses DC selection, reconstruction,
exact SSE and sequential AC projection for 16/32/64 intra and inter
blocks. Intra uses the established exhaustive DC selector and inter
reuses the existing byte-domain inter_anchor, now including TX16.
The original candidate APIs remain for diagnostic and compatibility
use. Fused GPU sessions preserve DC/projection accounting, fail closed
and send exactly the same AC candidates to CUDA.

Run test_adaptive_hotpath.py against the rebuilt native library for
180 deterministic intra/inter comparisons at Q128/Q160/Q240.
For physical A/B, run physical_fused_anchor_check.py in the existing
NVRTC 12.4 environment, CPU0 affinity and 2 GiB no-swap scope, with
a fresh output directory. It alternates old and fused GPU paths on
one native library and cubin, disabling only fused dispatch for the
old path. CPU old/fused: 5.142/3.990 s. GPU old/fused means:
3.950/2.723 s (two runs each, ABBA order). All decisions, IVF,
reconstructed pixels and 9799 AC/5583 launch counts are identical.
Fresh pinned libaom/dav1d output is exact. Instrumented fused
profile is 5.112s; driver calls and entropy symbol construction
are now the largest self-time hotspots. No change in CUDA source,
transport or launch counts, and no real-video throughput claim.

##### Symbol hot path and prepared serial Driver transaction

The exact symbol metadata is preserved, but success-path string
formatting, redundant skip-context lookup, dense EOB detection and
repeated BR context calculations are avoided. Static CDF rate
lookup uses the same double values and Python sum semantics.
Invalid rate widths are rejected. A 400-case deterministic old/new
symbol comparison covers five transform/plane profiles.

The experimental prepared compact Driver transaction caches the
fixed one/two-candidate launch arguments and scratch attributes,
retains ownership/cap checks and the output sentinel, and orders
H2D, memset, launch and blocking D2H on the legacy default stream.
It avoids per-dispatch attribute queries and explicit event record/
synchronize. The physical CUDA event-based path remains the default
until V100 qualification. Enable only for validation with
`GPU_AV1_EXPERIMENTAL_SERIAL=1`; failure is not silently converted
to a different dispatch path. The full inverse diagnostic API is
unchanged. Launch count and transferred bytes are unchanged.

Reproduce the host symbol parity and microbenchmark with the old
source alongside the generated pinned CDF table:

    git show 1fc7ada5a9b76bfd097b16be5e5949652ad5bc3b:research/g06f/f01/ac_wire.py > research/g06f/f01/old_ac_wire_temp.py
    taskset -c 0 python3 research/g06i/test_symbol_driver.py --native /path/native.so --old-ac research/g06f/f01/old_ac_wire_temp.py
    taskset -c 0 python3 research/g06i/bench_symbol_hotpath.py --old-ac research/g06f/f01/old_ac_wire_temp.py --out /path/micro.json

Use host_symbol_driver_check.py for a full CPU or emulated-serial
fixture. The host CPU ABBA runs have competing jobs and therefore
are parity evidence, not reliable end-to-end timing comparisons.
The isolated-process-time symbol microbenchmark (6000 transforms
per run, two runs per arm) measured 2.457s old / 1.488s new.
The CPU-emulated serial path completes all 5583 transactions,
9799 candidates, exact ledger/IVF/reconstruction, fresh pinned
aomdec/dav1d parity. This is not physical CUDA performance evidence.

The V100 admission check rejected active MT-Pruning training
(13333 MiB, 22% utilization), so no device execution was attempted
for this delta. Physical A/B reproduction: copy
physical_symbol_driver_check.py into the baseline 1fc7ada and new
source trees, with generated pinned CDF in both. In the existing
NVRTC 12.4 environment and 2GiB no-swap CPU0 scope, run the script
against a shared fresh root in order old1 --build, new1, new2, old2;
use old-profile --profile and new-profile --profile for hotspots.
The new labels enable the experimental serial path. Compare ledger,
IVF and reconstruction SHA-256 across arms; require all new compact
batches use the prepared transaction and no active competing GPU
process. Do not claim a launch-count reduction or actual speedup
until the physical comparison succeeds.

### HW-R1 hardware-aware compute architecture

See docs/design/hardware-aware/DESIGN.md and TASK_DAG.json.
Slice 01 implements an actual CPU byte SSE operation with a small
extensible registry of exact variants and native runtime AVX2/OS
capability detection. Reference remains default. Opt in with
GPU_AV1_HW_MODE=auto (eligible exact ISA candidate, not a tuned
cost policy) or GPU_AV1_HW_MODE=avx2 (require AVX2).
No silent fallback after a selected implementation fails.
GPU_AV1_PROFILE_STAGES=1 enables CPU SSE call timing and compact
event-path host stages plus device event interval. The device
interval overlaps host submission/wait; do not add it to host
stages. Stage measurement and experimental serial mode are
mutually exclusive. No physical timing delta yet.

    taskset -c 0 python3 research/g06i/test_hwcompute.py --native /path/native.so
    GPU_AV1_PROFILE_STAGES=1 taskset -c 0 python3 research/g06i/test_hwcompute.py --native /path/native.so --motion /path/motion.so --out /path/fresh --bin-dir /path/pinned-decoders
    g++ -std=c++17 -O3 research/g06i/bench_hw_sse.cpp -L/path/build -Wl,-rpath,/path/build -l:native.so -o /path/bench_hw_sse
    taskset -c 0 /path/bench_hw_sse

Actual AVX2 instructions and exact integer SSE are verified on
the temporary build host. 159 direct pixel cases and full adaptive
640x384 I/P CPU parity; 11922 SSE calls per path, identical ledger,
IVF and pixels; fresh pinned libaom/dav1d exact. Native-only
process-time microbenchmark measures the local operation, not
whole-encoder acceleration. Full wall time has competing jobs.
Host-emulated GPU event protocol exercises 5583 transactions;
emulated event durations are explicitly synthetic. No physical
GPU access. Registry, scheduler and full hardware topology remain
partial; subsequent slices implement real dependency-safe batches.

#### HW-R1 slice 02: bounded root-plane candidate frontier

GPU_AV1_EXPERIMENTAL_FRONTIER=1 enables the experimental independent
root-plane frontier for the adaptive GPU path. Default is unchanged.
Each immutable request includes frame/leaf/plane/ordinal/quantizer and
exact source/prediction/coefficient snapshots. The caller only forms
a frontier inside a single leaf trial and one motion hypothesis.
The three root plane candidate preparations do not mutate codec
contexts or reference samples. AC score results are regrouped by
validated global tickets; original causal scoring/commit and dependent
child transforms remain ordered. No cross-leaf speculation.
The new adaptive_frontier entry shares the existing integer
score_group math, packs one source/prediction per group and a bounded
offset table, supports at most three groups/six candidates and
reuses preallocated buffers. Single group retains the original compact
transaction. Prepared serial mode is mutually exclusive.

    taskset -c 0 python3 research/g06i/test_candidate_frontier.py --native /path/native.so
    taskset -c 0 python3 research/g06i/test_candidate_frontier.py --native /path/native.so --motion /path/motion.so --out /path/fresh --bin-dir /path/pinned-decoders --timing

On the full 640x384 Q160 I/P fixture, emulated Driver requests fall
5583 -> 4603 (980 saved, 17.55%), 554 merged batches, 1534 groups,
2564 AC candidates in merged batches, all 9799 AC candidates retained.
Transfer increases 41024 bytes from table metadata; allocation
unchanged at 114728 bytes. Both normal and measured emulation runs
match CPU ledger/IVF/reconstruction and fresh pinned dual decoders.
Emulated timings and scratch are not physical GPU performance data;
the emulated end-to-end timing did not improve. Stage timing works
with frontier and original event path. A real device interval overlaps
host API timing; do not add it to the host sum.

Physical qualification on idle V100: existing NVRTC 12.4 library
environment, OMP_NUM_THREADS=1 OMP_PROC_BIND=true OMP_PLACES=cores,
generated pinned CDF, fresh output:
    systemd-run --user --scope -p MemoryMax=2G -p MemorySwapMax=0 -- taskset -c 0 python3 research/g06i/physical_frontier_check.py /path/fresh
It performs same-cubin uninstrumented ABBA then two instrumented arms.
No device access was attempted for this slice. Hardware-dependent
size specialization and larger ready-frontier batching remain open.

#### HW-R2 active implementation order

HW-R2 replaces the HW-R1 task order; retain all valid R1 slices and
their scoped evidence. The active design and machine-readable DAG are
docs/design/hardware-aware/DESIGN.md and TASK_DAG.json. First complete
S01-S09 scheduling using existing operations/kernels; do not introduce
new hardware-specific AV1 algorithms until S09 host acceptance.
S09 physical acceptance is separately required before physical A-stage
qualification or promotion of GPU policies. Stage A then specializes
CPU/SM70 algorithms (including encoder reconstruction); stage I
integrates, tunes and delivers. Existing default and opt-in guards
remain unchanged. Historical R1 task IDs are not active work queues.

#### HW-R2 slice 01: resource, layout and frame lifecycle contracts

CPU discovery now records actual allowed CPU topology, cache and NUMA
attributes from sysfs (unavailable fields are not guessed). Driver
SM70 resource attributes are queried in the existing preflight; host
emulators explicitly report fixture-only capabilities. Physical
qualification of new query code remains pending.

Existing inverse/compact/frontier ABIs declare layout and resource
bounds, capability requirements and qualification in resource_contract.py.
AdaptiveGPU consumes them; one bounded pair-buffer transaction owns
the transfer and result until validation; a failure poisons reuse.
Driver synchronous upload/download validate owned allocation length.
FrameEpoch is attached to existing codec reference publication after
filters/packet checks; next inter frame verifies the exact prior
reconstruction digest and frontier requests carry frame/trial/epoch.
This is not a new DPB, general ready graph or device resident frame cache.

Reproduce with the existing pinned CDF and native build:
    taskset -c 0 python3 research/g06i/test_resource_contract.py --native /path/native.so
    GPU_AV1_PROFILE_STAGES=1 taskset -c 0 python3 research/g06i/test_candidate_frontier.py --native /path/native.so --motion /path/motion.so --out /path/fresh --bin-dir /path/pinned-decoders --timing

640x384 Q160 I/P host-emulated compact/frontier: 5583/4603 validated
transactions, both publish exactly 2 filtered reference epochs,
1579 admitted frontier groups (including single groups), 9799 AC
candidates unchanged. CPU/old/new ledger, IVF and reconstruction
match historical evidence and fresh pinned dual decoders. 8 new
units, 66 affected regression units and 2 cleanup fault injections;
27 affected units rerun after final frame integration. No V100
connection, new CUDA algorithm, measured speedup or S09 pass.

#### HW-R2 slice 02: shared AC score execution plan

score_scheduler.py defines the exact sparse16 AC score operation,
CPU reference and existing CUDA compact/frontier implementations,
bounded ready waves and execution policy selection. A wave validates
immutable root-plane requests, dispatches all work, checks result
identity/shape/status, then admits ordered consumption by the codec.
A failed wave publishes no partial results, and a later wave or
frame publication cannot precede consumption. Child transforms
retain their causal path. The existing CUDA frontier switch uses
the shared wave, including compact dispatch for singleton waves;
default compact encode retains the original reference path.
GPU_AV1_EXPERIMENTAL_CPU_SCHEDULER=1 enables the CPU wave for
adaptive CPU key/inter encoding. It is opt-in, not a speed policy.

    taskset -c 0 python3 research/g06i/test_score_scheduler.py --native /path/native.so
    taskset -c 0 python3 research/g06i/test_score_scheduler.py --native /path/native.so --motion /path/motion.so --out /path/fresh --bin-dir /path/pinned-decoders

Actual CPU reference/scheduled and host-emulated CUDA compact/frontier
640x384 Q160 I/P: identical ledger, IVF and reconstruction, fresh
pinned aomdec/dav1d exact. CPU scheduled and CUDA frontier each
consume 599 waves/1579 groups/2629 AC candidates, peak three groups.
CPU dispatches 1579 groups; CUDA dispatches 554 frontier and 45
compact waves. Whole-codec CUDA counts remain 5583/4603 requests and
9799 AC; no incremental launch reduction beyond R1. 7 new and 74
regression units pass; SM70 PTX unchanged. Host timings are not
comparable performance evidence; duplicate admission/transport
packing remains a cost to remove. No new kernels, physical GPU
execution, measured-cost or S09 acceptance.

#### HW-R2 slice 03: fixed-inter child numeric readiness

With the existing CPU scheduler or CUDA frontier opt-in, set
GPU_AV1_EXPERIMENTAL_CHILD_WAVES=1. Inter tree candidates have fixed
prediction; prepare numeric child work in bounded chunks of three,
admit only disjoint child regions within the same tree/motion trial
and reference epoch, then compute RD/entropy contexts and mark
selected results in original depth-first order. Root numeric results
are consumed before opening a child wave. Intra and cross-tree/leaf
causal order remains unchanged. Existing algorithms and CUDA source
are unchanged. Mixed ABI packing moves into the validated plan:
one serialization per mixed dispatch, none for CPU; singleton
compact keeps its existing validation and packing. Scheduler plan_ns
includes admission and packing outside backend stage intervals;
do not interpret backend stage timing as the entire planner cost.

    taskset -c 0 python3 research/g06i/test_child_waves.py --native /path/native.so
    taskset -c 0 python3 research/g06i/test_child_waves.py --native /path/native.so --motion /path/motion.so --out /path/fresh --bin-dir /path/pinned-decoders

Full four-arm CPU/reference and host-emulated GPU/root+child I/P
640x384 Q160 parity; fresh libaom/dav1d exact. Child waves add
1663 waves/3764 groups/6690 AC. Overall wave coverage 9319 of
9799 AC candidates; total dispatches 5583 original, 4603 root-only,
2502 root+child (2101 fewer than root-only). Mixed packs 1632.
Transfer bytes increase from 12912844 to 13003772; allocated
device buffers remain 114728 bytes. No physical speed evidence.
5 new and 81 regression tests passed. Physical idle-V100 root vs
root+child ABBA and separate stage measurement: use existing
bounded environment and physical_frontier_check.py /path/fresh --child.
This harness is syntax-checked only; no physical run this slice.

#### HW-R2 slice 04: bounded resource policies and observations

GPU_AV1_EXPERIMENTAL_RESOURCE_POLICY=1 selects an explicit candidate
policy on the existing scheduled CPU or CUDA frontier path. CPU
checks known L2 and affinity, uses one quarter of the smallest
reported L2 as known native ABI working-set budget, and pairs
independent candidates across groups when two records fit. It
reuses existing native pair buffers and group prediction lists.
The existing native instance is single worker; no thread safety
or full-cache-fit claim. SM70 policy bounds mixed dispatch by
known SM count, Warp/thread resources and scratch budget, with
conservative singleton dispatch for unknown/insufficient resources.
A one-block-per-SM upper limit is not a measured occupancy model.
Existing resource guards remain mandatory.

The resource policy records bounded host elapsed times by actual
dispatch size/count, associated with hardware/profile, artifact hash,
policy version and runtime. Emulated CUDA data is explicitly labeled;
neither it nor this one CPU arm is a calibrated cost-selection table.
No automatic measured-cost promotion or fallback after failure.

    taskset -c 0 python3 research/g06i/test_resource_policy.py --native /path/native.so
    taskset -c 0 python3 research/g06i/test_resource_policy.py --native /path/native.so --motion /path/motion.so --out /path/fresh --bin-dir /path/pinned-decoders

Four-arm 640x384 Q160 I/P CPU reference/resource and host-emulated
GPU reference/resource parity; fresh pinned dual decoder exact.
Actual CPU scheduled Native calls 5343 -> 4999, all Native calls
5583 -> 5239; 9319 scheduled AC unchanged. Emulated GPU 2502
launches/9799 AC unchanged. Resource split tests produce 1/2/3
launches for fixture SM counts 80/4/2. Both resource arms record
74 workload buckets/2262 dispatches. CPU paired arm wall time
was slower in the shared host run; no speed claim from these
confounded timings. No new kernels, physical GPU execution, device
frame residency or S09 acceptance. Seven new, 86 regression tests.

#### HW-R2 slice 05: measured CPU scheduling cost selection

The opt-in scheduled CPU resource policy can consume a calibrated
table via GPU_AV1_CPU_COST_TABLE=/path/cost-table.json together with
GPU_AV1_EXPERIMENTAL_CPU_SCHEDULER=1 and
GPU_AV1_EXPERIMENTAL_RESOURCE_POLICY=1. Use child waves for the
calibration workload. The table binds CPU model, profile, binary and
relevant source hashes, geometry, quantizer, SSE variant, Python/OS
and OpenMP configuration. Stale, foreign, missing or insufficient
measurements select reference; errors after dispatch remain fail closed.
This is CPU-only; emulated CUDA observations cannot qualify a policy.

    taskset -c 0 python3 research/g06i/test_cost_policy.py --native /path/native.so
    taskset -c 0 python3 research/g06i/test_cost_policy.py --native /path/native.so --motion /path/motion.so --out /path/fresh --bin-dir /path/pinned-decoders

Capture actual codec waves, four distinct coefficient/pixel snapshots
per size/count shape, two ABBA sequences per snapshot, compare exact
results, measure complete wave execution and consumption using process
time. Require at least eight matched samples, reference median >
1.10*paired median and paired wins in >=75% of samples. Initial
exact nonzero-count classes were overpartitioned (8 calibrated
classes/64 covered waves). Final size/count classes cover 1477 of
1632 multi-group waves, 32 classes, 1024 measurements. No class
qualified pairing; reference chosen for all 2262 waves (1477 no
measured advantage, 155 unknown cost, 630 singleton). Exact ledger,
IVF and reconstruction, fresh pinned libaom/dav1d. This is a useful
negative result: fewer native invocations alone do not justify policy
promotion. Evidence is host/workload scoped, not end-to-end speed.
No new algorithms, device-resident frames, multiworker execution,
physical GPU cost evidence or S09 pass.

#### HW-R2 slice 06: source-frame resident score transport

GPU_AV1_EXPERIMENTAL_RESIDENT_SOURCE=1 with
GPU_AV1_EXPERIMENTAL_FRONTIER=1 enables actual source residency
for the existing scheduled root/child score operation. It uploads
one exact YUV420 source frame per active epoch to a bounded reusable
buffer. Each descriptor contains a checked source offset and stride,
candidate coefficients and host prediction bytes. The CUDA
adaptive_resident transport entry uses the same score_group integer
math as compact/frontier. Host source crop identity is checked
against the immutable request. Frame publication invalidates the
source epoch; failure poisons reuse, context destruction retires it.
Direct dependent score operations still use inline input. No unused
reference uploads or new prediction/transform algorithm.

    taskset -c 0 python3 research/g06i/test_resident_source.py --native /path/native.so
    taskset -c 0 python3 research/g06i/test_resident_source.py --native /path/native.so --motion /path/motion.so --out /path/fresh --bin-dir /path/pinned-decoders

Full CPU/inline/resident host-emulated 640x384 Q160 I/P parity and
fresh pinned dual decoder exact. Two source uploads (737280 B),
5343 groups/9319 AC use resident source. 3025920 B duplicate source
avoided. H2D including frame uploads and metadata 7347112 -> 5150176 B,
D2H 5656660 B unchanged, 2502 requests/9799 AC unchanged. Device
allocation 114728 -> 483368 B. Frame upload host time recorded
separately from score transaction stages; emulated events synthetic.
No physical performance claim. Six new and 97 regression units;
SM70 offline compile 12 entries. Prior cost tables whose source hashes
change must be recalibrated. No async overlap, reference residency,
multiworker or S09 pass. Idle V100 physical ABBA and separate timing:
physical_frontier_check.py /path/fresh --resident (syntax checked only).

#### HW-R2 slice 07: bounded CPU worker runtime

GPU_AV1_CPU_WORKERS=2 (or 3) and
GPU_AV1_EXPERIMENTAL_CPU_SCHEDULER=1 explicitly enable candidate
CPU worker scheduling. Use actual admitted CPU affinity including
CPU0, OMP_NUM_THREADS=1 OMP_PROC_BIND=false, and no resource pairing
or CPU cost table in the same session. The main codec thread pins
to CPU0 for execution, then restores the original affinity.
Independent score workers have private Native input/output buffers,
ctypes bindings and counters; same exact inverse_one math and SSE.
At most three threads including the main thread; additional buffer
budget 1 MiB; one bounded ready wave, wait for all jobs and validate
before publication. Fail closed on stale quantizer/affinity or worker
failure; drain and join on failure. Prefer distinct physical cores;
GPU_AV1_EXPERIMENTAL_SMT=1 is required to admit sibling logical CPUs.
No default promotion. On single-core hosts without SMT opt-in,
the explicit worker request uses the conservative reference plan.

    OMP_NUM_THREADS=1 OMP_PROC_BIND=false OMP_PLACES=cores taskset -c 0,1 python3 research/g06i/test_cpu_workers.py --native /path/native.so
    OMP_NUM_THREADS=1 OMP_PROC_BIND=false OMP_PLACES=cores taskset -c 0,1 python3 research/g06i/test_cpu_workers.py --native /path/native.so --motion /path/motion.so --out /path/fresh --bin-dir /path/pinned-decoders

The current temporary build host exposes two SMT siblings on one
physical core. ABBA 640x384 Q160 I/P exact decisions, IVF and recon,
fresh pinned dual decoder; 2262 waves/9319 scheduled AC, 1632 actual
parallel waves/worker groups; 5583 total native calls unchanged.
Extra pair-buffer allocation 114728 B. Initial ABBA overlaps own
regression, final ABBA no own regression overlap: single worker
12.33 s vs two SMT workers 12.93 s mean wall. Shared host and one
core, no distinct-core performance evidence or speed promotion.
Five new and 103 regression units, 30 affected reruns after final
guard changes; SM70 PTX unchanged. CPU cost identities change with
worker/scheduler/native code; recalibrate old tables.
No V100 access, new algorithm or S09 acceptance.

#### HW-R2 slice 08: integrated scheduling policies

GPU_AV1_EXPERIMENTAL_COMPACT_WAVES=1 admits the existing compact
transport to the common ready-wave scheduler (exclusive with mixed
frontier). It can use prepared serial without event timing. Existing
default path unchanged. Resident+resource policy uses the actual
resident kernel scratch bound. Common AC Score operation registration
is enforced in the execution plan; nested trial identities must be
immutable. Failed frame publication cannot retire the staged source.

    taskset -c 0 python3 research/g06i/test_hw_r2_integration.py --native /path/native.so
    taskset -c 0 python3 research/g06i/test_hw_r2_integration.py --native /path/native.so --motion /path/motion.so --out /path/fresh --bin-dir /path/pinned-decoders

Four distinct synthetic 640x384 frames, Q176, keys 0/2: CPU reference,
CPU scheduled, host-emulated compact prepared serial and host-emulated
resident/resource exact ledger, IVF and recon; fresh pinned dual
decoders exact. 4559 waves/11122 groups/21310 scheduled AC out of
22270 total; 11602 vs 5039 requests; H2D 15199760 vs 10836448 B
including 4 source uploads, D2H 13675240 B unchanged. No physical
timing claim. Six new and 108 regression units; PTX unchanged.

CPU cost calibration rerun after source/binary changes with original
Q160 two-frame fixture: 32 classes, 1024 process-time measurements,
one shape [[16,1],[16,2],[16,1]] meets margin and stability; 15
actual paired choices and 2247 reference choices. Native scheduled
calls 5343 -> 5328. This is opt-in and scoped; no overall speed or
default promotion. Cost identity additionally binds actual ac_wire
and inverse_cli sources.

Full S09 host acceptance still pending remaining common operation
interfaces and actual reference-residency integration, not another
ordinary review. Existing dense inverse/SSE and motion/filter paths
remain separate consumers. Physical V100 qualification remains open;
no A-stage algorithms.

#### HW-R2 slice 09: existing codec operation and reference lifecycle integration

GPU_AV1_EXPERIMENTAL_CODEC_OPERATIONS=1 enables the registered
synchronous codec operation boundary. Existing dependency-ready
dense/sparse inverse, direct compact score, distortion, anchor/project,
motion, prediction and filter methods execute with explicit variant
metadata and existing resource owners. CUDA capability and allocation
plus scratch are checked; SSE variant capability is checked against
the actual hardware registry. Backend typed ABI validation remains
mandatory. Fixed search strategy is distinct from exact numeric
semantics. Independent AC ScoreWave remains its bounded executor;
internal backend calls are not separately counted. Defaults unchanged.

The aligned codec binds ResidentMotion/BatchMotion to each frame epoch.
Only the exact published LAST may be uploaded for the inter frame;
existing source/reference buffers remain owned through search,
prediction and residual consumption. Publication blocks pending batches,
invalidates previous prediction data, and retires the pair. Managed
mode prevents stale or duplicate reference upload. Legacy direct
motion diagnostics remain unmanaged and explicitly labeled.
No unused upload to adaptive score context.

    taskset -c 0 python3 research/g06i/test_codec_dispatch.py --native /path/native.so --motion /path/motion.so
    taskset -c 0 python3 research/g06i/test_codec_dispatch.py --native /path/native.so --motion /path/motion.so --out /path/fresh --bin-dir /path/pinned-decoders

Actual four-frame Q176 fixed motion CPU vs host-emulated CUDA motion
search: exact ledger/IVF 6421 B/recon; two resident source/LAST uploads
and consumed pairs, four epochs, context cleanup, fresh dual decoders.
Managed BatchMotion protocol consumes same reference pointers for
fractional prediction/propose/reconstruct, no reupload; this is
protocol testing, not physical arithmetic. Two-frame Q160 adaptive
CPU vs resident score + resource policy + synchronous operations,
deblock/CDEF/restoration all consumed twice: exact IVF 11541 B/recon/
ledger and fresh dual decoder. Seven new and 133 regression units;
final seven units and both complete comparisons rerun after variant
admission added. SM70 offline PTX unchanged. Existing CPU cost table
identity matches current native and measured wave source scope.

Cumulative S09 HOST PASS (see slice09 receipt with prior receipt
hashes and S01-S09 host criteria). S09 physical remains PENDING;
no GPU speed/default promotion, no claim of real CUDA arithmetic,
distinct-core speed, real video or native1080 qualification. Offline
A-stage work may proceed under HW-R2's original gate; physical
A qualification remains blocked until actual idle V100 S09 pass.

#### HW-R2 slice 10: A01 exact AVX2 coefficient projection

GPU_AV1_CPU_PROJECTION=avx2 explicitly selects the existing integer
projection with AVX2 pixel lanes. The default is reference. The
direct projection and fused intra/inter anchor calls use the same
selected projection implementation. ISA is checked before dispatch;
no silent fallback. Sequential basis dependencies, coefficient domain,
norm checks and signed ties-away rounding are unchanged. The int32
residual bound is 4035 and complete dot bound is below INT32_MAX;
reduction and scaled ratio use int64. CPU operation registry and
synchronous codec dispatch record the actual variant. Old CPU cost
tables bind the previous native binary and need recalibration.

    taskset -c 0 python3 research/g06i/test_projection_avx2.py --native /path/native.so
    taskset -c 0 python3 research/g06i/test_projection_avx2.py --native /path/native.so --motion /path/motion.so --out /path/fresh --bin-dir /path/pinned-decoders

Actual 640x384 Q160 I/P, CPU scheduled + codec operation dispatch:
5880 fused anchors in both arms, exact ledger/IVF 11282 B/recon,
fresh pinned libaom/dav1d. 8 distinct real snapshots per size,
3 ABBA sequences, process-time pre-marshalled Native projection
calls including ctypes overhead: TX16 2.21x, TX32 3.25x, TX64 3.38x.
Single-run whole-codec wall times 14.76/12.78 s are not a fair
performance comparison because the reference captures snapshots.
No default or whole-codec speed promotion. Six new/140 regression
units, SM70 PTX unchanged. A01 host scoped pass, A02 offline next;
no physical S09 or A qualification.

#### HW-R2 slice 11: A02 sparse single-warp inverse score

GPU_AV1_EXPERIMENTAL_SMALL_SCORE=1 explicitly enables TX16/TX32
specialized compact/frontier/resident score variants. All sparse16
coefficients lie in rows 0..4. Only those five rows are stored;
zero-dequantized rows skip the exact transform. Column inputs
restore omitted rows as zeros. Shared normative transform, rounding,
clamping and first arithmetic-error order are unchanged. A full
32-lane warp reduces SSE via shuffle with inactive TX16 lanes
contributing zero. Entire batches containing TX64 use the existing
generic variant, preserving order, launch count and wire layout.
Prepared serial is excluded. Generic default unchanged.

    g++ -std=c++17 -O3 -fPIC -shared -fopenmp research/g06i/batch/sparse_score_host.cpp -o /path/small.so
    taskset -c 0 python3 research/g06i/test_sparse_score.py --native /path/native.so --math /path/small.so
    taskset -c 0 python3 research/g06i/test_sparse_score.py --native /path/native.so --math /path/small.so --motion /path/motion.so --out /path/fresh --bin-dir /path/pinned-decoders

Shared actual row/column host math vs dense reference: 1840 cases,
1669 success and 171 matching arithmetic errors. Full CPU/generic/
specialized host-emulated 640x384 Q160 I/P exact ledger, IVF 11282 B,
reconstruction and fresh pinned dual decoders. 2390 specialized
batches, 9295 AC (6629 TX16, 2666 TX32); 504 AC remain generic.
2502 launches/9799 AC, H2D 5150176 B and D2H 5656660 B unchanged.
Offline SM70 PTX 15 entries: static shared 16644 -> 772 B,
local array 256 -> 128 B, one warp instead of two; shuffle emitted.
These declarations are not actual register counts, spill metrics,
occupancy or performance. Host comparator does not execute CUDA
barriers/shuffle. Five new/140 regression tests passed.
A02 host scoped implementation passed, physical qualification pending.
After S09 physical passes, idle-V100 same-cubin ABBA:
physical_frontier_check.py /path/fresh --small (syntax checked only).
No V100 access or default promotion.

#### HW-R2 slice 12: A03 exact motion Warp and narrow prediction

GPU_AV1_EXPERIMENTAL_MOTION_WARP=1 selects existing all-plane SSE
search with warp reduction, 32-thread lexicographic candidate
selection and four-warp fine32 search. Same 17x17 coarse positions,
fine positions, boundary handling, zero/nonzero distinction and
tie key (SSE, Manhattan distance, dy, dx). Requires SM70 and 32-lane
warp. 128 threads for score/fine, 32 for reduce. No DP4A or SAD
replacement. Existing reference defaults retained. GPU_AV1_EXPERIMENTAL_PRED_SMALL=1
selects the same fractional interpolation with int16 horizontal
intermediate and identity-phase shortcuts in half-pel BatchMotion.
The signed intermediate is bounded by 8160; vertical accumulation
fits int32. Original taps, two rounding stages and clipping retained.
Existing resident source/LAST buffers and chunk protocol unchanged.

    g++ -std=c++17 -O3 -Wall -Wextra -Werror -fPIC -shared research/g06i/batch/motion_special_host.cpp -o /path/special.so
    taskset -c 0 python3 research/g06i/test_motion_special.py --native /path/native.so --special /path/special.so --motion /path/motion.so
    taskset -c 0 python3 research/g06i/test_motion_special.py --native /path/native.so --special /path/special.so --motion /path/motion.so --out /path/fresh --bin-dir /path/pinned-decoders

Eight full-frame 192x256 search comparisons with independent existing
top2/hier32 CPU reference, including equal/extreme/random pixel pairs.
1024 interpolation comparisons across 32/64 sizes, all 256 phases
and two boundary positions. Managed BatchMotion prediction protocol
uses actual shared host math, not CUDA residual arithmetic. Four-frame
640x384 Q176 I/P/I/P fixed motion CPU vs shared-math host-emulated
GPU radius16/32 exact ledger/IVF/recon and fresh dual decoders:
6421/6681 B, 4/6 launch requests, two consumed reference pairs.
SM70 PTX 21 entries; score shared 512 -> 16 B, fine 524 -> 32 B,
prediction 18176 -> 9088 B. Static resources are not measured GPU
performance. Four new and 151 regression tests. No V100 access,
no default promotion, no full fractional physical codec evidence.
Adaptive partition motion remains CPU. A03 host scoped pass,
physical pending; next A04.

#### HW-R2 slice 13: A04 exact CUDA loop filters

GPU_AV1_EXPERIMENTAL_LOOP_FILTERS=1 enables opt-in adaptive GPU
Deblock/CDEF/Restoration operations in the existing CUDA context.
Aligned geometries only; original CPU reference remains default.
Shared device-compatible native deblock/CDEF helpers, compact edge
task indexing, independent same-axis samples (minimum 16 spacing,
maximum seven-pixel read radius), vertical before horizontal.
CDEF 8x8 direction cost lanes and per-pixel filtering, skip map
preserved. Wiener 16x8 tile with shared int16 horizontal intermediate
and exact stripe context; luma horizontal and full YUV coefficients.
SGR 8x8 tile with shared radius-one/two halo statistics and same
odd stripe-relative rows, rounding, weights and pre-CDEF context.
Three owned frame buffers plus map/coefficients; per-kernel chunk
bound derived from actual scratch attribute and aggregate cap,
at most 1024 blocks. Each operation synchronizes and validates output
before reference publication. No new context or default promotion.

    g++ -std=c++17 -O3 -Wall -Wextra -Werror -fPIC -shared research/g06i/batch/filter_host.cpp -o /path/filter.so
    taskset -c 0 python3 research/g06i/test_filter_gpu.py --native /path/native.so --math /path/filter.so --motion /path/motion.so
    taskset -c 0 python3 research/g06i/test_filter_gpu.py --native /path/native.so --math /path/filter.so --motion /path/motion.so --out /path/fresh --bin-dir /path/pinned-decoders

Five new tests, 49 filter parameter/layout comparisons (15 deblock,
12 CDEF, 6 Wiener, 16 SGR), 190 regression tests. Actual 640x384 Q160
I/P CPU vs host-emulated adaptive score + all loop filters exact
ledger/IVF/recon and fresh pinned dual decoders. Fixed YUV Wiener
11924 B, fixed SGR 11495 B; filter calls two each. Initial filter
launch requests 218/230, final 62/36 after compact edge tasks and
resource-bounded chunks. Compact edge index-to-pixel bug corrected
and final units/full codec rerun. SM70 PTX 27 entries, no physical
timing claim. Each operation still performs its own transfers;
A05 should fuse actual consumers without changing causal decisions.
No actual CUDA synchronization or arithmetic evidence, no full
auto GPU codec qualification. Physical A04/S09 pending, A05 offline
next. Native binary identity changed; recalibrate stale CPU cost
tables as needed.

#### HW-R2 slice 14: A05 fixed filter resident chain

GPU_AV1_EXPERIMENTAL_FILTER_CHAIN=1 requires explicit adaptive CUDA
loop filters. Only fixed aligned frame filter sequences of at least
two stages enter a chain; auto/switchable keep the existing independent
portfolio path. Exact immutable host input identity binds each stage
to completed device buffer content. CDEF uses the existing input and
a distinct output; Restoration retains immutable pre-CDEF and uses
the third owned frame buffer (read-only alias allowed for no-op CDEF).
No extra device allocations. Same-stream ordered chunks wait only
at stage output; all existing intermediate host pixel hashes retained.
Exact final result identity must be published before retirement.
Any invalid order/input/publication or launch failure poisons the
session; close clears host chain identities and releases the context.

    taskset -c 0 python3 research/g06i/test_filter_chain.py --native /path/native.so --filter /path/filter.so --small /path/small.so --motion /path/motion.so
    taskset -c 0 python3 research/g06i/test_filter_chain.py --native /path/native.so --filter /path/filter.so --small /path/small.so --motion /path/motion.so --out /path/fresh --bin-dir /path/pinned-decoders

Actual shared-math host-emulated two-frame 640x384 Q160 I/P with
fixed YUV Wiener or SGR: exact prior CPU ledger/IVF/recon, fresh
dual decoders; 11924/11495 B. Wiener H2D 2950824 -> 738984 B,
SGR 2950680 -> 738840 B; both save 2211840 B (six full frames).
D2H 2211840 B unchanged; filter launch requests 62/36 unchanged;
explicit stage waits 62/36 -> 6. Three owned frame buffers unchanged.
Combined actual CPU AVX2 projection and shared-host-math SM70 small
score (9280 specialized AC) with resident/resource scheduler and
filter chain retains exact Wiener result. Six new, 137 regression
and 30 final affected reruns; unchanged 27-entry offline SM70 PTX.
This is not a single fused kernel, device-only reference or physical
stream/performance qualification. S09 physical still pending, no
default promotion; prepare I01 offline and execute guarded actual
S09 comparisons only when V100 is idle.

#### HW-R2 slice 19: A03 physical comparison runner

physical_motion_special.py supports fixed16-warp, fixed32-warp,
batch32-warp and batch32-pred. One bounded case per invocation.
ABBA changes exactly one flag. Existing motion event measurement
is present in every arm; loaded kernel attributes are collected in a
separate context before the comparison. No occupancy inference or
automatic promotion. Exact historical CPU ledger/IVF/recon and
pinned decoder parity, actual motion/prediction variant and managed
reference epochs required. Run on the existing <=2 GiB, zero-swap,
120-second service scope with CPU0 affinity and pinned NVRTC.

    python3 research/g06i/test_physical_motion_special.py
    python3 research/g06i/physical_motion_special.py --case batch32-pred --dry-plan
    taskset -c 0 python3 research/g06i/physical_motion_special.py --case fixed16-warp --out /path/fresh --expected-head EXACT_HEAD --bin-dir /path/pinned-decoders --decoder-sha256 AOM_SHA DAV1D_SHA

Use --host-only in place of --case to recreate the three CPU
references without CUDA. Five new runner tests, six existing runner
tests and three four-frame CPU encodes passed. V100 occupied; no
actual candidate GPU qualification in this slice.
