# -*- coding: utf-8 -*-
"""回填 points_from_sources.csv 的 md5 列（历史行此前恒为空）。

2026-12-09：md5 是"这份源文件到底有没有被换过"的唯一指纹，空着等于不可追溯。
本脚本按行内 filename 定位源文件，用 extract_points_from_xls.md5_of（带缓存）补齐；
找不到源文件的行保持原值并在汇总里报告，不编造。
"""
from __future__ import annotations

import csv
import glob
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import extract_points_from_xls as ep  # noqa: E402


def main() -> int:
    if not os.path.exists(ep.OUT_CSV):
        print("[ERR] 抽取件不存在:", ep.OUT_CSV, file=sys.stderr)
        return 2
    with open(ep.OUT_CSV, encoding="utf-8-sig", newline="") as fh:
        rows = list(csv.DictReader(fh))

    filled = already = missing = 0
    for r in rows:
        if r.get("md5"):
            already += 1
            continue
        name = (r.get("filename") or "").strip()
        path = os.path.join(ep.SRC_DIR, name) if name else ""
        if not path or not os.path.exists(path):
            period = (r.get("period") or "").strip()
            cands = sorted(glob.glob(os.path.join(ep.SRC_DIR, f"{period}-点位图.xls*"))) if period else []
            path = cands[0] if cands else ""
        if not path or not os.path.exists(path):
            missing += 1
            continue
        md5 = ep.md5_of(path)
        if md5:
            r["md5"] = md5
            filled += 1

    with open(ep.OUT_CSV, "w", encoding="utf-8-sig", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=ep.FIELDS, extrasaction="ignore")
        w.writeheader()
        w.writerows(rows)
    print(f"md5 回填完成: 新填 {filled} / 原已有 {already} / 源文件缺失跳过 {missing} / 共 {len(rows)} 行")
    return 0


if __name__ == "__main__":
    sys.exit(main())
