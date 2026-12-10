# B03 full-frame RD/bitstream increment

Inherited #102/7582024094, exact B02/A02 base ca82f685088bc92f9f79cafd028b3ce7a325a62b, JIT 649cbfc906c7adb5223dd9c761b302adc1fc557e and regional receipt 79f8b993f4ae09d7aeb3e0fb31bb34ccd949aa83. Implementation add9821adaef96a88bb1ce8369b02cb1de38a825; exact source readback SHA256 regional_mode.py e52a2eccb3053980742ece1028dec2487ea4dd255d2926115ea24231b7af2805 and full_frame_rd_real.py 20b4d8bf9c2ae7f89bc29c2c5f608bd85afae5e6d96c102655013383e810d908 match actual source. Actual V100-host CPU-only job job_01M9FP9VWH00CP9F55S66N9RZZ exit0, py_compile, fixed two B02 pairs and accepted GPU-export shortlist bytes, actual reconstructed LAST, 640x384 Q208, 300 region trials per run, K2/4/8/16 plus K4 replay per pair. Ten real two-frame AV1 streams, twenty decoder invocations (libdav1d/libaom-av1) exact to normative reconstructed bytes, both K4 replays equal all recorded output/count/hash fields. All jobs terminal, no GPU use. Evidence /home/cc/build/hw-r5-r5/b03-full.zYcbVR; reports historical SHA256 6980447a1b1832ca60517d67a705cbab8a221bf2bce87b90fe7c958d64c05e05 and translation 2620a418fefdd94dd5efbbbca38e14d27f0365ada5a7ad6fc8b52b51a8b21d33.

|pair|K|outer candidate trials|inter bits|SSE|
|---|---:|---:|---:|---:|
|historical|2|600|8144|52830762|
|historical|4|1200|7960|52172447|
|historical|8|2196|7976|51824365|
|historical|16|2292|7976|51824365|
|translation|2|600|3968|49741060|
|translation|4|1200|3880|49079958|
|translation|8|1953|3880|49006223|
|translation|16|1966|3880|49006223|

K8/K16 identical IVF and recon hashes on both pairs; saves only109/4258=2.56% outer candidate trials. K2/K4 negative distortion tradeoff retained. 3000 region trials, 14407 outer candidate evaluations inclusive of repeats; each existing leaf trial may evaluate zero and selected motion internally, so not count of individual native residual operations. Full pool is bounded B02 alternatives not exhaustive optimal MV. K2/4 changes downstream causal contexts; full-frame result is not the sum of fixed-context regret. Actual same-policy K4 replay proves diagnostic determinism, not GPU/CPU cross-provider parity. No throughput/BD-rate/default or product qualification, two pairs not independent. This uses existing normative CPU codec via owned test adapter; not a new production encoder, no mixed intra/inter P-frame mode claim. Remaining B03 native batch adapter, A02 readiness integration, affected regression and independent acceptance. Reproduction: stage both Python files in same directory or set PYTHONPATH to owned mode directory; execute with taskset -c 0 and accepted reference tree/input hashes.

Experience: evaluate full-frame causal propagation rather than extrapolate from small regional oracle; report actual bitstream/distortion and exact decoder replay separately from cheap-candidate work savings. Avoid redundant K8 promotion when measured work almost equals full pool. Retain zero and actual reconstructed reference provenance across isolated trials.
