import os,unittest,copy,tempfile
from pathlib import Path
from expanded_dual import read_exact,exact_rows,merge,BASE_REPORT,PLAN,config
from wide_pipeline import validate_plan
from wide_persistent import Timing
class Dual(unittest.TestCase):
    def test_actual_ordered_merge(self):
        path=Path(os.environ['D01_DUAL_BASE']);c=config(Path(os.environ['D01_EXPANDED_NATIVE_MANIFEST']))
        r,rows=read_exact(path,BASE_REPORT);exact_rows(rows,rows)
        self.assertEqual(validate_plan(PLAN,240,{0,1},gop=120,gpu_sessions=2),[120,120])
        class Sink:
            def __init__(self):self.n=0;self.keys=[]
            def append_committed(self,i,p,y,key,evidence):
                self.assertion(i==self.n and evidence['local_index']==i%120 and len(y)==3110400)
                if key:self.keys.append(i)
                self.n+=1
            assertion=staticmethod(lambda x:None if x else (_ for _ in ()).throw(AssertionError('ordered')))
        sink=Sink();t=Timing()
        from wide_pair import pin_files
        ff=pin_files(c['assets'])['ffmpeg']
        merge(sink,path,rows,ff,0,t);merge(sink,path,rows,ff,120,t)
        self.assertEqual((sink.n,sink.keys,t.n),(240,[0,120],240))
        bad=list(copy.deepcopy(rows));bad[8]['recon_sha256']='0'*64
        with self.assertRaises(ValueError):exact_rows(rows,bad)
        print('240 actual decoded frames; global timing',t.peak_bits,t.peak_pool,flush=True)
