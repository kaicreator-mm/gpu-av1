#!/usr/bin/env python3
"""Use actual configured SVT compiler flags and unmodified pinned SAD source.
Add function sections so the diagnostic can link the exact AVX2 HME body
without unrelated encoder objects. No stubs or replacement SAD routines.
"""
import argparse
from pathlib import Path
import shlex
import subprocess
import hashlib

ap=argparse.ArgumentParser()
ap.add_argument("--svt-build",type=Path,required=True)
ap.add_argument("--pinned-source",type=Path,required=True)
ap.add_argument("--output",type=Path,required=True)
a=ap.parse_args()
out=a.output.resolve()
out.mkdir(parents=True,exist_ok=False)
here=Path(__file__).resolve().parent
target="Source/Lib/ASM_AVX2/CMakeFiles/ASM_AVX2.dir/compute_sad_intrin_avx2.c.o"
cmd=shlex.split(subprocess.check_output(["ninja","-t","commands",target],cwd=a.svt_build,text=True).splitlines()[-1])
src=Path(cmd[-1])
original=a.pinned_source/"Source/Lib/ASM_AVX2/compute_sad_intrin_avx2.c"
if src.read_bytes()!=original.read_bytes():
    raise ValueError("upstream AVX2 source mismatch")
print("native_source_sha256="+hashlib.sha256(original.read_bytes()).hexdigest(),flush=True)
args=[]
i=0
while i<len(cmd):
    if cmd[i] in ("-MT","-MF","-o"):
        i+=2
    elif cmd[i] in ("-MD","-MMD"):
        i+=1
    else:
        args.append(cmd[i]);i+=1
obj=out/"native_avx2.o"
subprocess.run(args+["-ffunction-sections","-fdata-sections","-o",str(obj)],cwd=a.svt_build,check=True)
subprocess.run(["g++","-std=c++20","-O3","-Wall","-Wextra","-Werror","-pthread","-Wl,--gc-sections",
                str(here/"benchmark_native_hme.cpp"),str(obj),"-o",str(out/"benchmark_native_hme")],check=True)
