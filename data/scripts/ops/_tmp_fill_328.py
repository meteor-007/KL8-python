#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""补齐 2026328 期的 points_from_sources 行 + other_numbers(胆图) 数据。"""
import csv
import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "data" / "scripts" / "ops"))

import extract_points_from_xls as ep
import parse_other_numbers as pn

CSV = ROOT / "data" / "storage" / "points" / "points_from_sources.csv"
FIELDS = ep.FIELDS


def step1() -> dict:
    row = ep.extract(str(ROOT / "data" / "validation" / "file" / "2026328-点位图.xls"))
    print("[extract]", {k: row.get(k) for k in ("period", "name_period", "points", "points_count",
                                                "repeat_high", "edge_high_left", "edge_high_right", "cold_high")})
    return row


def append_row(row: dict) -> None:
    with open(CSV, encoding="utf-8-sig", newline="") as fh:
        rows = list(csv.DictReader(fh))
    have = {r["period"] for r in rows}
    if row.get("period") in have:
        print(f"[skip] {row['period']} 已在 {CSV.name}")
        return
    rows.append({k: row.get(k, "") for k in FIELDS})
    with open(CSV, "w", encoding="utf-8-sig", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=FIELDS, extrasaction="ignore")
        w.writeheader()
        w.writerows(rows)
    print(f"[append] {row['period']} -> {CSV.name}，现有 {len(rows)} 行")


def step3(period: str = "2026328") -> dict:
    info = pn.parse_file(ROOT / "data" / "validation" / "file" / f"{period}-胆图.xls", period)
    print("[胆图]", {k: (v if not isinstance(v, list) else f"list[{len(v)}]") for k, v in info.items()})
    for k in ("dan_groups", "kill_groups", "kill_groups2", "dan_groups_yiyuan",
              "dan_groups_sijing2", "dan_groups_sijing3", "dan_tails", "dan_codes_20"):
        if info.get(k):
            v = info[k]
            print("   ", k, v if not isinstance(v, list) or not v or not isinstance(v[0], list) else v)
    return info


def merge_other(info: dict, period: str = "2026328") -> None:
    out = ROOT / "data" / "storage" / "points" / "other_numbers.json"
    data = json.loads(out.read_text(encoding="utf-8"))
    hist = pn.load_history()
    per = dict(info)
    if period not in hist:
        pass
    per["file_sources"] = per.get("file_sources", {})
    per["patterns"] = pn.pattern_stats(period, hist) if period in hist else {}
    keys = ("dan_codes_20", "replay_20", "dan_tails", "dan_groups", "dan_groups_yiyuan",
            "dan_groups_sijing2", "dan_groups_sijing3", "kill_groups", "kill_groups2",
            "replay_hit_count")
    per["summary"] = {k: per.get(k) for k in keys}
    per["summary"]["draw"] = None
    data["periods"][period] = per
    data["draws_loaded"] = len(hist)
    out.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"[merge] other_numbers.json -> periods={sorted(data['periods'])}")


def main() -> int:
    row = step1()
    dp = ROOT / "data" / "storage" / "raw" / "daily_points.txt"
    first = dp.read_text(encoding="utf-8").splitlines()[0]
    print("[daily_points 首行]", first.strip()[:120])
    ok = first.split("points:")[1].strip() == (row.get("points") or "")
    print("[对账] 与 daily_points 首行一致:", ok)
    if not ok:
        print("[WARN] 不一致，停止写入", file=sys.stderr)
        return 1
    append_row(row)
    if "--other" in sys.argv:
        merge_other(step3())
    return 0


if __name__ == "__main__":
    sys.exit(main())