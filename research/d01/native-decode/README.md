# Native reference decoder comparison preparation
2026-11-30. Actual local ChatGPT Linux x86_64 environment. D01/D03 diagnostic tooling only; no candidate encoder implementation, no G06-B admission, no independent Oracle qualification. Uses existing libaom 3.12.1 and dav1d 1.5.1 via public C APIs; no copied third-party code. Dynamic linking, distribution license/compliance for future shipped products remains separate.
 
Build and reproduce (CMake 3.31.6, Ninja 1.12.1, GCC 14.2.0, Clang 17.0.0, FFmpeg 7.1.5):
```sh
cmake -S . -B build-gcc -G Ninja -DCMAKE_BUILD_TYPE=Release
cmake --build build-gcc
python3 test_native.py build-gcc/native_decode_probe
cmake -S . -B build-clang -G Ninja -DCMAKE_BUILD_TYPE=Debug -DCMAKE_CXX_COMPILER=clang++ -DPROBE_SANITIZE=ON
cmake --build build-clang
python3 test_native.py build-clang/native_decode_probe
```
The script generates five small reference streams in a temporary directory, decodes them with FFmpeg/dav1d to form an open diagnostic comparison, and invokes direct native APIs. The same two final runs passed, their stdout logs byte-identical. 5 streams, 36 visible frames per build, 9 expected rejections per build (6 envelope/profile errors, 3 expected reconstruction mismatch/size checks). ASan+UBSan wrapper run with leak detection and halt-on-error, no reported sanitizer finding in these cases. Both builds use warnings-as-errors; Python syntax check passed. Shared decoder libraries were not rebuilt with sanitizers. Not fuzz-tested and not an untrusted-media sandbox.
 
Source SHA256:
- CMakeLists.txt fe7ed0fd49a4f5ff5745ada7eaf02f0e09857d69d7b64df2bb323ace2d459784
- native_decode_probe.cpp 349ef1e289932cfb73457abf5d2dfda4b492e666d77485e90dd5d583a67b3011
- test_native.py 812a313b3e0dece20357bdb8e3901449e55c0a55c0d99f7b340e033dca685ee0
Actual GitHub readback blobs equal local git hash-object for all three. GCC binary SHA256 7d3b54bf56eef05ba6177139ddec0faa55ca073a208569cc77a883625a25e1d7; Clang sanitizer binary 78b6c3c57be0e076804840692e40525bd611feba1e36f172c91b28a3aadbb38b. Actual both logs SHA256 594520e707dfb430978d51545754a02cae6fa5fd4e76042e51c844197929d6d3; test-results.log retains stdout. libaom.so.3 SHA256 85a81615a4994aa59be5795aecd60b4146926ef2c0e88812d2f38aa8e91f894f, libdav1d.so.7 SHA256 1d7a4182344230d5f4cf9f58bf4485da2801c411e9c9fd6d8471460c75ae8fbf.
 
Usage: native_decode_probe INPUT.ivf [EXPECTED.yuv]. Compares visible Y/U/V plane rows excluding stride padding, requires same count and even dimensions, positive increasing packet timestamps and bounded input. With expected raw reconstruction, compares every byte and rejects missing/extra bytes or mismatch. Without expected input only decoder agreement, not internal reconstruction equality. The public expected output here comes from an existing decoder, not independent normative expected results. Restricted diagnostic cap 16 MiB IVF, 64 packets, even 16..1920 x 16..1080, 128 MiB stored decoded samples per decoder, positive strides. Output count equals packet count, so hidden/show-existing or multilayer cases may be unsupported; no full OBU or level/metadata/PTS validation. Decoder internal memory/time not fully bounded by wrapper caps, use trusted inputs and external process isolation before any adversarial media testing. No system installation, no V100 job, no external LLM. Frozen #9 candidate unchanged.
