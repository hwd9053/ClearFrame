import csv
from io import StringIO
import unittest

from tools.case_report import EN, ZH, HEADER, cases


def report(fields=EN, **changes):
    data = dict(zip(EN, ["Compress", "Complete", "private/output.mp4", "h264  1920×1080",
                         "av1_nvenc", "SSIM", "28", "10485760", "7340032", "6291456",
                         "0.991", "Mean output sample score", "0.993"]))
    data.update(changes)
    stream = StringIO()
    writer = csv.writer(stream)
    writer.writerow(fields + ["Source"])
    writer.writerow([data[k] for k in EN] + ["private/source.mp4"])
    stream.seek(0)
    return list(cases(stream))


class CaseReportTests(unittest.TestCase):
    def test_full_encode(self):
        row, = report()
        self.assertEqual(row.count("|"), HEADER.count("|"))
        self.assertIn("10.00 | 7.00 | 6.00 | 40.0% | SSIM | 0.99100 | 0.99300 | sections", row)
        self.assertNotIn("private", row)

    def test_chinese_and_vmaf(self):
        row, = report(ZH, Operation="压缩", Status="已完成", Metric="VMAF", Encoder="hevc_qsv",
                      Score_Source="全片抽帧均分", Lowest_Test_Score="96", Score="98.5")
        self.assertIn("VMAF | 96.00000 | 98.50000 | frames", row)

    def test_no_unverified_score_or_free_text(self):
        row, = report(Score_Source="Lowest test score (output not scored)", Codec_Resolution="private")
        self.assertIn("N/A | unscored", row)
        self.assertNotIn("private", row)
        self.assertNotIn("0.993", row)

    def test_omit_other_operations_and_incomplete_results(self):
        for changes in (dict(Operation="剪辑并压缩"), dict(Status="Test complete"), dict(Output=""),
                        dict(Status="跳过"), dict(Output_Bytes=""), dict(Encoder="private")):
            self.assertEqual(report(**changes), [])
