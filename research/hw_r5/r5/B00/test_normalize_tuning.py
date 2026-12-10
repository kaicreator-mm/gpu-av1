import unittest
from normalize_tuning import indices
class TestSelection(unittest.TestCase):
    def test_fixed_indices(self):
        self.assertEqual(indices(3000,30),list(range(3000,3360)))
        x=indices(0,50)
        self.assertEqual(x[:6],[0,2,3,5,7,8]);self.assertEqual(x[-1],598)
        self.assertEqual(len(set(x)),360)
        with self.assertRaises(ValueError):indices(0,60)
        with self.assertRaises(ValueError):indices(-1,30)
if __name__=="__main__":unittest.main()
