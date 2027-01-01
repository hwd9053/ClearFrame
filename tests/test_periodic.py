"""Regression tests using only synthesized timestamps, no video required."""
from fractions import Fraction
from types import SimpleNamespace
import unittest
import i18n
from timeline import repair, TimingLog, TimingSkip


def stream(pts, keys=(), duration=40):
    for i, t in enumerate(pts):
        yield SimpleNamespace(pts=t, key_frame=i in keys, time_base=Fraction(1,1000),
                              duration=duration, is_corrupt=False)


class PeriodicTests(unittest.TestCase):
    def test_long_and_bounded_reporting(self):
        pts = [i * 40 for i in range(5000)]
        keys = set(range(50,5000,50))
        for i in keys:
            pts[i] -= 120 if i != 150 else 40
        row = {}
        log = TimingLog(0,row.update)
        result = [x.pts for x in repair(stream(pts,keys),25,log=log)]
        log.flush()
        self.assertEqual(result, list(range(0,200000,40)))
        self.assertEqual(row['pts_full'],99)
        self.assertLess(len(row['pts_details']),10000)

    def test_clip_on_a_key(self):
        pts = [0,40,80,120,40,200,240,280,320]
        for start,length,expected in [(.15,.07,[160,200]),(.075,.08,[80,120]),(.15,.01,[])]:
            row = {}
            log = TimingLog(0,row.update)
            selected = (start,length)
            result = list(repair(stream(pts,{4}),25,selected,log,selected))
            self.assertEqual([f.pts for f in result],expected)
            self.assertEqual(row.get('pts_count',0),int(160 in expected))

    def test_no_blind_relaxation(self):
        for pts,keys in [
            ([0,40,80,120,40,200,240],set()),
            ([0,40,80,120,40,240,280],{4}),
            ([0,40,80,120,40,200,220],{4}),
            ([0,40,80,120,40,200],{4}),
            ([0,40,80,120,0,200,240],{4}),
            ([0,40,90,120,40,200,240],{4})]:
            with self.subTest(pts=pts,keys=keys), self.assertRaises(TimingSkip):
                list(repair(stream(pts,keys),25))

    def test_tail_and_vfr(self):
        prefix = list(range(0,401,50))
        pts = prefix + [401,500]
        self.assertEqual([f.pts for f in repair(stream(pts,duration=50),20)],prefix+[450,500])
        # Keep a positive interval if followed by further frames or an irregular gap.
        for pts in [pts+[550], prefix+[401,570]]:
            self.assertEqual([f.pts for f in repair(stream(pts,duration=50),20)],pts)

    def test_real_cadence_and_rescale(self):
        pts = [683417441,683420444,683423447,683426450,683420421,683432456,683435459]
        frames = list(stream(pts,{4}))
        for f in frames:
            f.time_base = Fraction(1,90000)
        output = []
        for f in repair(frames,29.97):
            output.append(f.pts)
            f.pts = 0
            f.time_base = Fraction(1,1000)
        self.assertEqual(output,pts[:4]+[683429453]+pts[5:])

    def test_tail_near_last_keyframe(self):
        pts = list(range(0,801,50))
        pts[6] -= 150
        seq = pts+[801,900]
        expected = list(range(0,901,50))
        frames = stream(seq,{6},duration=50)
        self.assertEqual([f.pts for f in repair(frames,20)],expected)
