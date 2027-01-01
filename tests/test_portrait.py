"""Run python -m unittest discover -s tests. No GPU or media files required."""
import unittest
from unittest.mock import patch
import importlib.util

if importlib.util.find_spec("av") is None:
    raise unittest.SkipTest("Requires PyAV. The portable build runs these tests after extraction.")

import av
import engine
import portrait
from timeline import Skip


def sample(flat=False):
    f=av.VideoFrame(640,360,'yuv420p')
    for p,colour in zip(f.planes,(110,104,150)):
        p.update(bytes([colour])*p.buffer_size)
    if not flat:
        y=f.planes[0]
        from random import Random
        rng=Random(99)
        y.update(bytes(rng.randrange(107,114) for _ in range(y.buffer_size)))
    return f


class PortraitTests(unittest.TestCase):
    def test_blur_rejected_and_identical_accepted(self):
        frame=sample()
        region=portrait.patches(frame,(128,25,230,260))
        self.assertGreater(len(region),65)
        power,error,cross=portrait.measure(frame,region)
        self.assertEqual((error,cross),(0,power))
        _,error,cross=portrait.measure(sample(True),region)
        self.assertEqual((error,cross),(power,0))
        self.assertFalse(portrait.patches(sample(True),(128,25,230,260)))

    def test_coverage(self):
        with self.assertRaises(Skip):
            portrait.Texture({1000000:[(10,10,20)]}).result()

    def test_limits(self):
        seg=(0.,2.)
        limits=portrait.Limits({seg:{}},96,36)
        self.assertEqual(limits.level,28)
        self.assertEqual(portrait.Limits({},98,36).level,26)
        self.assertEqual(portrait.Limits({},96,24).level,24)
        limits.set_reference(seg,(.5,.7))
        self.assertTrue(limits.passes(seg,(.51,.69)))
        self.assertFalse(limits.passes(seg,(.52,.7)))
        self.assertFalse(limits.passes(seg,(.50,.66)))
        self.assertTrue(limits.passes((4.,2.),None))

    def test_fallback(self):
        with patch.object(portrait,'Detector',side_effect=portrait.Unavailable):
            self.assertIsNone(portrait.plan(None,(100,0,None,None,25,0),[],None,None,None))

    def test_nvenc_only(self):
        with patch.object(engine,'preset','p7'),patch.object(engine,'temporal',True):
            for name in ('av1_nvenc','hevc_nvenc'):
                args=engine.enc_params(29,name)
                self.assertEqual(args['preset'],'p7')
                self.assertEqual(args['temporal-aq'],'1')
                self.assertNotIn('spatial-aq',args)
            self.assertNotIn('temporal-aq',engine.enc_params(29,'av1_qsv'))
        self.assertEqual(engine.enc_params(29,'av1_nvenc')['preset'],'p6')
        self.assertNotIn('temporal-aq',engine.enc_params(29,'av1_nvenc'))
