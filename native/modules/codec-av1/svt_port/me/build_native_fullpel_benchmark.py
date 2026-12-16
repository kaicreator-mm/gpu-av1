#!/usr/bin/env python3
"""Build pinned SVT AVX2/SSE4.1 Fullpel replay, retaining configured flags."""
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
objs=[]
for kind,name in [("ASM_AVX2","compute_sad_intrin_avx2.c"),("ASM_SSE4_1","compute_sad_intrin_sse4_1.c")]:
    target=f"Source/Lib/{kind}/CMakeFiles/{kind}.dir/{name}.o"
    cmd=shlex.split(subprocess.check_output(["ninja","-t","commands",target],cwd=a.svt_build,text=True).splitlines()[-1])
    original=a.pinned_source/"Source/Lib"/kind/name
    if Path(cmd[-1]).read_bytes()!=original.read_bytes():
        raise ValueError("upstream source mismatch")
    print(name+" sha256="+hashlib.sha256(original.read_bytes()).hexdigest(),flush=True)
    args=[];i=0
    while i<len(cmd):
        if cmd[i] in ("-MT","-MF","-o"):
            i+=2
        elif cmd[i] in ("-MD","-MMD"):
            i+=1
        else:
            args.append(cmd[i]);i+=1
    obj=out/(kind+".o")
    subprocess.run(args+["-ffunction-sections","-fdata-sections","-o",str(obj)],cwd=a.svt_build,check=True)
    objs.append(str(obj))
subprocess.run(["g++","-std=c++20","-O3","-Wall","-Wextra","-Werror","-pthread","-Wl,--gc-sections",str(here/"benchmark_native_fullpel.cpp"),*objs,"-o",str(out/"benchmark_native_fullpel")],check=True)
