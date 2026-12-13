"""Reproduce the exact E02 diagnostic source overlay, without modifying shared paths.
Usage: python3 materialize_direct_candidate.py ORIGINAL_SOURCE NEW_OUTPUT_SOURCE
Inputs are the pinned companion research files from this branch; no GPU start.
"""
import hashlib, pathlib, shutil, subprocess, sys

HERE=pathlib.Path(__file__).resolve().parent
INPUTS={
"compact_native_overlay.py":"252bfc2b29f4532bf34ba08916b898e93c1ea8d284140c2560b86155ae08b408",
"compact_chain_pack.cu":"37d80667ce560c44056f4009019163fcf17d9854eaf3099c80a78158d4f22fce",
"compact_restore_simd.hpp":"3482244c7376dbda75dbe5373138da30ce75b92ff14b76e32fde937e53b5e1da",
"compact_simd_overlay.py":"d95d7df73cc181885db9bc8154a67c7ac960f4e07a52d4a111ef3a01ead3dfd5",
"persistent_frame_overlay.py":"51d396fb0a1cad88318d372f3f65c9bc622d924c3ab38ce7f14ad423a36a59a6",
"wide_numeric_overlay.py":"376d16dfec3d77211b43c74ee51915353df39595246030f81403b8f18943b6ab",
"direct_pinned_overlay.py":"ab770601a7e522259d84766017f491351e1f3eb4f1295152d48d27d160e28c05",
}
OUTPUTS={
"native/modules/codec-av1/physical/src/resident_numeric.cpp":"4380b728b60ec9bf166be7526e72ad606940a66d",
"native/modules/codec-av1/physical/src/compact_restore_simd.hpp":"9156ec633192b037345fd8a98b02e883867737bb",
"native/modules/codec-av1/physical/include/gav1/fused_numeric_dispatch.hpp":"bd0dfbb8a218c9d42377b15b3d5c370001452266",
"native/modules/codec-av1/physical/include/gav1/fused_numeric_launch.hpp":"3edfffdebfde3aad0a1f68ba4ca7dc99f32db50a",
"native/modules/codec-av1/physical/include/gav1/resident_numeric.hpp":"83e19c1ff52c98bbad83ece0ec39fd86b78bcb2e",
"native/src/key_encoder.cpp":"2b6a1a57154252fcc8ce9ec05b0fe46f3cbef522",
"native/apps/r8_cli/continuous_reference.hpp":"6a2abbe4c82226aa5329914a32abd6942c5ee7de",
"native/apps/r8_cli/continuous_numeric.hpp":"9bac80628e779dabb6fa03aa5ac31ffac253b566",
"native/modules/codec-av1/integration/r7_cli/main.cpp":"49ccd801c97535e7fd041b1f08b3d30f6c2dd3b8",
}
def blob(b):return hashlib.sha1(b"blob "+str(len(b)).encode()+b"\0"+b).hexdigest()
def main(src,dst):
    src,dst=src.resolve(),dst.resolve()
    if not src.is_dir() or dst.exists() or src in dst.parents or dst in src.parents:raise ValueError("isolated source destination")
    for name,h in INPUTS.items():
        if hashlib.sha256((HERE/name).read_bytes()).hexdigest()!=h:raise ValueError("input identity "+name)
    before={p:blob((src/p).read_bytes()) if (src/p).is_file() else None for p in OUTPUTS}
    shutil.copytree(src,dst,symlinks=True,ignore=shutil.ignore_patterns(".git","__pycache__"))
    def apply(name):subprocess.run([sys.executable,"-B",str(HERE/name),str(dst)],check=True)
    apply("compact_native_overlay.py")
    header=dst/"native/modules/codec-av1/physical/src/compact_restore_simd.hpp"
    if header.exists():raise ValueError("header collision")
    shutil.copyfile(HERE/"compact_restore_simd.hpp",header)
    for name in ("compact_simd_overlay.py","persistent_frame_overlay.py","wide_numeric_overlay.py","direct_pinned_overlay.py"):apply(name)
    for p,h in OUTPUTS.items():
        if blob((dst/p).read_bytes())!=h:raise ValueError("output identity "+p)
        if (blob((src/p).read_bytes()) if (src/p).is_file() else None)!=before[p]:raise ValueError("source changed "+p)
    print("PASS exact candidate outputs="+str(len(OUTPUTS))+" original source unchanged")
if __name__=="__main__":main(pathlib.Path(sys.argv[1]),pathlib.Path(sys.argv[2]))
