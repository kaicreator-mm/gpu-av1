"""B00 diagnostic BD-rate: PCHIP integration of log payload rate vs PSNR.
No extrapolation, implicit point dropping, anchor selection or threshold approval.
"""
import math
from bisect import bisect_right

def need(ok, message):
    if not ok:
        raise ValueError(message)

def curve(points):
    need(len(points) >= 4, "at least four points")
    for p in points:
        need(len(p) == 2 and all(type(v) in (float,int) and math.isfinite(v) for v in p),
             "finite numeric PSNR/rate")
        need(p[0] >= 0 and p[1] > 0, "positive rate and nonnegative PSNR")
    rows = sorted(points)
    x = [p[0] for p in rows]
    y = [math.log(p[1]) for p in rows]
    need(all(b>a for a,b in zip(x,x[1:])), "duplicate PSNR")
    need(all(b>a for a,b in zip(y,y[1:])), "nonmonotonic rate")
    h = [b-a for a,b in zip(x,x[1:])]
    delta = [(b-a)/step for a,b,step in zip(y,y[1:],h)]
    def end(h0,h1,d0,d1):
        d = ((2*h0+h1)*d0-h0*d1)/(h0+h1)
        if d*d0 <= 0:
            return 0.0
        if d0*d1 < 0 and abs(d)>3*abs(d0):
            return 3*d0
        return d
    m = [end(h[0],h[1],delta[0],delta[1])]
    for i in range(1,len(x)-1):
        a,b = delta[i-1:i+1]
        w1,w2 = 2*h[i]+h[i-1],h[i]+2*h[i-1]
        m.append((w1+w2)/(w1/a+w2/b))
    m.append(end(h[-1],h[-2],delta[-1],delta[-2]))
    return x,y,m

def integral(c,lo,hi):
    x,y,m = c
    need(x[0] <= lo < hi <= x[-1], "no extrapolation")
    total = 0.0
    for i in range(max(0,bisect_right(x,lo)-1),len(x)-1):
        left,right = max(lo,x[i]),min(hi,x[i+1])
        if right <= left:
            continue
        h = x[i+1]-x[i]
        a,b = y[i],h*m[i]
        cc = 3*(y[i+1]-y[i])-h*(2*m[i]+m[i+1])
        d = 2*(y[i]-y[i+1])+h*(m[i]+m[i+1])
        def primitive(t):
            return t*(a+t*(b/2+t*(cc/3+t*d/4)))
        total += h*(primitive((right-x[i])/h)-primitive((left-x[i])/h))
    return total

def bd_rate(anchor,candidate):
    a,b = curve(anchor),curve(candidate)
    lo,hi = max(a[0][0],b[0][0]),min(a[0][-1],b[0][-1])
    need(hi > lo, "no common PSNR interval")
    # Frozen draft requires >=4 monotonic overlapping quality points.
    counts = [sum(lo <= x <= hi for x in c[0]) for c in (a,b)]
    need(min(counts) >= 4, "fewer than four points per curve in common interval")
    exponent = (integral(b,lo,hi)-integral(a,lo,hi))/(hi-lo)
    need(math.isfinite(exponent) and exponent < 709, "nonfinite rate ratio")
    return dict(status="DIAGNOSTIC_ONLY", method="PCHIP_LOG_PAYLOAD_RATE",
                bd_rate_pct=100*math.expm1(exponent), common_psnr_db=[lo,hi],
                overlap_points=counts, product_qualified=False)

def compare_summary(summary,anchor_arm,candidate_arm):
    """Per-family diagnostic from the bounded comparator aggregation."""
    need(summary["status"]=="DIAGNOSTIC_AGGREGATION_ONLY","summary scope")
    need(anchor_arm != candidate_arm,"distinct arms")
    families = {}
    for p in summary["points"]:
        if p["arm"] in (anchor_arm,candidate_arm):
            by_arm=families.setdefault(p["family"],{}).setdefault(p["arm"],{})
            need(p["crf"] not in by_arm,"duplicate operating point")
            need(p["replicates"]==3,"replicate count")
            by_arm[p["crf"]]=(p["metrics"]["psnr_db"]["median"],
                             p["metrics"]["payload_bps"]["median"])
    need(len(families)==summary["independent_families"] and len(families)>=2,"family coverage")
    results=[]
    for family,arms in sorted(families.items()):
        need(set(arms)=={anchor_arm,candidate_arm},"missing arm")
        need(all(set(p)=={28,36,44,52} for p in arms.values()),"missing frozen CRF point")
        results.append(dict(family=family,**bd_rate(list(arms[anchor_arm].values()),
                                                   list(arms[candidate_arm].values()))))
    return dict(status="DIAGNOSTIC_ONLY",anchor_arm=anchor_arm,candidate_arm=candidate_arm,
                families=results, product_qualified=False)
