import unittest
from types import SimpleNamespace
from ordered_syntax import OrderedSyntax

def trial(i,k):
    x,y=k%30,k//30
    return SimpleNamespace(g=(1920,1088),index=i,bx=x,by=y,rows=[(dict(field="partition",frame=i,x=2*x,y=2*y,symbol=0),(16384,32768))])

def consume(g,rows,i):
    return g.encode(rows,(1920,1088),partition=True,partition_inter=bool(i),partition_motion=bool(i))

class Tests(unittest.TestCase):
    def make(self,entropy=None):
        seen=[]
        g=OrderedSyntax(lambda t:seen.append((t.index,t.bx,t.by)),entropy or (lambda rows,*a:len(rows)),2)
        return g,seen
    def fill(self,g,i):
        rows=[]
        for k in range(510):
            t=trial(i,k);g.commit(t);rows.extend(t.rows)
        return rows
    def test_ordered_two_frames(self):
        g,s=self.make()
        for i in range(2):
            self.assertEqual(consume(g,self.fill(g,i),i),510)
        r=g.finish();self.assertEqual((r["frames"],r["committed_sb"],r["symbols"],r["peak_frame_symbols"],r["frame_credit"]),(2,1020,1020,510,1))
        self.assertEqual(len(s),1020)
    def test_out_of_order_latch(self):
        g,s=self.make()
        with self.assertRaises(ValueError):g.commit(trial(0,1))
        self.assertFalse(s)
        with self.assertRaises(ValueError):g.commit(trial(0,0))
    def test_backpressure(self):
        g,s=self.make();self.fill(g,0)
        with self.assertRaises(ValueError):g.commit(trial(1,0))
        self.assertEqual(len(s),510);self.assertTrue(g.failed)
    def test_bound_before_commit(self):
        g,s=self.make();t=trial(0,0);t.rows*=g.cap()+1
        with self.assertRaises(ValueError):g.commit(t)
        self.assertFalse(s)
    def test_reorder_and_replacement(self):
        for change in ("reorder","replace"):
            g,_=self.make();rows=self.fill(g,0)
            if change=="reorder":rows[0],rows[1]=rows[1],rows[0]
            else:rows[0]=(dict(rows[0][0]),rows[0][1])
            with self.assertRaises(ValueError):consume(g,rows,0)
            self.assertTrue(g.failed)
    def test_native_failure_no_retirement(self):
        def fail(*a):raise RuntimeError("native failure")
        g,s=self.make(fail);rows=self.fill(g,0)
        with self.assertRaises(RuntimeError):consume(g,rows,0)
        self.assertEqual(g.frame,0);self.assertTrue(g.failed)
        with self.assertRaises(ValueError):g.finish()
if __name__=="__main__":unittest.main()
