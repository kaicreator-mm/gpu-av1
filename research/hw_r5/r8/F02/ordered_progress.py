"""Observe native ordered spool progress for a bounded paired diagnostic.
Read-only, no GPU context or dispatch. Sampled commit throughput, not GPU occupancy.
The caller must supply exact-current, independently admitted run receipts.
"""
import json,math,sys,time
from pathlib import Path
from statistics import median
FRAME_BYTES=1920*1080*3//2
def need(v,m):
    if not v:raise ValueError(m)

class OrderedProgress:
    def __init__(self,root,frames=360,gop=40):
        need(type(frames) is int and frames==360 and gop==40,"scope")
        self.root=Path(root);self.frames=frames;self.gop=gop;self.samples=[]
        self.inode=None
    def read(self,ns=None):
        # Observe only private ordered output, never individual worker spools.
        candidates=list(self.root.parent.glob(".gav1-r7-*/recon.yuv"))
        if (self.root/"recon.yuv").is_file():candidates.append(self.root/"recon.yuv")
        need(len(candidates)<=1,"ambiguous private output")
        if not candidates:return
        try:s=candidates[0].stat()
        except FileNotFoundError:return # rename during observation
        identity=(s.st_dev,s.st_ino)
        if self.inode is None:self.inode=identity
        need(self.inode==identity,"output identity changed")
        # A GOP is only counted once its entire byte extent is in ordered output.
        completed=min(self.frames,(s.st_size//(self.gop*FRAME_BYTES))*self.gop)
        need(s.st_size<=self.frames*FRAME_BYTES,"extent")
        t=time.monotonic_ns() if ns is None else ns
        need(not self.samples or (t>self.samples[-1][0] and completed>=self.samples[-1][1]),"monotonic progress")
        self.samples.append((t,completed))
    def summary(self):
        return summarize_progress(self.samples,self.frames,self.gop)

def summarize_progress(samples,frames=360,gop=40):
    need(frames==360 and gop==40,"scope")
    need(all(type(t) is int and type(n) is int and t>=0 and 0<=n<=frames and n%gop==0 for t,n in samples),"sample extent")
    need(all(t1<t2 and n1<=n2 for (t1,n1),(t2,n2) in zip(samples,samples[1:])),"monotonic samples")
    # Exclude first and last three GOPs (one three-lane wave each).
    # Report interval bounds; no interpolation through a batched commit.
    a,b=120,240
    def crossing(n):
        for (lo,x),(hi,y) in zip(samples,samples[1:]):
            if x<n<=y:return lo,hi
        return None
    x,y=crossing(a),crossing(b)
    r=dict(kind="ordered_output_commit_throughput",window_frames=b-a,first_boundary=a,last_boundary=b,full_output_observed=bool(samples and samples[-1][1]==frames),steady_fps=None,lower_fps=None,upper_fps=None,formal_authority=False)
    if not x or not y or not r["full_output_observed"]:
        return dict(r,status="HOLD",reason="missing observed boundary or completion")
    lower_ns=y[0]-x[1];upper_ns=y[1]-x[0]
    if lower_ns<=0 or upper_ns<=0:
        return dict(r,status="HOLD",reason="coalesced or unresolved commit timing")
    lo=(b-a)*1e9/upper_ns;hi=(b-a)*1e9/lower_ns
    # At most 10% bracket width relative to conservative lower estimate.
    if hi/lo>1.10:return dict(r,status="HOLD",reason="sampling uncertainty too large",lower_fps=lo,upper_fps=hi)
    return dict(r,status="OBSERVED",steady_fps=(b-a)*2e9/(lower_ns+upper_ns),lower_fps=lo,upper_fps=hi,first_crossing_ns=x,last_crossing_ns=y)

def self_test():
    # Two boundaries separated by 2 seconds, 20 ms observation intervals.
    s=[(0,0),(980_000_000,80),(1_000_000_000,120),(2_980_000_000,200),(3_000_000_000,240),(4_000_000_000,360)]
    a=summarize_progress(s);need(a["status"]=="OBSERVED" and abs(a["steady_fps"]-60)<1e-9 and a["lower_fps"]<60<a["upper_fps"],"normal interval")
    need(summarize_progress(s[:-1])["status"]=="HOLD","incomplete")
    need(summarize_progress([(0,0),(1,240),(2,360)])["status"]=="HOLD","coalesced")
    need(summarize_progress([(0,0),(1_000_000_000,120),(2_000_000_000,200),(3_000_000_000,240),(4_000_000_000,360)])["status"]=="HOLD","uncertainty")
    for bad in [[(0,40),(1,0)],[(1,0),(1,40)],[(0,41)],[(0,400)]]:
        try:summarize_progress(bad)
        except ValueError:continue
        raise AssertionError("accepted malformed samples")
    import tempfile
    with tempfile.TemporaryDirectory() as d:
        p=Path(d);stage=p/".gav1-r7-test";stage.mkdir();r=stage/"recon.yuv"
        with r.open("wb") as f:f.truncate(120*FRAME_BYTES)
        obs=OrderedProgress(p/"encode");obs.read(1);stage.rename(p/"encode");obs.read(2)
        need(obs.samples==[(1,120),(2,120)],"rename identity")
        stage.mkdir();(stage/"recon.yuv").touch()
        try:obs.read(3)
        except ValueError:pass
        else:raise AssertionError("ambiguous output accepted")
    print("PASS 10 ordered commit timing contracts; no physical dispatch")
if __name__=="__main__":
    need(sys.argv[1:]==["--self-test"],"self-test only")
    self_test()
