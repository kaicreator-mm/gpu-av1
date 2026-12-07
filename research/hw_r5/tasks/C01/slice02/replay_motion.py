"""Replay actual motion records against committed H01/H03 references.
This checks search and predictor/context, not independent full RD decisions.
Run from repository root with compiled historical H01 top2 library.
"""
import argparse
import ctypes
import json
import pathlib
import struct
import sys

sys.path.insert(0, str(pathlib.Path("research/g06h/h03").resolve()))
import mv_contract as mv

p = argparse.ArgumentParser()
p.add_argument("library")
p.add_argument("source", type=pathlib.Path)
p.add_argument("recon", type=pathlib.Path)
p.add_argument("records", type=pathlib.Path)
p.add_argument("width", type=int)
p.add_argument("height", type=int)
p.add_argument("frames", type=int)
a = p.parse_args()
w, h = a.width, a.height
ph = 1088 if h == 1080 else h
frame = w*h*3//2
cols, rows = w//64, ph//64
n = cols*rows
src, recon = a.source.read_bytes(), a.recon.read_bytes()
assert len(src) == len(recon) == frame*a.frames
raw = a.records.read_bytes()
assert len(raw) == (a.frames-1)*n*14*8
records = list(struct.iter_unpack("<14q", raw))
lib = ctypes.CDLL(str(pathlib.Path(a.library).resolve()))
search = lib.search_top2
search.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_int,
                   ctypes.c_int, ctypes.c_int, ctypes.POINTER(ctypes.c_int64)]
search.restype = ctypes.c_int

def pad(b):
    pos = 0
    result = []
    for s in (1, 2, 2):
        pw, vh, hh = w//s, h//s, ph//s
        plane = b[pos:pos+pw*vh]
        pos += len(plane)
        result += [plane, plane[-pw:]*(hh-vh)]
    return b"".join(result)

report = []
for i in range(1, a.frames):
    source = ctypes.create_string_buffer(pad(src[i*frame:(i+1)*frame]))
    reference = ctypes.create_string_buffer(pad(recon[(i-1)*frame:i*frame]))
    result = (ctypes.c_int64*(6*n))()
    assert search(source, reference, w, ph, 16, result) == 0
    committed = {}
    stats = dict(frame=i, blocks=n, search_candidates=0, selected_nonzero=0,
                 joint_zero=0, signed_negative=0, signed_positive=0,
                 drl_present=0, bottom_nonzero=0)
    for j in range(n):
        bx, by, zero, dx, dy, error, count, px, py, num, ctx, drl, sx, sy = records[(i-1)*n+j]
        assert (bx, by) == (j%cols, j//cols)
        assert list(result[j*6:j*6+6]) == [zero, 1, dx, dy, error, count], (i,j,"search")
        info = mv.stack(committed,bx,by,(w,ph),ordered_local=True)
        assert (px*8,py*8) == (info["pred"][1],info["pred"][0]), (i,j,"predictor")
        assert (num,ctx,drl) == (info["num"],info["new_ctx"],info["drl"][0] if info["num"]>1 else 0), (i,j,"context")
        assert (sx,sy) in [(0,0),(dx,dy)]
        vector = (sy*8,sx*8)
        symbols = mv.mode_symbols(info,vector)
        stats["search_candidates"] += count
        if vector != mv.ZERO:
            stats["selected_nonzero"] += 1
            stats["joint_zero"] += int(vector == info["pred"])
            stats["signed_negative"] += sum(x-y < 0 for x,y in zip(vector,info["pred"]))
            stats["signed_positive"] += sum(x-y > 0 for x,y in zip(vector,info["pred"]))
            stats["drl_present"] += int(any(s["field"]=="drl_mode" for s in symbols))
            stats["bottom_nonzero"] += int(by==rows-1)
        committed[(bx,by)] = ("NEWMV" if vector != mv.ZERO else "GLOBALMV",vector)
    report.append(stats)
assert sum(r["selected_nonzero"] for r in report)>0
print(json.dumps(dict(search_exact=True, predictor_context_exact=True, reference_frames=a.frames-1, frames=report),indent=2))
