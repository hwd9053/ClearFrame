"""Run from the source directory with python -m unittest discover -s tests."""
from fractions import Fraction
from types import SimpleNamespace
import unittest
from timeline import repair, TimingSkip, TimingLog, nearby, Skip


def stream(values):
    for pts in values:
        yield SimpleNamespace(pts=pts, time_base=Fraction(1, 1000), duration=40)


def times(values, **kwargs):
    return [x.pts for x in repair(stream(values), 25, **kwargs)]


class TimingTests(unittest.TestCase):
    def test_vfr_and_origin(self):
        pts=[67, 107, 160, 201, 202, 999, 1014]
        self.assertEqual(times(pts), pts)

    def test_simple_repairs(self):
        for t in [40, 38, 30]:
            self.assertEqual(times([0,40,t,120,160]), [0,40,80,120,160])
        self.assertEqual(times([0,40,40,80]), [0,40,60,80])

    def test_unsafe(self):
        for pts in [[0,40,29,120], [0,40,40], [0,40,40,41],
                    [0,40,40,40,120], [0,40,40,120,120,200], [0,40,40,1000]]:
            with self.subTest(pts=pts), self.assertRaises(TimingSkip):
                times(pts)
        with self.assertRaises(Skip):
            times([0,None,80])

    def test_consumer_mutation(self):
        got=[]
        for f in repair(stream([67,107,107,187]),25):
            got.append(f.pts)
            f.pts=0
        self.assertEqual(got,[67,107,147,187])

    def test_deduplicate_and_recheck(self):
        row={}
        log=TimingLog(.067,row.update)
        for window in [(.067,2), (.067,2), None]:
            times([67,107,107,187], segment=window, log=log)
        self.assertEqual((row['pts_count'],row['pts_full']), (1,1))
        self.assertEqual(log.full_repairs, {(107,107):147})
        self.assertIn('0.080000s',row['pts_details'])

    def test_nonoverlap(self):
        slots=[(1.7,4.),(8.5,4.),(15.3,4.)]
        self.assertIn((3.7,4.),list(nearby(slots[0],slots,0,21)))
        for t,n in nearby(slots[0],slots,0,21):
            self.assertTrue(0<=t<t+n<=21)
            self.assertTrue(all(t+n<=a or t>=a+b for a,b in slots[1:]))
        self.assertFalse(list(nearby((0.,12.),[(0.,12.)],0.,12.)))
