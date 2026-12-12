import unittest
from quality_tail import parse_frame_psnr,tail_compare
class Quality(unittest.TestCase):
    def rows(self):return [f'n:{i+1} mse_avg:0.00 psnr_y:30.00 psnr_u:31.00' for i in range(360)]
    def test_parse(self):
        r=self.rows();r[0]=r[0].replace('30.00','inf')
        a=parse_frame_psnr(r);self.assertIsNone(a[0]);self.assertEqual(a[1],30)
    def test_bad_ordinal(self):
        r=self.rows();r[1]=r[0]
        with self.assertRaises(ValueError):parse_frame_psnr(r)
    def test_tail(self):
        a=[30.]*360;b=a.copy();b[3]=27.9
        self.assertEqual(tail_compare(a,b)['new_over_2db_frames'],[3])
        a[4]=None;self.assertEqual(tail_compare(a,b)['exact_to_loss_frames'],[4])
    def test_threshold(self):
        self.assertTrue(tail_compare([30.]*360,[28.]*360)['pass_tail'])
if __name__=='__main__':unittest.main()
