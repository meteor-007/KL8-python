#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""点位图源文件抽取件与权威台账（daily_points.txt）的对账报告。

输入：data/storage/points/points_from_sources.csv（extract_points_from_xls.py 产出）
      data/storage/raw/daily_points.txt（权威历史点位台账）
输出：data/storage/points/sources_reconcile.csv（每期一行：源文件点位 vs 台账）

用途：把「旧文件里 20 多期点位滞后一期」这件事固化成数据事实，供后续查证，
避免有人拿抽取件去覆盖权威台账。

用法：python data/scripts/ops/reconcile_points_sources.py [--print]
"""
from __future__ import annotations

import argparse
import csv
import os
import re

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
SRC = os.path.join(ROOT, "data", "storage", "points", "points_from_sources.csv")
DAILY = os.path.join(ROOT, "data", "storage", "raw", "daily_points.txt")
OUT = os.path.join(ROOT, "data", "storage", "points", "sources_reconcile.csv")
TRI = ("repeat_high", "edge_high_left", "edge_high_right", "cold_high")


def norm(s: str) -> str:
    return " ".join(str(s).split())


def load_daily() -> dict[str, str]:
    out: dict[str, str] = {}
    for line in open(DAILY, encoding="utf-8", errors="replace"):
        m = re.search(r"period:(\d{7}).*?points:(.*)", line)
        if m:
            out[m.group(1)] = norm(m.group(2))
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--print", dest="show", action="store_true", help="打印不一致明细")
    args = ap.parse_args()

    daily = load_daily()
    rows = list(csv.DictReader(open(SRC, encoding="utf-8-sig")))
    out = []
    seen: dict[str, str] = {}
    for r in rows:
        p = (r.get("period") or "").strip()
        if not p:
            continue
        src_pts = norm(r.get("points", ""))
        if not src_pts:
            status = "no_points_block"
        elif p not in daily:
            status = "period_not_in_daily"
        elif src_pts == daily[p]:
            status = "match"
        else:
            status = "mismatch"
        tri = "present" if any((r.get(f) or "").strip() for f in TRI) else "absent"
        # 同一期多份文件：只记第一行结论，mismatch 优先级高
        prev = seen.get(p)
        if prev == "mismatch":
            continue
        seen[p] = status
        out.append({
            "period": p,
            "filename": r.get("filename", ""),
            "points_status": status,
            "points_count": r.get("points_count", ""),
            "tri_high": tri,
            "note": r.get("note", ""),
        })

    out.sort(key=lambda x: (x["period"], x["filename"]))
    with open(OUT, "w", encoding="utf-8", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=["period", "filename", "points_status", "points_count", "tri_high", "note"])
        w.writeheader()
        w.writerows(out)

    from collections import Counter
    c = Counter(x["points_status"] for x in out)
    tri_c = Counter(x["tri_high"] for x in out)
    print(f"对账完成：{len(out)} 行 -> {os.path.relpath(OUT, ROOT)}")
    print("点位状态:", dict(c))
    print("三高:", dict(tri_c))
    if args.show:
        for x in out:
            if x["points_status"] in ("mismatch", "no_points_block"):
                print(f"  {x['points_status']:<12} {x['period']} {x['filename']} {x['note']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())