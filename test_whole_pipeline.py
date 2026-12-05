import unittest
from whole_pipeline import finish,combine

class WholeTest(unittest.TestCase):
    def test_empty(self):
        self.assertEqual(finish([],[], 'check',.2),[])
    def test_filter_other(self):
        box=(.1,.1,.8,.9)
        self.assertEqual(finish([(.4,3,box)],[[.01,.01,.01,.01,.96]],'check',.2),[])
    def test_correction(self):
        box=(.1,.1,.8,.9)
        items=finish([(.5,0,box)],[[.04,.02,.9,.02,.02]],'correct',.3)
        self.assertEqual(items[0][1],2)
        self.assertEqual(items[0][2],box)
    def test_merge(self):
        a=(.8,2,(.1,.1,.4,.6))
        b=(.7,0,(.1,.1,.41,.6))
        c=(.6,2,(.3,.1,.6,.6))
        self.assertEqual(combine([a,b,c]),[a,c])
    def test_tie_after_json_roundtrip(self):
        first=[.5,2,[.1,.1,.4,.6]]
        same=(.5,2,[.1,.1,.4,.6])
        self.assertEqual(combine([first,same]),[first])
    def test_threshold(self):
        item=(.1,0,(0,0,1,1))
        self.assertEqual(finish([item],None,'raw',.1),[item])

if __name__=='__main__':unittest.main()

