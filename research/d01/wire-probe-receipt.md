# D01 local reference-wire preparation
2026-11-30. ChatGPT local Linux execution environment (not V100). Frozen G06-A #9 untouched. No implementation of candidate encoder or normative decoder. Developer-only diagnostic, not independent Oracle or conformance proof. Existing system FFmpeg 7.1.5-0+deb13u1 (SHA256 e8a8d46f5225f3062cec7c07fb145d58ae73c603cb740dcd5bad34bfb54e455a), ffprobe SHA256 cefc5f81c0b18429cdbf8fa5a89e1e9c759235e10f93f9b329ff1b2fdff26f46; Python 3.13.5. Existing GCC/G++, CMake, Ninja detected, no NVCC. Actual scripts tested locally; GitHub readback blob identity matched local git hash-object:
- wire_probe.py blob 04d195a7d0ccbe746d523d38d0ee82d126f2f01f SHA256 46dc01235b6ed32aec580062e995f68ef3d2a8aaa35ab2e41eca8604dc1ce0ee
- test_wire_probe.py blob a0b0a74246e3b03983c265f1bff8e271d46b315c SHA256 6da33e50dc95d976afb1df1bc48b4c154f038f3e249a746a91020005faa2b807

## Reproduction
From a fresh working directory containing both scripts:
```sh
ffmpeg -hide_banner -v error -f lavfi -i testsrc2=size=320x180:rate=30 -frames:v 12 -pix_fmt yuv420p -c:v libaom-av1 -cpu-used 8 -crf 35 -g 1 -lag-in-frames 0 -f ivf -y intra.ivf
ffmpeg -hide_banner -v error -f lavfi -i testsrc2=size=320x180:rate=30 -frames:v 12 -pix_fmt yuv420p -c:v libaom-av1 -cpu-used 8 -crf 35 -g 64 -lag-in-frames 0 -auto-alt-ref 0 -f ivf -y inter.ivf
python3 -m py_compile wire_probe.py test_wire_probe.py
python3 wire_probe.py intra.ivf > intra.json
python3 wire_probe.py inter.ivf > inter.json
python3 test_wire_probe.py
for p in intra inter; do
  ffprobe -v error -select_streams v:0 -show_entries frame=key_frame,pict_type -of csv=p=0 "$p.ivf" | sort | uniq -c
  for d in libdav1d libaom-av1; do
    ffmpeg -hide_banner -v error -c:v "$d" -i "$p.ivf" -pix_fmt yuv420p -f rawvideo -y "$p.$d.yuv"
  done
  cmp "$p.libdav1d.yuv" "$p.libaom-av1.yuv" || exit 1
  sha256sum "$p.ivf" "$p.libdav1d.yuv"
done
```

## Actual result
WIRE_PROBE_DEV_PASS positive_streams=2 leb_boundaries=3 rejection_cases=20.
- intra: 17864 bytes; IVF SHA256 c1d963d0a0a257582c467d94edba3d57128d83595c907ceca901662ebb38413b; 12 packets, 12 temporal delimiters, 12 sequence headers, 12 frame OBUs; ffprobe 12 I/key frames. Both decoders output 1036800 bytes, equal byte-for-byte, SHA256 9199863a9d093b9e03a9897b1248592a9da2309517c05274a4fff2cb1a26ec2f.
- inter: 15278 bytes; IVF SHA256 9083a0ee97c007df25307f8c0ee64008912751f13d43fea472ac23ee35e4d0c2; 12 packets, 12 temporal delimiters, 1 sequence header, 12 frame OBUs; ffprobe 1 I/key + 11 P frames. Both decoders output 1036800 bytes, byte-equal, SHA256 7522df8255425718e2fc8dc46d159d5d3ed8da708bf7bc4bd0c41f5ca948ca91.
- Both diagnostic streams have profile 0, still_picture=0 and reduced_still_picture_header=0 in each detected sequence header. Confirmed multiframe video header path in actual external bitstreams. This checks only first five sequence bits, not full profile/chroma/level constraints or header equivalence.
- Syntax guard checks bounded file (16 MiB), IVF v0 AV01 header and known positive packet count <=1024, increasing timestamps, bounded packet sizes, OBU reserved bits, supported OBU types, no extension, explicit size, LEB128 boundaries and payload lengths. A number of restrictions are intentionally narrower than AV1; reject OUT_OF_SCOPE is not a normative invalidity assertion. Header order, all conditional fields, payload validity, decoder model and actual reconstruction remain outside diagnostic. No decoder substitute. Actual local generated binaries not committed; recipes/hashes and verified script blobs are retained. Output hashes may differ across encoder versions or host settings. No V100 task, external LLM, code import, or G06-B admission.
