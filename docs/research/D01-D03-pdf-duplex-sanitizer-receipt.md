# D01/D03 pinned PDF, duplex transfer, and SM70 sanitizer receipt
2026-11-30. Separate research branch; no G06-A candidate edits or G06-B admission. V100 host, driver 580.178.04, idle at initial query; GPU jobs checked compute processes before start. No claim of exclusive reservation.

## D01 exact formal specification PDF identity
Actual Gateway job job_01M8NYQ6GC00YB9TSEV86EV0X4 succeeded. Downloaded from https://raw.githubusercontent.com/AOMediaCodec/av1-spec/4f2ff41559ab4ac241d1957a17e1f1c2814e26d2/docs/av1-spec.pdf (the release commit identified as v1.0.0-errata1). Actual byte length 3824058, git hash-object 7b634be6291a02b090c67066bef477a2d510d465 exactly matched the connector-pinned blob, SHA256 ec44e9fc42c4e5851faa879a1818dcb9014d834bbdd9420ccca7dcea05a3abe9. Temp PDF removed by trap after checking. Identity acquisition gap resolved; no claim of reading the entire PDF or complete normative coverage. Use pinned URL and hash to reproduce; do not switch to working HTML without identity checks.

## D03 independent-stream transfer diagnostic
Job job_01M8NYRBCR00TRA3QTR3QZA8VJ succeeded; executed source and raw stdout in research/d03/duplex-event.py and duplex-event.log. Driver reports 2 async engines. Two independent device buffers, two pinned host buffers, total pinned <=64 MiB. One warmup per variant and five timed runs. Same amount of traffic in both variants: queued H2D and D2H, same stream vs two nonblocking streams. Host monotonic elapsed time includes event completion. Both directions verified against byte patterns after timing. Decimal aggregate GB/s counts both directions; not a single-direction link bandwidth.

|bytes/direction/copy|copies/direction|single stream GB/s|two streams GB/s|ratio|
|---:|---:|---:|---:|---:|
|65536|128|7.206|14.722|2.043|
|1048576|64|11.440|20.717|1.811|
|8388608|16|12.338|21.449|1.739|
|33554432|4|12.464|21.471|1.723|

Separate cross-stream event-order test: 32/32 correct one-MiB producer H2D followed by consumer D2H with cuda driver event/wait ordering. This establishes one simple actual synchronization pattern, not a complete frame scheduler or proof of cross-stream absence of all races. Preserve immutable frame leases until completion; double buffering and independent input/output copies are candidates for later codec evaluation. Real dependency chains may prevent overlap; no AV1 speedup inference.

## D03 matched older Compute Sanitizer
NVIDIA release notes https://docs.nvidia.com/compute-sanitizer/ReleaseNotes/index.html (2025.3 removed Maxwell/Pascal/Volta support); do not assume the available cuda-sanitizer-13-1 package is suitable. No install of CUDA 13 or system software. Official NVIDIA redistrib manifest https://developer.download.nvidia.com/compute/cuda/redist/redistrib_12.4.1.json fetched in job job_01M8NYSY7Z00MWVH2F0R53ZV68. cuda_sanitizer_api linux-x86_64 relative path cuda_sanitizer_api/linux-x86_64/cuda_sanitizer_api-linux-x86_64-12.4.127-archive.tar.xz, expected size 8236716, SHA256 b719c6b2a8cd330ab0e4361e41dda5493946fb7fa0c4b04c8dbd776fadc3b11b. Actual download and hash check succeeded job job_01M8NYTN0H0091W2GFWS7EJ8BS, extracted under existing isolated /home/cc/gpu-av1-nvrtc.zCo0PJ. CLI reports Compute Sanitizer 2024.1.1.0 build 34043715. No driver upgrade, system install, daemon changes or global linker configuration.

Actual job job_01M8NYVXP700PDP17SKFFJ38AJ ran the previously tested nvrtc-sm70.py under four modes (source from pinned research commit 8b4ac99548614a741155f6158ef75645b9d979d8; copied run script SHA256 c480789ba522fd800bf309b86bdd02dd28150b5bdd147508adbeb0e60de6b908). In isolated root set LD_LIBRARY_PATH to root/usr/lib/x86_64-linux-gnu; invoke extracted compute-sanitizer/compute-sanitizer --tool MODE --error-exitcode 99 python3 probe.py, memcheck additionally --leak-check full. Each mode 22s timeout, one after another. Actual results in research/d03/sanitizer-sm70.log:
- memcheck: exit 0; 0 errors, 0 bytes leaked in 0 allocations.
- racecheck: exit 0; 0 hazards displayed (0 errors, 0 warnings).
- initcheck: exit 0; 0 errors.
- synccheck: exit 0; 0 errors.
All four actual runs compiled native CUBIN and PTX, checked 257/257 values for each, rejected unsupported and invalid source as before. Last GPU query reported 0 MiB, transient 12% utilization (no claim of 0% utilization at sample). Probe resources destroyed and job terminal. This is positive toolchain smoke, NOT proof sanitizer detects every injected fault, not a comprehensive sanitizer qualification, not encoding-kernel acceptance. Future G06-B evaluation requires actual candidate kernels, negative controls where appropriate, same-device independent testing, complete logs and no silent fallback. Full nvcc/host C++ build path still open. No GPU encoding algorithm executed, no LLM calls, no candidate modifications.
