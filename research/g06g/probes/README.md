# G06G AC performance preparation (research only)

Accepted baseline #26/7388268782: e54e7c56d6704c551c60b19b72c98f776058cc65 / 951d36fb2ecffb2a051ae1280f5276f29318db42. No accepted codec source changed, no GPU launch. Nonblocking I26-P2-01 remains for next actual GPU integration modification.

## Actual CPU profiling

Gateway job job_01M8YJZD6Y00ZHY9NQAMKNPE5E on exact accepted source, one warmed motion3 keyframe: cProfile cumulative frame 7.076s, encode_block 36 calls 6.992s, try_inverse 108 calls 5.569s, inverse_scalar.inverse 5.484s (77.5%), transform 9216 calls 4.562s, select_dc 0.171s, estimate_txb_bits 0.129s. Profiler overhead makes these diagnostic attribution values, not unprofiled wall time. Reconstructed frame SHA256 6ec5535dabfe0373ccace707fe7039084a994efb66285ecb8573baf4979b3dc2.

## Reproducible native AC probe

Measured source e2baa65cb3647d13f3dbf27a8d553ee0acc50676 / 8de071cca66eb18c6b8dd110606c4eb5d121bcfe. Build unchanged E01 inverse.cu:

    g++ -x c++ -std=c++17 -O3 -fPIC -shared -fopenmp research/g06e/inverse.cu -o /path/libinverse.so
    OMP_PROC_BIND=true OMP_PLACES=cores OMP_NUM_THREADS=1 taskset -c 0 python3 research/g06g/probes/ac_native_probe.py --library /path/libinverse.so --output /path/probe.json --repeats 3

Prepare pinned F01 CDF via existing fetch-spec.sh first. Native CPU placement constraint inherited, not portable production binding. Probe monkeypatches exact scalar inverse only within timed call; both paths use identical DC shortcut and warmed scalar basis. Native AC reuses accepted E01 native kernel and accepted pack/project, no new transform algorithm. 36 full vectors tested both sizes, DC and mixed extrema/signs, varying predictors; exact results including status, dequant, residual and recon. Three alternating paired runs per clip, CPU0 on aliyun-sg; 12 encodes, output/decisions/slots/generation identical. All hashes checked against accepted #26 CPU/GPU streams (job job_01M8YK54RS00QR0AQSZETAKDBW). Actual job job_01M8YK2RXD00P9HGB8KDVSCW4W succeeded. Native library SHA256 eac534bc6542582f87e3e0170d2764f4d1b4b404b3977af1a0a60a8c323060ba. Original report results/ac-native-probe.json, raw SHA256 0025ff070e4070698760ea6449e95da77e88951442cd6c20a64673f4198808ca.

| Case | Scalar AC + DC shortcut median ms | Native AC + DC shortcut median ms |
|---|---:|---:|
| motion3 | 2698.46 | 1158.92 |
| reset4 | 4691.66 | 1778.50 |

Native AC inverse subphase roughly 57–61ms/72 calls versus 1534–1772ms; 119–124ms/144 calls versus 3028–3036ms. No GPU comparison across machines. These are research measurements with Python packing and duplicated validation still included, not an admitted production backend.

After native inverse, same keyframe profiling job job_01M8YK54RS00QR0AQSZETAKDBW shows frame cumulative 1.838s, sum 0.599s, all 0.364s, try_inverse 0.361s, validate_coeff 0.290s, round_ratio 0.254s, select_dc 0.163s, entropy 0.050s; nested cumulative timings overlap. The next bottleneck is candidate projection/dot/norm/residual updates, repeated validation and selection, not entropy. Exact prior reconstructed frame hash retained.

## Next narrow implementation proposal

G01: formalize native selected-inverse CPU boundary, DC shortcut, preserve candidate decisions, reject invalid descriptors before dispatch, return exact status/location and full logical outputs. Prefer simple CPU implementation; use fixed-size native buffers and single call per independent block candidate group when useful, avoid Python per-pixel loops. Prove unchanged codewords, contexts, integer rounding/ties, predictions and reconstruction on a small disjoint test plus inherited accepted streams. Retain scalar comparator; no production speed claim.
G02: native matched-basis projection (precomputed exact basis/norm, int64 dot and signed rounding, sequential residual update), deterministic DC search and candidate SSE. Do not change RD rule, coefficient limits, partition or mode tools. Profile before porting entropy. CPU native path is the practical performance comparator for GPU.
G03: dependency-aware AC-heavy GPU feasibility only after G01/G02 measurement. Raster key intra predictor uses above/left edges, so do not batch all key blocks as independent. Independent planes/ready wavefront and candidates of same block are possible bounded batches; measure packing/transfer/waits and actual codec wall, not kernel alone; do not add generic scheduler, new queue width, motion search or AC inter yet. When modifying GPU integration, close I26-P2-01 by retaining primary exception and cleanup diagnostics without treating failed wait as successful close.
D02 stays separate. No #26/G05/G07 closure beyond its scoped receipt; no PR merge. Research code/evidence only, one combined successor design review before codec implementation, not per-step gates.
