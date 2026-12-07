import unittest
from cuda_activity import union,duration,intersection
class Test(unittest.TestCase):
    def test_union(self):
        self.assertEqual(union([(5,8),(0,3),(2,5),(10,12)]),[[0,8],[10,12]])
        self.assertEqual(duration(union([(5,8),(0,3),(2,5),(10,12)])),10)
    def test_intersection(self):
        a=union([(0,5),(7,12)]);b=union([(2,8),(10,13)])
        self.assertEqual(intersection(a,b),6)
        self.assertEqual(intersection(a,[]),0)
        self.assertEqual(intersection(union([(0,5)]),union([(5,8)])),0)
if __name__=="__main__":unittest.main(verbosity=2)
