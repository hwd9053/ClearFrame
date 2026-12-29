import math
import unittest
import quality as q


class LocalQualityTests(unittest.TestCase):
    def test_second_below_floor_despite_high_average_and_p5(self):
        times = [30 + i / 24 for i in range(24*30)]
        result = q.summarize(times, [88 if 42 <= t < 43 else 99 for t in times])
        self.assertGreater(result.mean, 96)
        self.assertEqual((result.p5, result.worst, result.at), (99, 88, 42))
        self.assertFalse(result.passes(96))

    def test_sparse_bad_frames_and_boundary(self):
        result = q.summarize([i/20 for i in range(80)], [90]+[99]*19 + ([90]+[99]*19)*3)
        self.assertEqual(result.p5, 90)
        self.assertGreater(result.worst, 96)
        self.assertFalse(result.passes(96))
        self.assertTrue(q.Scores(96, 91, 93, 0).passes(96))

    def test_variable_rate_and_short_window(self):
        result = q.summarize([4., 4.1, 4.2, 4.5, 5., 5.5], [100, 100, 100, 100, 70, 80])
        self.assertEqual((result.at, result.worst), (5, 75))
        self.assertEqual(q.summarize([7., 7.1], [90, 96]).worst, 93)
        for times, scores in (([], []), ([0], [math.nan]), ([0, 0], [95, 97]), ([0, 1], [95])):
            with self.assertRaises(ValueError):
                q.summarize(times, scores)

    def test_scene_features_and_non_overlap(self):
        flat = bytes([15]*16)
        dark = bytes([25, 40]*8)
        self.assertEqual(q.features(flat, flat, 4), (0, 0, 0))
        self.assertGreater(q.features(dark, flat, 4)[2], 0)
        self.assertGreater(q.features(dark, flat, 4)[0], 0)
        self.assertGreater(q.features(dark, flat, 4)[1], 0)
        probes = [(1, (100,100,100)), (5, (90,2,0)), (6, (1,90,1)), (10, (0,85,3)), (15, (0,0,20))]
        self.assertEqual(q.challenges(probes, [(0,4)]), [(5,2), (10,2), (15,2)])

    def test_review_preserves_challenge_windows(self):
        self.assertEqual(q.review_plan(2, [], [], True), [(0,2)])
        plan = q.review_plan(3600, [(0,2), (3598,2)], [(271,2)], True)
        self.assertIn((271,2), plan)
        self.assertLessEqual(len(plan), 33)
        self.assertTrue(all(0 <= t <= 3598 for t, _ in plan))
