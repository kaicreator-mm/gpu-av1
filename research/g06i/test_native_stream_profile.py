import unittest
from stream_cli import native_stream_profile,groups
from video_qualification import PROFILES,STREAM_PROFILES
G=(1920,1080)
class Tests(unittest.TestCase):
    def test_native_fixed(self):native_stream_profile(G,True,True,False,True,True,0,0,0,None,None,None)
    def test_forbidden(self):
        base=[G,True,True,False,True,True,0,0,0,None,None,None]
        for k,v in ((1,False),(2,False),(3,True),(5,False),(6,1),(7,1),(8,1),(9,(3,1,1,1,1)),(10,3),(11,1000000)):
            a=base.copy();a[k]=v
            with self.subTest(k=k),self.assertRaises(RuntimeError):native_stream_profile(*a)
    def test_caps(self):
        self.assertEqual(PROFILES[G],4);self.assertEqual(STREAM_PROFILES[G],8);self.assertEqual(list(groups(6,3)),[3,3]);self.assertEqual(list(groups(5,4)),[3,2]);self.assertEqual(list(groups(8,3)),[3,3,2])
if __name__=='__main__':unittest.main(verbosity=2)
