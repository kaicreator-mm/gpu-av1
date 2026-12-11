import hashlib,os,unittest,tempfile
from pathlib import Path
from expanded_gop_witness import WitnessOutput,check_prefix,load_prefix
class Witness(unittest.TestCase):
    def test_prefix(self):
        rows=load_prefix(os.environ['D01_PREFIX_LEDGER'])
        self.assertEqual(len(rows),8)
        with self.assertRaises(ValueError):check_prefix(rows,0,b'a',b'b',True)
        check_prefix(rows,8,b'a',b'b',False)
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'bad';p.write_text('[]')
            with self.assertRaises(ValueError):load_prefix(p)
            out=Path(d)/'out'
            w=WitnessOutput(out,prefix=rows,width=64,height=64,fps=30,frames=120,context={})
            with self.assertRaises(ValueError):w.append_committed(0,b'a',bytes(6144),True)
            self.assertEqual(w.n,0);self.assertTrue(w.failed);self.assertFalse((out/'selected.ivf').exists())
