"""Offline SM70 compiler check of the same combined CUDA source; no device."""
import argparse,hashlib,subprocess,tempfile,re
from pathlib import Path
from encode_cli import cuda_source
PREFIX="""#define __CUDACC__ 1
#define __device__ __attribute__((device))
#define __global__ __attribute__((global))
#define __constant__ __attribute__((constant))
#define __shared__ __attribute__((shared))
#define __forceinline__ __attribute__((always_inline)) inline
#include <__clang_cuda_builtin_vars.h>
__device__ int max(int a,int b){return a>b?a:b;}
__device__ int min(int a,int b){return a<b?a:b;}
"""
def main():
    p=argparse.ArgumentParser();p.add_argument("--compiler",default="clang++");p.add_argument("--output",type=Path)
    a=p.parse_args();source=cuda_source(True)
    with tempfile.TemporaryDirectory(prefix="av1-ptx-") as d:
        d=Path(d);(d/"prefix.h").write_text(PREFIX);(d/"all.cu").write_bytes(source)
        out=d/"all.ptx"
        subprocess.run([a.compiler,"-x","cuda","--cuda-device-only","--cuda-gpu-arch=sm_70","-nocudainc","-nocudalib","-std=c++17","-O2","-Werror","-include",str(d/"prefix.h"),"-S",str(d/"all.cu"),"-o",str(out)],check=True,timeout=35)
        ptx=out.read_bytes()
        entries=re.findall(rb"(?m)^\.visible \.entry (\w+)\(",ptx)
        expected={b"inverse_blocks",b"score",b"reduce",b"coarse32",b"coarse_reduce32",b"fine32",b"predict_fractional",b"propose",b"reconstruct",b"adaptive_score",b"adaptive_frontier",b"adaptive_resident",b"adaptive_resident_pair",b"adaptive_select_recon",b"adaptive_score_small",b"adaptive_frontier_small",b"adaptive_resident_small",b"score_warp",b"coarse32_warp",b"reduce_warp",b"coarse_reduce32_warp",b"fine32_warp",b"predict_fractional_small",b"filter_deblock",b"filter_cdef",b"filter_wiener_h",b"filter_wiener_tile",b"filter_sgr_tile",b"filter_copy_chroma"}
        if set(entries)!=expected:raise RuntimeError("CUDA entry mismatch "+repr(entries))
        if a.output:a.output.write_bytes(ptx)
        print("SM70 OFFLINE PTX",len(ptx),"bytes",hashlib.sha256(ptx).hexdigest())
        print("ENTRIES",*[x.decode() for x in entries])
if __name__=="__main__":main()
