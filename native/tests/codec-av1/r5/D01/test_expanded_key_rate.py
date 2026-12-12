import unittest,math
from expanded_key_rate import Feedback,weights,BLOCKS,WIDTH,HEIGHT,TARGET_BITS
class Rate(unittest.TestCase):
    def test_texture_and_feedback(self):
        flat=weights(bytes(WIDTH*HEIGHT))
        self.assertEqual(flat,(16,)*BLOCKS)
        text=bytearray(WIDTH*HEIGHT)
        for j in range(64):
            for i in range(64):text[j*WIDTH+i]=255*((i//8)%2)
        varied=weights(bytes(text))
        self.assertGreater(varied[0],varied[1])
        f=Feedback(flat)
        self.assertEqual(f.choose(0),768)
        f.commit(0,5000)
        self.assertGreater(f.choose(1),768)
        f.commit(1,5000)
        for i in range(2,BLOCKS):
            self.assertTrue(128<=f.choose(i)<=4096)
            f.commit(i,700)
        r=f.finish();self.assertEqual(r['superblocks'],510)
        self.assertEqual(len(r['scales']),510)
        self.assertFalse(r['formal_authority'])
    def test_invalid(self):
        f=Feedback((16,)*BLOCKS)
        with self.assertRaises(ValueError):f.choose(1)
        f.choose(0)
        with self.assertRaises(ValueError):f.commit(0,math.nan)
        with self.assertRaises(ValueError):f.finish()

    def test_inter_temporal(self):
        y=bytes(WIDTH*HEIGHT)
        ref=bytes([255])*len(y)
        self.assertTrue(all(a>b for a,b in zip(weights(y,ref),weights(y))))
        f=Feedback(weights(y,ref),target=352000,initial_scale=512)
        self.assertEqual(f.choose(0),512)
        f.commit(0,3000)
        self.assertGreater(f.choose(1),512)
        with self.assertRaises(ValueError):weights(y,b'bad')

    def test_lower_floor(self):
        f=Feedback((16,)*BLOCKS,initial_scale=512,min_scale=32)
        for i in range(BLOCKS):
            self.assertTrue(32<=f.choose(i)<=4096)
            f.commit(i,10)
        self.assertEqual(f.finish()['min_scale'],32)
        self.assertLess(min(f.scales),128)
        with self.assertRaises(ValueError):Feedback((16,)*BLOCKS,min_scale=0)
