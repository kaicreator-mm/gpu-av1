# E59 targeted inter-extension gap audit
Date 2026-11-30. Parallel preparatory research independent of G05-A. No code import, build, GPU execution or reuse approval. Source https://github.com/maddog107/av1gpu/tree/00985f45dc511beffd02c2414188342923235de7; targeted lines inspected via GitHub, not full code audit.
 
| Pinned source | Observation | Consequence |
|---|---|---|
| av1core/include/av1g/decisions.h blob 65acd3d40efc799c61992b5c41e8e078e6db5eb5, 328 lines, header 2–6, blocks 225–254, frame 254–308 | Explicit single intra still-picture record; existing transform and intra mode descriptors | Preserve reusable intra primitives if license/compatibility passes; new frame sequence, reference, MV, inter mode and context descriptors required |
| av1core/src/encoder.cpp blob 66476db1833779c27cff4e3b556c74f6e086fbbc, 2177 lines, 526, 882–930, 991–1127 | Intra-specific syntax, prediction and transform-set logic | Inter prediction and its syntax are not a small extension to an existing intra mode enum; new exact reference and transform-set branches |
| same file 1336–1370, 1623–1641, 1794–1798 | Header writer and OBU assembly exist; parser explicitly accepts visible key frames and rejects disabled CDF adaptation | Reuse candidate OBU infrastructure; redesign video sequence/frame headers, legal CDF inheritance, reference refresh and output ordering; cannot claim inter decoder compatibility |
| encoder/src/gp.h blob 812b9620971217a3f918f34c9549660d547e2120, 219 lines, 12, 56, 82, 204 | GPU pipeline currently shaped around intra modes and AVIF | Separate raw-video input/output from image ingestion, add frame/session/epoch data and bounded pools; do not extend fixed intra candidate assumptions blindly |
 
## Reuse decision matrix (qualitative, unmeasured)
- Potentially high reuse: normative integer intra DSP and inverse transforms for intersecting supported types, quant tables, OBU framing utilities, independent decoder checks and GPU tile symbol/range writer primitives. Each requires exact spec/feature match, provenance and SM70 audit.
- Adapt with substantial change: partition cost DP, closed-loop reconstruction, GPU entropy symbol generation, decision records, frame/sequence header writing, filtering and resident memory scheduler. Existing intra-only context and frame assumptions must be isolated.
- New core work: motion search and interpolation, MV prediction and syntax, reference mapping/refresh and metadata, inter modes/transform sets, GOP and temporal dependencies, video rate control, timing/mux integration. No evidence that the still-image throughput survives these changes.
- Image-only functionality (AVIF mux, JPEG ingestion, alpha, image editing) outside initial video engine scope. Evaluate raw OBU/IVF keyframe reference milestone before any inter path.
 
Proposed sequence: pin full dependency/notice inventory; evaluate standalone intra baseline build on CPU and explicit SM70 CUDA 12.x when resource available; decoder checks and fair all-intra workload; compare clean independently implemented modules vs licensed reuse; only after relevant review, design versioned video records and inter branch. No automatic fork or architecture D selection. This audit does not add a new literature source; E59 identity unchanged. No impact on G05-A synthetic gate.
