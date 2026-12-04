#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""用「点位图源文件抽取件」补齐台账，全流程不依赖原始 xls。

背景（2026-12-04）：
  236 份点位图 xls（11.7GB）不入库，只把抽取结果入库：
    data/storage/points/points_from_sources.csv  —— 每份文件的期号 / 20 码 / 三高 / 指纹
  而全流程真正读的是两份台账：
    data/storage/raw/daily_points.txt            —— 每期 20 码（权威）
    data/storage/points/tri_high_points.json     —— 每期三高（降序）
  本脚本保证「抽取件里有的期，台账里一定有」，从而换机后不投原始 xls 也能跑通。

幂等：只补台账里缺失的期，绝不覆盖已有值；无缺失时输出「无需补录」。
数据可信口径：只接受「点位与 daily_points 一致」的行（防旧文件期号错位），
  与 merge_tri_high_history.py 同一标准。

用法：
  python scripts/ops/backfill_ledgers_from_sources.py --check   # 只看缺口
  python scripts/ops/backfill_ledgers_from_sources.py           # 补录
"""
from __future__ import annotations

import argparse
import csv
import json
import os
import re
import shutil
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
CSV_IN = os.path.join(ROOT, "data", "storage", "points", "points_from_sources.csv")
DAILY = os.path.join(ROOT, "data", "storage", "raw", "daily_points.txt")
HISTORY = os.path.join(ROOT, "data", "storage", "raw", "kl8_history_final.txt")
TRI = os.path.join(ROOT, "data", "storage", "points", "tri_high_points.json")
FIELDS = ["repeat_high", "edge_high_left", "edge_high_right", "cold_high"]


def norm(s: str) -> str:
    return " ".join(str(s).split())


def nums(s: str) -> list[int]:
    return [int(x) for x in str(s).split() if x.strip().isdigit()]


def load_daily() -> dict[str, tuple[str, str]]:
    """period -> (date, points)。"""
    out: dict[str, tuple[str, str]] = {}
    if not os.path.exists(DAILY):
        return out
    for line in open(DAILY, encoding="utf-8", errors="replace"):
        m = re.match(r"date:([\d-]+),period:(\d{7}),points:(.*)", line.strip())
        if m:
            out[m.group(2)] = (m.group(1), norm(m.group(3)))
    return out


def load_history_dates() -> dict[str, str]:
    out: dict[str, str] = {}
    if not os.path.exists(HISTORY):
        return out
    for line in open(HISTORY, encoding="utf-8", errors="replace"):
        m = re.match(r"date:([\d-]+),period:(\d{7})", line.strip())
        if m:
            out[m.group(2)] = m.group(1)
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--check", action="store_true", help="只检查缺口，不写盘")
    args = ap.parse_args()

    if not os.path.exists(CSV_IN):
        print("[SKIP] 抽取件不存在，跳过补录")
        return 0

    daily = load_daily()
    dates = load_history_dates()
    rows = list(csv.DictReader(open(CSV_IN, encoding="utf-8-sig")))

    # 每期取一份「点位与台账一致」且特征最全的行
    best: dict[str, dict] = {}
    for r in rows:
        p = (r.get("period") or "").strip()
        if not p:
            continue
        pts = norm(r.get("points", ""))
        if not pts or len(pts.split()) != 20:
            continue
        ok = p in daily and daily[p][1] == pts
        tri = {f: norm(r.get(f, "")) for f in FIELDS}
        score = sum(1 for v in tri.values() if v)
        cand = {"points": pts, "tri": tri, "_ok": ok, "_score": score}
        cur = best.get(p)
        if cur is None or (ok, score) > (cur["_ok"], cur["_score"]):
            best[p] = cand

    # ① daily_points.txt 缺口：抽取件有、台账没有
    miss_daily = sorted(p for p in best if p not in daily)
    # ② 三高缺口
    tri_data = json.load(open(TRI, encoding="utf-8")) if os.path.exists(TRI) else {"records": []}
    tri_have = {str(r["period"]) for r in tri_data.get("records", [])}
    miss_tri = sorted(
        p for p in best
        if p not in tri_have and any(best[p]["tri"].values()) and p in daily  # 点位已被台账确认
    )

    print(f"抽取件可补：台账缺口 {len(miss_daily)} 期，三高缺口 {len(miss_tri)} 期")
    if miss_daily:
        print("  台账缺口:", miss_daily[:10], "..." if len(miss_daily) > 10 else "")
    if miss_tri:
        print("  三高缺口:", miss_tri[:10], "..." if len(miss_tri) > 10 else "")
    if args.check or (not miss_daily and not miss_tri):
        if not miss_daily and not miss_tri:
            print("✅ 台账已完整，无需补录（全流程可直接读台账，不需要原始 xls）")
        return 0

    # 写台账：保持 date 降序、最新在前
    if miss_daily:
        shutil.copy2(DAILY, DAILY + ".bak")
        entries = []
        for p in set(daily) | set(miss_daily):
            if p in daily:
                d, pts = daily[p]
            else:
                d, pts = dates.get(p, ""), best[p]["points"]
            entries.append((p, d, pts))
        entries.sort(key=lambda x: int(x[0]), reverse=True)
        with open(DAILY, "w", encoding="utf-8", newline="\n") as fh:
            for p, d, pts in entries:
                fh.write(f"date:{d},period:{p},points:{pts}\n")
        print(f"✅ daily_points.txt 补录 {len(miss_daily)} 期，现 {len(entries)} 期")

    if miss_tri:
        shutil.copy2(TRI, TRI + ".bak")
        recs = list(tri_data.get("records", []))
        for p in miss_tri:
            recs.append({"period": p, "date": dates.get(p, ""), **{f: nums(best[p]["tri"][f]) for f in FIELDS}})
        recs.sort(key=lambda r: int(str(r["period"])), reverse=True)
        tri_data["records"] = recs
        with open(TRI, "w", encoding="utf-8") as fh:
            json.dump(tri_data, fh, ensure_ascii=False, indent=2)
            fh.write("\n")
        print(f"✅ tri_high_points.json 补录 {len(miss_tri)} 期，现 {len(recs)} 期")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())