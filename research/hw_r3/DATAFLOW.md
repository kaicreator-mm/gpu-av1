# HW-R3 B02 initial executable dependency and data-flow analysis

Scope: existing fixed-Q, 8-bit 4:2:0, low-delay key/inter, closed-GOP
profile, native 1080p unfiltered baseline; initial actual CPU observation
uses two real frames resized to 640x384. This is a design model, not
a new runtime. Full cross-leaf/task identity and ownership contracts
remain to be built and tested before B02 closes.

| Object / operation | Actual current producer and consumer | Dependencies / lifetime | R3 placement candidate |
|---|---|---|---|
| Source YUV | codec_aligned.encode -> adaptive_partition.encode_frame and motion | immutable frame; padded native 1920x1088 = 3133440 bytes | once per frame, shared host/device immutable buffer |
| Published reference | ReferenceChain.publish -> next inter frame / motion | previous complete frame, filtered where admitted, reference epoch and digest; no partial publication | device-resident until last dependent event; CPU view only where needed |
| Inter integer/fractional search | PartitionMotionGPU -> leaf | immutable source/ref; candidate geometry and Q/strategy admission distinct from contextual syntax | reuse existing GPU frame batches; selected vectors/scores |
| Fixed inter prediction | partition prediction and cached fractional planes -> prepare_candidates | immutable source/reference, actual admitted MV and geometry; source/reference epochs | cross-block numeric preparation, no speculative shape completion assumed |
| Intra prediction | Trial.prediction/edge -> prepare_candidates | selected trial-local or previously committed neighboring reconstructed pixels; not frame-wide independent | context-safe ready work, preserve trial boundary |
| Anchor / projected coefficients | prepare_candidates -> score requests | source/prediction, TX shape and Q; independent of CDF profile once actual hypothesis admitted | compact sparse coefficients, CPU SIMD or eligible GPU batch |
| AC reconstruction / distortion | score_candidates/submit_score_wave -> finish_candidates | immutable fixed numeric request; reference/trial/shape identity; candidate may be rejected | batch cross blocks; summary first, selected reconstruction retained by handle |
| Contextual coefficient rate and TX shape | finish_candidates/tx_tree.profile/options | preceding selected local coefficient context, exact rate accumulation, coarse-error shape expansion depends on chosen coarse outcome | native CPU contextual RD; lazy shape admission; pure numeric result reuse only |
| Partition and MV signaling | Trial.partition/leaf/partition_mv.stack | committed and trial-local neighbors, candidate eligibility and exact syntax separate | preserve raster/depth-first decision order initially |
| Selected SB state | Trial.commit -> next choose_sb | winner only, local context/planes, no rejected trial state publication | deterministic ordered commit |
| Entropy and reconstruction publication | ac.entropy, optional deblock/CDEF/restoration, ReferenceChain.publish | complete ordered rows, selected reconstruction, filters before next reference | native entropy; eligible filter chain; reference release after final dependent event |

Logical per-numeric-request input payload is 2*N*N bytes, not measured
PCIe traffic. Real B02 trace: first key frame 1140 numeric requests,
1570 AC candidates; next inter frame 5856 numeric requests, 8634 AC
candidates; 60 ordered commits each. Sixteen sampled requests compare
actual numeric outputs with CDF profile removed, with no change in
whole-encode ledger, IVF or pixels from tracing. Model initial fixed
numeric readiness: key 1 SB vs inter 60 SB after source, reference and
motion ready. This means only fixed admitted hypotheses; does not prove
all future TX shapes, intra subtrials, or contextual RD are independent.
The actual reference remains serial. No physical parallelism claim.

Next: split numeric operations into leaf/plane/TX tasks with explicit
data identity, producer/consumer ownership, epoch and release rules;
verify stale handles, cross-leaf/cross-block independence and deferred
shape expansion; capture native 1080p actual trace when V100 available.

## Slice 02: granular fixed-input ownership and actual reverse replay

`numeric_contract.py` introduces separate numeric identity and consumer
identity. Numeric identity includes frame/reference epoch, fixed input
source/prediction SHA256, TX size, Q and zero-candidate policy, scoped to
the existing implementation/profile. Consumer identity includes frame,
SB, trial/request identity, plane, location, TX size and ordinal. Shared
numeric results must exclude consumer-specific metadata or explicitly
rebind it; actual replay uses distinct numeric keys and preserves its
original ordinal. Future native contracts must include variant/build and
all other relevant numerical policy identity. This diagnostic model is
not a production cache or allocator.

The bounded arena models a single producer, ready publication, multiple
admitted consumers, acquisition/completion, generation-tagged handle
reuse, and release only after all consumers finish. Capacity is reserved
logical payload capacity, not measured memory. Admission history is
frame-scoped; model uses no GPU or actual asynchronous events.

Actual CPU replay captures 24 distinct admitted numeric inputs across
two inter SBs (12 each), recomputes all in reverse order using an
independent NativeCPU, directly compares 29 AC candidates on native
backends, then consumes the prepared results in original reference
order. Whole two-frame IVF, reconstruction and ledger are byte/digest
identical to the original encode and Slice01 observation. All handles
retire. This validates actual consumer compatibility for fixed admitted
hypotheses. It does not establish online speculative admission or prove
that all shape choices can be made before contextual RD. The trial
identifier here is a diagnostic per-SB request sequence; production
identity must encode actual partition/motion/TX trial structure.

Next: validate live admission of root and fixed child hypotheses without
capture, deferred coarse-error shape expansion, and native geometry
trace. Preserve causality for key/intra and contextual syntax. Do not
close B02 or begin P01 on this partial replay alone.
