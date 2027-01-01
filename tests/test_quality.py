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


class SearchTests(unittest.TestCase):
    def test_ssim_is_only_a_hint_and_challenges_do_not_inflate_size(self):
        from pathlib import Path
        import sys
        from tempfile import TemporaryDirectory
        from unittest.mock import Mock, patch
        with patch.dict(sys.modules, {'av': Mock()}):
            import engine as worker

        def transcode(src, out, cq, info, segment=None, cut=None, timing=None):
            # Extra windows are deliberately twenty times larger.
            size = 40000 if not segment else (20000 if segment[1] == 2 else 1031 - cq)
            out.write_bytes(bytes(size))
            return (1800, 0, {})

        def measure(pair, fps, origin):
            _, out, seg = pair
            cq = int(out.stem.split('_')[0].replace('probe', '').replace('CQ', ''))
            p5 = 90 if cq > 31 and seg[1] == 2 else 96
            return q.Scores(98, p5, 95, 8)

        row = {}
        with TemporaryDirectory() as folder, patch.multiple(
                worker, create=True, send=row.update, codec='av1_nvenc', ff='pyav',
                smart=True, check=lambda: None, transcode=transcode, trial_pairs=lambda *args: args,
                vmaf=measure, compare=lambda *args, **kw: .982, review_file=lambda *args: 98.,
                inspect=lambda src: (60, 0, 0, 'h264  320×180', 30, 0),
                audio_rate=lambda *args: 0, container_for=lambda *args: 'mp4',
                scene_plan=lambda *args: [(8, 2)]):
            root = Path(folder)
            src = root / 'original.mp4'
            src.write_bytes(bytes(100000))
            worker.handle(src, root / 'out', False, 96, 20)
            self.assertEqual((row['cq'], row['estimated'], row['trial_p5']), (31, 15000, 96))
            self.assertTrue(Path(row['result']).exists())
            self.assertEqual(src.stat().st_size, 100000)
            with self.assertRaises(worker.Skip):
                worker.handle(src, root / 'skipped', False, 96, 70)
            self.assertEqual(list((root / 'skipped').iterdir()), [])
