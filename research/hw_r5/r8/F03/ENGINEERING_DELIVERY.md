# HW-R5 R8 native engineering delivery candidate

**Internal engineering only; not competitive-quality or production qualified.**
Scope: ENGINEERING_SCOPE_AMENDMENT.json (Owner #28/7701749751, focused acceptance pending).
Competitive quality and unchanged formal B00/holdout obligations: #188. Legacy full-motion research: #187.
The original R8 DAG remains immutable and the 12-node engineering order is preserved.

## Build (Linux, SM70 V100)

From the exact repository root, with CMake >=3.20, C/C++20 compiler, OpenMP, Python 3 at build time and the inherited CUDA 12.x NVRTC SM70 toolchain:

```sh
cmake -S native/modules/codec-av1/integration/r7_cli -B build/r8-native \
  -DCMAKE_BUILD_TYPE=Release \
  -DGAV1_R8_RESIDENT_DIAGNOSTIC=ON -DGAV1_R8_OWNER_RASTER=ON
cmake --build build/r8-native --parallel 4 --target gpu-av1-native
c++ -x c++ -std=c++17 -O3 -fPIC -shared -fopenmp \
  research/g06e/inverse.cu research/g06g/native/analysis.cpp \
  -o build/r8-native/native.so
# Expose the installed NVRTC 12.x libraries via LD_LIBRARY_PATH if necessary.
python3 research/hw_r5/r8/F03/build_extended_cubin.py build/r8-native/extended-q.cubin
build/r8-native/gpu-av1-native --help
```

CMake verifies the SHA-256 of the checked-in compressed generated source tables, extracts them to the build directory, and verifies the four individual include identities. No external network or previous research-directory asset is needed to build the quantizer. The source includes the legacy inverse entry and the explicit-Q sibling; same-source NVRTC compilations need not be byte-identical: record the actual cubin hash and validate its behavior on the target. The CPU algorithm library rebuild on the V100 host was byte-identical to the inherited pinned library. Python is not in the native encode hot path.

## Explicit CLI

Inputs are admitted raw 8-bit YUV420p, 30 fps, exact byte extent, 640x384 or 1920x1080. Output directory must not exist. Frames 2..720, GOP 2..120, lanes within admitted physical CPU and GOP resources. Use 12 of the actual source's frames, not an arbitrary larger file.

```sh
taskset -c 0 build/r8-native/gpu-av1-native encode-declared-gop-q-stream \
  "$PWD/build/r8-native/native.so" /absolute/input-12.yuv \
  /absolute/output-cpu 12 1920 1080 1 4 208
```

For the explicit SM70 GPU route, under the existing shared V100/project lease and fresh host/device admission (one physical CPU per lane, e.g. finite one-core CPU cgroup quota for a one-lane run), use:

```sh
build/r8-native/gpu-av1-native encode-numeric-gop-wide-q-stream \
  "$PWD/build/r8-native/native.so" /absolute/input-12.yuv \
  /absolute/output-gpu 12 1920 1080 1 4 \
  "$PWD/build/r8-native/extended-q.cubin" 208
```

The command does not itself grant access to a busy GPU. Use the existing guarded panel/service pattern and release device immediately on failure or completion; do not preempt other tasks. The historical Q208 command remains available. Explicit Q values: 8,32,56,80,104,128,152,176,192,208,232,252. Q128..208 uses the selected GPU I/P provider; other values explicitly use CPU keyframe and GPU inter frames. No hidden fallback. Metrics separate CPU key and GPU frame ownership. Output is ordered IVF and visible YUV reconstruction plus diagnostic metrics. Decode with independent libdav1d and libaom; require decoded reconstruction equality and verify frame count/ordering.

## Limits and evidence

- Fixed GLOBALMV and sparse coefficient candidate scope, not a general-purpose production-quality AV1 encoder.
- Packet and compression guards remain enforced; arbitrary content/Q combinations can refuse before final output. No claim of universal rate control or unrestricted geometry.
- Real short same-source Q grid and low-Q bounded-RD evidence: #177/7701443291. Native best 34.787534 dB vs nonformal same-source SVT P10 CRF52 41.270569 dB at lower payload. Nonmonotonic low-Q; no formal BD-rate, competitive throughput or sealed holdout claim.
- Retained native long Q208 evidence: 720 ordered frames, 13.293 service FPS, strict swap0; matched 360-frame capacity and native CPU/GPU comparisons in F01/F02. These are historical exact-build evidence, not a new-candidate speed claim.
- No default promotion, distribution, formal matrix/holdout use, or separate full-motion qualification.
- Final integrated-build/physical receipts and F04/F05 dispositions are recorded in #177/#178/#179 and #28. No terminal acceptance until the applicable independent gate is signed.
