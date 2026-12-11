import unittest,hashlib
from scene_fast_windows import inventory,window,prefix,open_window,LANES,FRAME
class Windows(unittest.TestCase):
    def test_real_windows(self):
        inv=inventory()
        self.assertEqual([s['frames'] for s in inv['windows']],[120,3,117,8,112])
        self.assertEqual([sum(window(i)['frames'] for i in lane) for lane in LANES],[120,120,120])
        for s in inv['windows']:
            h=hashlib.sha256()
            with open_window(s) as f:
                for _ in range(s['frames']):h.update(f.read(FRAME))
                self.assertEqual(f.read(1),b'')
            self.assertEqual(h.hexdigest(),s['segment_sha256'])
            self.assertEqual(len(prefix(s['ordinal'])),min(8,s['frames']))
    def test_invalid_window(self):
        with self.assertRaises(ValueError):window(-1)
        s=window(2);s['first']+=1
        with self.assertRaises(ValueError):
            with open_window(s):pass
