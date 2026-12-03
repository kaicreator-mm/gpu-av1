# Runnable bounded aligned-HD hybrid codec

Implementation-first rules in #1/#28. Source 6739396634db1abf08e588263a6e9dbe605221a0 / 2935ed5abf163e215bebb9f8335e0b5cd2497253, evidence commit 95fd197cd4df3bd4dffc43c548cde7f4fbbdbc51 / 6160062311e7fa0bc51164f887503e940f50fe9c. This is an executable restricted research codec, not full AV1 production encoder.

## Run

Prepare the pinned CDF file as in prior stages. Input raw planar 8-bit YUV420, 30 fps; explicit 640x384 (2–8 frames) or 1920x1088 (2–4 frames). Fixed Q128, SB64, single LAST, sparse DC/AC and even integer motion. No true 1920x1080 partial edge handling. CLI compiles native libraries and, on GPU, NVRTC SM70; fresh output directory. Example CPU:

    OMP_PROC_BIND=true OMP_PLACES=cores OMP_NUM_THREADS=1 taskset -c 0 python3 research/g06i/encode_cli.py --input /path/input.yuv --geometry 640x384 --keys 0,4 --out-dir /path/new-output

GPU on idle V100 host: use existing NVRTC 12.4 library path and bounded systemd scope:

    systemd-run --user --wait --pipe --collect -p MemoryMax=2147483648 -p MemorySwapMax=0 -p RuntimeMaxSec=120s -p KillMode=control-group -p TimeoutStopSec=1s --setenv="LD_LIBRARY_PATH=$LD_LIBRARY_PATH" --setenv=OMP_PROC_BIND=true --setenv=OMP_PLACES=cores --setenv=OMP_NUM_THREADS=1 taskset -c 0 python3 research/g06i/encode_cli.py --gpu --input /path/input.yuv --geometry 1920x1088 --keys 0 --out-dir /path/new-output

Output IVF, reconstructed YUV and report after successful complete encode and GPU cleanup. CLI default explicit fused anchor; --legacy-anchor retains comparator. Public CLI entry compiled; its underlying execute/build functions exercised by actual tests, no separate full CLI invocation claimed. Actual test runner uses same bounded invocation with research/g06i/test_v100.py --case hd or continuous --work-dir /path/fresh.

## Implementation and preflight

Native inter_anchor uses same choose_inter/project_ac C++ functions, byte inputs, exact clipped reconstruction and internal SSE check, one combined call, no silent fallback on failure. Motion candidate count equivalent closed form. ResidentMotion geometry HD and bounded batch count up to7 at 640x384, <=3 HD. Preflight job job_01M8YYNRH400Y642P1NJYT0CH4 PASS 24 direct anchor comparisons, 640x384 two-frame full fast/legacy decisions, IVF and reconstruction exact (755efd52483fb24ed9b42deb0a7aae63c2851b8d42e1cdfeacc175e6fdc46dd9 / ec5772c3c2431ca53b7c6bb41eb935320466d4718991b60db4b3bbc8de0f0534), 4660.074/3099.115ms single pair on jump CPU, not a statistical speed result. Native library eab6dd58feec9cd50a33ad80ae8793b56daf403f8cc79f84458c1a0994acacbf.

## Physical V100 results

V100-SXM2-16GB CPU0 single-core native comparator, both use fused anchor. Same-host one pair per case. Prior exact actual bytes/reconstruction checked, all selected motion result hashes and full ledgers equal. Archived actual IVF byte-for-byte cmp to prior independently external-decoded CPU streams. No separate decoder rerun on V100; reuse exact prior dual decoder evidence. Source CDF SHA256 306955897927e5e74da97be6d3da5126cda2e73ff96bea542e1aaad4fe6f0b70. Physical native SHA256 8ae54551ae940a3c47dcecf52ce2a3b8be3e3180575762e687f6a1ae073d8d6e, motion 4a929ff0a0582f390768fec5be5d655bd8922b17f68814d9030c8f9110e616fe, CUBIN 9ee1b79d678d275c7baa2bace88b8d205a81132c2756e1a299b7d4f6913f3e15. Each case 24 native anchor checks.

- HD actual I/P: service run-p201487-i142887 success, job job_01M8YYPZ9500Y7E26XYAGJB5Y6 (whole job failed on subsequent continuous idle precheck, HD completed). CPU/GPU wall 10904.636/10768.707ms; search164.504/13.212ms, device+scratch82934160B, 2 launches, successful cleanup, service24.332s peak121.9M zero swap. Original IVF031b82cd7bf20bf4366f2ff662ce4dd72247ef67b28c2d56afdc660be5e6a302; recon78e44c1dcb6f2d52c8ae095a0b8fd126b3d603c2f77bc6d038ed18c0e7677607. Raw report SHA256 64d6f481ad73135b51bef0b0794a1b38540883d8a230e800305fa68da771d92b.
- Continuous first attempt refused because GPU utilization6%, no active process and 0MiB; no CUDA work. Rechecked idle (0%,0MiB) and ran only continuous. Retry job job_01M8YYSAY300SRV01SJRJH10HV success, service run-p201764-i190385 success, 8 frames I/P/P/P/I/P/P/P, six searches,12 launches same context, CPU/GPU wall5118.091/5081.080ms; search15.830–15.909/1.458–1.606ms, device+scratch9756960B; service12.331s peak71.2M zero swap. IVF36dc84898badadae0817a57d7e62116ab79dcf65355fd3514e933906c4fbb3bd recon f507c26337cc3106371c582e43984dc52d95e2f5c0381f755e957a85c13c87cf. Raw report SHA256 9e8682e8cab255dd6668c8356af9e98b8ef85abd905645efd6b2001beffda48c. Both completed contexts destroyed; after snapshot0%3MiB no apps; final query6%0MiB no apps (transient utilization sample, not a claim of 0% final). No unrelated process touched.
- Evidence in results/resident/{hd,continuous}/, actual file hashes confirmed. Search acceleration substantial but whole codec essentially unchanged (single paired observations; no population throughput or multicore claim). Next work actual native 1080 boundary support, native residual hot path/vectorized analysis, real-corpus D02 and continuous streaming. Not complete production code; no main merge or additional approval gate.
