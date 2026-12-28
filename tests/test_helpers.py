"""Small regression tests without a GPU, a display, or media files."""
import unittest
from fractions import Fraction
from clocktext import clock, parse_clock, time_range
from mkv_display import LayoutError, dimensions, field, fields, pad

class TimeTests(unittest.TestCase):
    def test_selection(self):
        cuts = [time_range('01:00', '03:00'), time_range('06:00', '09:00')]
        self.assertEqual(cuts, [(60, 180), (360, 540)])
        self.assertEqual(clock(sum(b - a for a, b in cuts)), '00:05:00')

    def test_times(self):
        self.assertEqual(time_range('', '1：30.500'), (0, 90.5))
        self.assertEqual(time_range('10', ''), (10, None))
        for t in [0, 10.417, 3600.001, 360000.777]:
            self.assertEqual(parse_clock(clock(t)), t)

    def test_invalid(self):
        for a, b in [('1', '1'), ('3', '2'), ('', ''), ('0:60', '1:02'), ('-1', '2')]:
            with self.subTest(start=a, end=b), self.assertRaises(ValueError):
                time_range(a, b)

class MatroskaTests(unittest.TestCase):
    def test_aspect_ratio(self):
        data = dimensions(1440, 1080, Fraction(4, 3))
        parsed = {tag: int.from_bytes(data[a:b], 'big')
                  for tag, _, a, b in fields(data, 0, len(data))}
        self.assertEqual((parsed[0x54b0], parsed[0x54ba]), (1920, 1080))

    def test_ebml(self):
        for n in (2, 30, 130, 1000):
            self.assertEqual(len(pad(n)), n)
        data = field(0xec, b'data')
        with self.assertRaises(LayoutError):
            list(fields(data, 0, len(data) - 1))
