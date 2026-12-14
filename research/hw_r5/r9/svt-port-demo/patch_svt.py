#!/usr/bin/env python3
"""Patch only three actual SVT-AV1 2.3.0 HME downsample callsites."""
from pathlib import Path
import sys
p=Path(sys.argv[1])/"Source/Lib/Codec/pic_analysis_process.c"
s=p.read_text()
needle="void svt_aom_downsample_filtering_input_picture("
assert s.count(needle)==1 and "r8_demo_downsample" not in s
start=s.index(needle)
end=s.index("\n}",start)+2
body=s[start:end]
assert body.count("downsample_2d(")==3
shim=r'''
#include <dlfcn.h>
#include <pthread.h>
#include <stdio.h>
typedef int (*r8_downsample_fn)(const uint8_t*,uint32_t,uint32_t,uint32_t,uint8_t*,uint32_t,uint32_t);
static r8_downsample_fn r8_demo_fn;
static pthread_once_t r8_demo_once = PTHREAD_ONCE_INIT;
static void r8_demo_init(void) {
    const char *p = getenv("R8_SVT_DEMO_LIB");
    if (!p || !*p) return;
    void *h = dlopen(p, RTLD_NOW | RTLD_LOCAL);
    if (!h) { fprintf(stderr,"R8 demo dlopen: %s\n",dlerror()); abort(); }
    r8_demo_fn = (r8_downsample_fn)dlsym(h,"r8_svt_downsample");
    if (!r8_demo_fn) { fprintf(stderr,"R8 demo symbol missing\n"); abort(); }
}
static void r8_demo_downsample(uint8_t *src,uint32_t stride,uint32_t w,uint32_t h,
                              uint8_t *dst,uint32_t ds,uint32_t step) {
    pthread_once(&r8_demo_once,r8_demo_init);
    if (!r8_demo_fn) { downsample_2d(src,stride,w,h,dst,ds,step); return; }
    if (r8_demo_fn(src,stride,w,h,dst,ds,step) != 0) {
        fprintf(stderr,"R8 demo explicit backend failed (no silent fallback)\n"); abort();
    }
}
'''
p.write_text(s[:start]+shim.lstrip("\n")+"\n"+body.replace("downsample_2d(","r8_demo_downsample(")+s[end:])
