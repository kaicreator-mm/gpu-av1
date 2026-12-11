import math,unittest
from bd_rate import bd_rate,curve,integral,compare_summary
class TestBD(unittest.TestCase):
    def test_scale(self):
        a=[(x,math.exp(x/3)) for x in (30,31,33,36)]
        for factor in (1,1.05,.8,2):
            b=[(x,y*factor) for x,y in a]
            self.assertAlmostEqual(bd_rate(a,b)["bd_rate_pct"],100*(factor-1),places=9)
        self.assertEqual(bd_rate(a,a)["overlap_points"],[4,4])
    def test_integral(self):
        a=curve([(x,math.exp(2*x+1)) for x in (0,1,2,4)])
        self.assertAlmostEqual(integral(a,.5,3.5),15,places=10)
        for lo,hi in ((-1,3),(1,5),(2,2)):
            with self.assertRaises(ValueError):integral(a,lo,hi)
    def test_nonlinear_reciprocal(self):
        a=[(30,100),(31,120),(34,230),(36,400)]
        b=[(30,110),(31,125),(34,250),(36,440)]
        ab=bd_rate(a,b)["bd_rate_pct"]/100+1
        ba=bd_rate(b,a)["bd_rate_pct"]/100+1
        self.assertAlmostEqual(ab*ba,1,places=12)
    def test_fail_closed(self):
        a=[(30,100),(31,150),(32,200),(33,300)]
        for b in (a[:3],[(x+1,y) for x,y in a],[(x+10,y) for x,y in a],
                  [(30,100),(30,110),(32,200),(33,300)],
                  [(30,100),(31,90),(32,200),(33,300)],
                  [(30,0),*a[1:]],[(30,float("inf")),*a[1:]]):
            with self.assertRaises(ValueError):bd_rate(a,b)
    def test_summary(self):
        points=[]
        for family in ("a","b"):
            for arm,f in (("svt-p10",1),("aom-good8",1.1)):
                for crf,q,r in zip((28,36,44,52),(36,34,32,30),(400,300,200,100)):
                    points.append(dict(family=family,arm=arm,crf=crf,replicates=3,
                        metrics=dict(psnr_db=dict(median=q),payload_bps=dict(median=r*f))))
        s=dict(status="DIAGNOSTIC_AGGREGATION_ONLY",independent_families=2,points=points)
        r=compare_summary(s,"svt-p10","aom-good8")
        self.assertEqual(len(r["families"]),2)
        self.assertAlmostEqual(r["families"][0]["bd_rate_pct"],10,places=10)
        self.assertFalse(r["product_qualified"])
        for bad in (points[:-1],points+[points[0]]):
            with self.assertRaises(ValueError):compare_summary(dict(s,points=bad),"svt-p10","aom-good8")
