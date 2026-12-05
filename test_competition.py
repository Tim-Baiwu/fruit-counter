import unittest
from competition import ap,report
class Metrics(unittest.TestCase):
    b=(0,0,1,1)
    def scene(self,*items):return [([[self.b]]+[[] for _ in range(7)],items)]
    def test_perfect(self):self.assertEqual(report(self.scene((.8,0,self.b)),.24)['map50_95'],1)
    def test_wrong_class(self):self.assertEqual(ap(self.scene((.8,1,self.b)),0,.5),0)
    def test_rank(self):self.assertEqual(ap(self.scene((.9,0,(0,0,.1,.1)),(.8,0,self.b)),0,.5),.5)
    def test_working_point(self):
        r=report(self.scene((.1,0,self.b)),.24)
        self.assertEqual((r['map50'],r['total_count_mae']),(1,1))

