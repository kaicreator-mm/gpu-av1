# D02 CPU RD pilot, 2026-11-30
Separate preparation branch, not G06-A acceptance or production performance. Actual V100 host CPU, existing FFmpeg binary, job job_01M8NTWZSK00E6WJV6V6ZY75NE terminal succeeded. Source and raw log preserved as rd-pilot.py/log from actual command and stdout. No GPU kernel used. Temporary inputs/outputs removed by TemporaryDirectory.
Input testsrc2 640x360 YUV420p, 60 frames, 30 fps, raw SHA256 839c00e899d6c2dc9f2cb8f2cec287e8abec68c8b75b8b1558f1b70b46c243fd. FFmpeg binary SHA256 bdf6aabffdba7411edff8d36c389d695257fcdf823d196020176e117612862f6. SVT preset 8/10, CRF 25/32/39/46, lp=2 (level of parallelism, not exact CPU affinity), default prediction structure, IVF output. One warmup per point +3 timed subprocess wall runs (24 timed encodes, 8 warmups). All three hashes identical per point; both libdav1d/libaom-av1 decoded outputs same expected byte length and same hash for all eight points. PSNR and SSIM measured against original raw frames using FFmpeg filters; complete per-plane metrics and times in log. No encoder reconstruction comparison or general conformance. 
|Preset|CRF|median FPS|IVF bytes|PSNR avg dB|SSIM all|
|---:|---:|---:|---:|---:|---:|
|8|25|103.15|258885|49.831|.998069|
|8|32|103.59|195253|46.125|.996323|
|8|39|106.05|124235|42.129|.992143|
|8|46|103.04|65504|39.103|.986139|
|10|25|215.31|297396|48.067|.996643|
|10|32|221.77|220294|44.939|.994511|
|10|39|229.86|142186|41.396|.990058|
|10|46|226.78|76934|38.281|.983156|

Diagnostic same-quality interpolation: common PSNR average interval [39.103463,48.067427] dB. Piecewise linear interpolate log(IVF bytes) and log(median FPS) versus PSNR, no extrapolation. Equal duration => byte ratio is container-inclusive bitrate ratio. At 40/43/46 dB, preset10/preset8 FPS ratio 2.199/2.144/2.118 and byte ratio 1.364/1.264/1.267 respectively. This illustrates that throughput advantage must be judged with size/quality tradeoff. Not BD-rate or BD-speed, not statistically representative, no GPU comparison. Single short synthetic clip, unpinned dynamic libraries, no calibrated power/affinity/isolation, no natural video corpus, no VMAF. Full D02 remains open. Avoid comparing different CRF or preset as if same RD.
