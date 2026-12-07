# ADS Stage 0 — HW-R5 intake / adoption candidate

Subject R2 exact candidate a21ec6ae361ba86b0084aaa97f6797fd05bfb568,
tree 3040c043bfb4ba2d95f31c6018345ae4bd1c33c9; independent
#33/7482560654 ACCEPT_SCOPED, 0/0/0, design only. No further broad review.
Active implementation research/g06h-motion-inter-ac 219fe22ee2c4b2dc2c143888d8206c27e7c49f0e;
default main separate. PR29–32 still open; N03 uncommitted not delivered.
No old project pin present in actual base. First adoption, manual A1
chosen; candidate isolated from existing R4 branches and accepted work.

## Qualified ADS exact reference

ADS version 4.19.0, intended immutable revision
933c4fd3e0e1b9f1a73ed6a9b552077baaf5376c.
Release Qualification READY source-only #1378/7048133792,
frozen candidate d48f494974063c56c9ae1f889bceac4850782915.
Actual main integration PR #1382 merged, final #1378/7048354001.
Both Git commit trees independently read back
64eef15130ef792b4d7485102a373c53cf194015. VERSION, manifest, changelog,
adoption and role/workflow standard inspected. No optional tag or
GitHub Release alias, not a missing source release gate for manual
adoption under PROJECT_ADOPTION §2.1C. No deployed runtime proof inferred.
Pinned source checkout verified exact identity; no fallback to main.

## Scope and compatibility

Changed subject: three root adoption files and this Intake/decision
document only. No product code, public ABI, wire, platform, workflow
or external runtime changes. No old pin migration. Existing old R4
tasks and PRs continue unchanged; no retroactive claims or evidence
promotion. R5 uses manual GitHub durable facts, no imported controller,
machine schema publisher or deployment. Dispatch/schema/authority
checked as read-only reference; no external publisher activation.
Material source/behavior/authority changes for R5 are future exact
Task and freeze subjects. CI baseline has no workflow; no provider
gate dropped, actual clean native tests and physical checks mandatory
when applicable. A1 is real manual operation, not automated A2+ claim.
Required future review/validation/closure still applies.

Integration mode: substantial change, isolated proposed version
branch version/hw-r5 after legal freeze/currentness. Existing candidate
design branch and adoption PR are preparatory only. Do not merge into
R4 or change active DAG, native dependencies or claims. Project
adoption candidate uses pinned AGENTS template; verify project root,
exact revision and execution profile before adoption. Formal
authority checkpoint and last-admission/merge remain pending.
Stage 0 evidence is not Product Freeze.

## Product decision packet (PROPOSED, not approved)

Primary goal maximize useful single-session end-to-end encoding FPS,
separate independent-session aggregate rate; exact same-strategy
decisions/bitstream/recon/dual decoders, no quality reduction,
native Session and FFmpeg, 1080p 8-bit YUV420 closed GOP Q208 first.
No arbitrary realtime guarantee. Proposed practical first milestone
>=1fps same-strategy native1080p, not final optimum; historical 80%
transfer reduction is a diagnostic aspiration, not mandatory if a
measured throughput-beneficial safe tradeoff exists. Final throughput
qualification: prospective finite search vs matched same-workload
CPU-only/serialized/mixed, paired repeated runs and holdout, meaningful
gain beyond noise and bounded tail latency/queue. Numerical latency
and meaningful-gain/plateau protocol require authority decision;
do not retrospectively choose thresholds. If product viability
uncertain, separately authorized pre-freeze bounded calibration,
distinct from final evaluation.

Proposed performance resource envelope for observed 8-core/16-thread,
61GiB host and V100 16GiB only: all admitted physical cores including
owner/control/IO threads, SMT only if beneficial; device total
allocation+scratch <= min(14GiB, observed free capacity minus 1GiB)
with actual headroom/lease and no interference; host RSS incl pinned
<= min(48GiB, observed MemAvailable minus 8GiB) with no active swap,
initial pinned cap 1GiB within RSS; use actual demand, never allocate
merely to fill caps. Admission ceilings not static allocations;
deny/adjust if unavailable. 128MiB/2GiB remain compatibility and
current R4 limits until explicit approval. These numbers are designer
proposals, not measured optimum or authority. Any increase or changed
quality/success contract requires prospective authorized decision.

U1/U2: after Product Freeze, assess L2 actual mixed two-frame semantic
frontier and retained-slot/selection/reference publication risks,
reuse qualified evidence; only material unresolved boundary needs
targeted actual witness. U3 viability pre-Product Freeze if needed;
actual performance search remains implementation. No new GPU context
or source changes in Stage 0. Owner decisions: accept manual
ADS adoption/integration mode, product scope and safe resource envelope,
initial success/latency/calibration policy; then formal exact Product
and L2 authority, not inferred from independent review.
