"""Print a Markdown comparison from a ClearFrame 1.11 or 1.12 CSV, without file paths."""
import argparse
import csv
import math
from pathlib import Path
import re
import sys

EN = "Operation Status Output Codec_Resolution Encoder Metric CQ_or_ICQ Source_or_Selection_Bytes Estimated_Bytes Output_Bytes Lowest_Test_Score Score_Source Score".split()
ZH = "操作 状态 输出 编码与分辨率 目标编码 指标 CQ或ICQ 原片或选段字节 估算字节 成片字节 试压最低分 得分来源 得分".split()
REVIEWS = {
    "Mean output sample score": "sections", "成片分段均分": "sections",
    "Mean score across sampled frames": "frames", "全片抽帧均分": "frames",
}
HEADER = ("| Source | Encoder | CQ/ICQ | Original MiB | Est. MiB | Actual MiB | "
          "Saved | Metric | Test min | Output mean | Review |")


def score(raw):
    value = float(raw)
    if not math.isfinite(value):
        raise ValueError
    return f"{value:.5f}"


def cases(stream):
    reader = csv.DictReader(stream)
    fields = next((keys for keys in (EN, ZH) if set(keys) <= set(reader.fieldnames or [])), None)
    if not fields:
        raise ValueError("Unsupported report")
    for row in reader:
        (operation, status, output, media, encoder, metric, cq, original,
         estimate, actual, trial, source, reviewed) = (row[key] for key in fields)
        if operation not in ("Compress", "压缩") or status not in ("Complete", "已完成") or not output:
            continue
        # Never copy arbitrary CSV text, including paths, status messages or test details.
        if encoder not in ("av1_nvenc", "hevc_nvenc", "av1_qsv", "hevc_qsv") or metric not in ("SSIM", "VMAF"):
            continue
        match = re.fullmatch(r"(h264|hevc|av1|vp9|vp8|mpeg4|mpeg2video) +([0-9]{1,5})[×x]([0-9]{1,5})", media or "")
        label = "{} {}x{}".format(*match.groups()) if match else "Other"
        try:
            size, predicted, final = map(int, (original, estimate, actual))
            if min(size, predicted, final) <= 0:
                continue
            review = REVIEWS.get(source)
            if metric == "VMAF" and (row.get("Smart_Mode") or row.get("智能模式")) == "True":
                metric = "Smart (VMAF)"
            mean = score(reviewed) if review else "N/A"
            yield (f"| {label} | {encoder} | {int(cq)} | {size/2**20:.2f} | "
                   f"{predicted/2**20:.2f} | {final/2**20:.2f} | {1-final/size:.1%} | "
                   f"{metric} | {score(trial)} | {mean} | {review or 'unscored'} |")
        except (ValueError, TypeError, OverflowError):
            continue


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("report", type=Path)
    args = parser.parse_args()
    try:
        with args.report.open(encoding="utf-8-sig", newline="") as stream:
            rows = list(cases(stream))
    except (OSError, ValueError, csv.Error):
        parser.error("Cannot read this report. Use a ClearFrame 1.11 or 1.12 CSV.")
    if not rows:
        sys.exit("No completed full-video compression results found.")
    print(HEADER)
    print("|" + " --- |" * (HEADER.count("|") - 1))
    print(*rows, sep="\n")


if __name__ == "__main__":
    main()
