# SVT-AV1 native port demo (research only)

Status: **HOST_END_TO_END_PASS / SM70_KERNEL_COMPILE_PASS / PHYSICAL_CUDA_NOT_RUN**. Not a formal R9 activation, not a speedup claim. Preserve R8 delivery branch unchanged.

## Scope
Use full SVT-AV1 2.3.0 Debian upstream source archive `svt-av1_2.3.0+dfsg.orig.tar.xz` (SHA256 815e88cc539c41b8ebd1a6f362f82ab510147635fc6c3edfa35edcfbed302cd8). Change only three actual HME picture-downsampling callsites in `Source/Lib/Codec/pic_analysis_process.c` using patch_svt.py. If R8_SVT_DEMO_LIB absent, original SVT RTCD-selected path runs. If explicitly selected, failures abort instead of silently falling back. No change to mode decisions, reference structure, rate control, entropy or bitstream syntax.
Bridge uses exact R8 `gav1::Executor` from 022fe401e6a3408eb94302c619d6fcc3bdaa19fc, one persistent worker, bounded single task, private staging, caller-thread commit. CPU computes exact scalar 2x2 filter; optional CUDA backend uses CUDA Driver + NVRTC SM70, persistent worker-owned context/module/buffers, synchronous transfer/launch/readback for this limited proof. **Not yet integrated with R8 full DevicePlanBackend, residency manager or adaptive device selector.** Serializes hook calls; not a scalable performance implementation. CUDA explicit only under external shared/project lease and live admission; the env flag is a caller assertion, not the lease itself. Never enable while foreign GPU tasks run.

## Reproduction
From R8-derived repo root, set DEMO to this directory and WORK to a fresh private temporary directory; use a clean extracted archive and compiler/NASM/CMake/Ninja. On Linux:
```sh
DEMO="$PWD/research/hw_r5/r9/svt-port-demo"
WORK=$(mktemp -d)
cd "$WORK"
curl -fsSL 'https://deb.debian.org/debian/pool/main/s/svt-av1/svt-av1_2.3.0+dfsg.orig.tar.xz' -o svt.tar.xz
echo '815e88cc539c41b8ebd1a6f362f82ab510147635fc6c3edfa35edcfbed302cd8  svt.tar.xz' | sha256sum -c -
mkdir source
tar -xJf svt.tar.xz --strip-components=1 -C source
python3 "$DEMO/patch_svt.py" source
cmake -S source -B build -G Ninja -DCMAKE_BUILD_TYPE=Release -DBUILD_TESTING=OFF -DBUILD_APPS=ON -DENABLE_AVX512=OFF -DSVT_AV1_PGO=OFF
cmake --build build --parallel 2
# From repository root or supply its absolute path:
# g++ -std=c++20 -O2 -Wall -Wextra -Werror -fPIC -shared -pthread -I "$REPO/native/include" "$DEMO/bridge.cpp" "$REPO/native/src/executor.cpp" -ldl -o "$WORK/r8-svt-demo.so"
```
For quicker future demo builds consider `-DCMAKE_INTERPROCEDURAL_OPTIMIZATION=OFF` (not used in actual evidence). Use original SIMD-enabled build in both arms, AVX512 disabled. After bridge compile in WORK, generate synthetic source and run:
```sh
ffmpeg -hide_banner -loglevel error -f lavfi -i testsrc2=size=1920x1080:rate=30 -frames:v 12 -pix_fmt yuv420p -f rawvideo sample.yuv
app=source/Bin/Release/SvtAv1EncApp
env -u R8_SVT_DEMO_LIB "$app" -i sample.yuv -b baseline.ivf -w 1920 -h 1080 -n 12 --fps 30 --preset 10 --crf 36 --lp 2 >base.log 2>&1
R8_SVT_DEMO_LIB="$PWD/r8-svt-demo.so" R8_SVT_DEMO_BACKEND=cpu "$app" -i sample.yuv -b demo.ivf -w 1920 -h 1080 -n 12 --fps 30 --preset 10 --crf 36 --lp 2 >demo.log 2>&1
grep 'R8_SVT_DEMO backend=cpu' demo.log
cmp baseline.ivf demo.ivf
for dec in libdav1d libaom-av1; do
 ffmpeg -hide_banner -loglevel error -c:v "$dec" -i demo.ivf -pix_fmt yuv420p -f rawvideo "decoded-$dec.yuv"
done
cmp decoded-libdav1d.yuv decoded-libaom-av1.yuv
test "$(stat -c%s decoded-libdav1d.yuv)" -eq $((1920*1080*3/2*12))
```

## Actual receipts
- job_01M9TR5T3F006K27DQ2D9JQNY5: downloaded/hashed exact 2.3.0 archive.
- job_01M9TR75R1004JPDVZKSFXHQKR: actual full Release SVT build completed 256/256, terminal rc0, original LTO enabled.
- job_01M9TR8JW1001YNC3N9DP4FWA0: actual bridge C++20 build rc0, SHA256 bridge.cpp 99dc994c414e1e044043315580d0fbfe08a5d931cc59f4181098029828a888eb, executor.cpp 427f8bddf2d8cbf506dcc0349112e0f2fb1ac2d47184536ec676d5df1c85c91b, shared object be22126e0e10f271b4a88ba83ad79be798bb4ccaa6db3c33b6e9ca57a7fe4e1b.
- job_01M9TR9HRS00BXB43JT948M617: CPU scalar independent oracle 4/4, 640x384 step2, 1920x1080 step4, odd69x53 step2 and67x55 step4, padded stride; 192162 outputs, padding canaries exact, unadmitted CUDA refused.
- job_01M9TRJCFN005YCFDB621DDMSF: actual NVRTC 12.8.93 compile compute_70 PTX rc0, 1875 bytes SHA256 841ea1f17c36ed5e78b83b22af1a97f3d03b421b3c2e39f94e29274b9e6439a6; SM70 deprecation warning retained, no GPU context or physical execution.
- job_01M9TRGJX600S8R1NQ6VCNV8KP: actual patched full SVT v2.3.0 encode 1080p30 P10 CRF36 12 frames, original RTCD path vs CPU R8 hook, **30 actual calls/commits**, 1920x1080 and960x540 step2. Same input SHA256 19179ec7054077cfdff1cef6b586dd4c637fa039498acca46cabeb6a652ec413, both IVF exact SHA256 f26b4da239712233bfe181c0f836712ecb070582e95509735d66f364b8319399; libdav1d/libaom decoded YUV exact SHA256 8d5023bca8ce83292f1b15d00c0fdfa0168da245e46020ce2483e44a4195b293, correct12-frame byte extent. No throughput measurement claim.
- V100 readback job_01M9TR2F1000XR7BYMSYV97SJB: 49% sampled utilization, 11389MiB occupied; no GPU dispatch. Offline compiler target SSH attempt job_01M9TRCNVY000GFKT0FFFZ51Y0 rc255 banner timeout. Relay NVRTC download default HTTP index refused by pip job_01M9TRHTP500RP9313XBYGZ9WK; explicit HTTPS PyPI corrected. Initial source-cache inspection failed because cached source lacked .git; selected fresh pinned 2.3.0 source instead of cached 4.3.1. First smoke wait job_01M9TRBS6000D5V4FJ7YZCFHV2 ended before LTO link completed, successful bounded successor above, no duplicate completed encode. Relay only used temporary build/CPU smoke; no persistent binaries or distribution. These are nonholdout synthetic smoke tests.

## Next
Run the exact same complete SVT path with CUDA under real V100 admission; compare output and hook telemetry with CPU/original, then measure end-to-end. A per-call copy/sync HME filter is deliberately not a performance candidate. If physical proof succeeds, select real profiled hotspots and move a larger HME/ME batch with frame residency to the R8 device planner. Preserve original SVT SIMD fallback only as a separately selected route. No competitive claim until matched quality and throughput measurements.
