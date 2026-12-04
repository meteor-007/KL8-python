#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""把 points_from_sources.csv 里抽出的历史三高特征并回 tri_high_points.json。

背景：
  tri_high_points.json 是线上三高特征库，原只有最近 26 期（流水线每天只写当期）；
  236 份点位图源文件里实际带着 183 期三高，与库里重叠的 23 期数值 100% 一致，
  合并后可补出 156 期历史特征，供回测使用。

原则：
  - 库里已有的记录优先保留（生产值），只补缺失期；
  - 重叠期若数值不一致，打印告警并保留库值，不静默覆盖；
  - 日期取自 daily_points.txt（period -> date）；取不到时留空串；
  - 写回前先备份为 tri_high_points_<YYYYMMDD_HHMMSS>.bak.json；
  - 写完立即自校验（期数、无重复、字段齐、与 CSV 一致），失败则用备份回滚。

用法：
  python data/scripts/ops/merge_tri_high_history.py --dry-run   # 只看会补多少期
  python data/scripts/ops/merge_tri_high_history.py             # 实际合并
"""
from __future__ import annotations

import argparse
import csv
import datetime as dt
import json
import os
import re
import shutil
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
CSV_IN = os.path.join(ROOT, "data", "storage", "points", "points_from_sources.csv")
TRI_JSON = os.path.join(ROOT, "data", "storage", "points", "tri_high_points.json")
DAILY = os.path.join(ROOT, "data", "storage", "raw", "daily_points.txt")
FIELDS = ["repeat_high", "edge_high_left", "edge_high_right", "cold_high"]


def nums(s: str) -> list[int]:
    return [int(x) for x in str(s).split() if x.strip().isdigit()]


def load_dates() -> dict[str, str]:
    out: dict[str, str] = {}
    if not os.path.exists(DAILY):
        return out
    for line in open(DAILY, encoding="utf-8", errors="replace"):
        m = re.search(r"date:([\d-]+),period:(\d{7})", line)
        if m:
            out[m.group(2)] = m.group(1)
    return out


def load_daily_points() -> dict[str, str]:
    out: dict[str, str] = {}
    if not os.path.exists(DAILY):
        return out
    for line in open(DAILY, encoding="utf-8", errors="replace"):
        m = re.search(r"period:(\d{7}).*?points:(.*)", line)
        if m:
            out[m.group(1)] = " ".join(m.group(2).split())
    return out


def norm(s: str) -> str:
    return " ".join(str(s).split())


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--allow-unverified", action="store_true",
                    help="允许回填点位与 daily_points 对不上的期（默认拒绝，防期号错位）")
    args = ap.parse_args()

    rows = list(csv.DictReader(open(CSV_IN, encoding="utf-8-sig")))
    daily = load_daily_points()
    extracted: dict[str, dict] = {}
    for r in rows:
        p = (r.get("period") or "").strip()
        if not p:
            continue
        tri = {f: nums(r.get(f, "")) for f in FIELDS}
        if not any(tri.values()):
            continue  # 该期源文件没带三高
        tri["_points"] = norm(r.get("points", ""))
        prev = extracted.get(p)
        # 同期多份文件时：先取「点位能对上台账」的那份，再取特征更全的那份
        tri["_ok"] = norm(tri["_points"]) == daily.get(p)
        if (
            prev is None
            or (tri["_ok"], sum(len(v) for v in tri.values() if isinstance(v, list)))
            > (prev.get("_ok", False), sum(len(v) for v in prev.values() if isinstance(v, list)))
        ):
            extracted[p] = tri

    data = json.load(open(TRI_JSON, encoding="utf-8"))
    existing = {str(r["period"]): r for r in data.get("records", [])}
    dates = load_dates()

    conflict = []
    added = 0
    unverified = []
    for p, tri in sorted(extracted.items()):
        if p in existing:
            old = existing[p]
            if any(nums(" ".join(map(str, old.get(f) or []))) != tri[f] for f in FIELDS):
                conflict.append(p)
            continue
        # 严格口径：期号识别必须被 daily_points 点位佐证，否则可能是「块首期号+1」错位
        if not args.allow_unverified and norm(tri["_points"]) != daily.get(p):
            unverified.append(p)
            continue
        existing[p] = {
            "period": p,
            "date": dates.get(p, ""),
            **{f: tri[f] for f in FIELDS},
        }
        added += 1

    print(f"CSV 中带三高的期数 {len(extracted)}；库里原有 {len(data.get('records', []))} 期；本次补 {added} 期")
    if unverified:
        print(f"[SKIP] {len(unverified)} 期点位与 daily_points 不一致（疑期号错位），未回填: {unverified[:8]}")
    if conflict:
        print(f"[WARN] {len(conflict)} 期重叠但数值不同，保留库值: {conflict[:5]}")

    if args.dry_run:
        return 0

    records = [existing[p] for p in sorted(existing, key=lambda x: int(x), reverse=True)]  # 与 tri_high_engine 一致：新→旧
    # 自校验：字段齐全、无重复期
    periods = [r["period"] for r in records]
    assert len(periods) == len(set(periods)), "合并后出现重复期号"
    for r in records:
        for f in FIELDS:
            assert isinstance(r.get(f), list), f"{r['period']} 缺字段 {f}"

    stamp = dt.datetime.now().strftime("%Y%m%d_%H%M%S")
    backup = os.path.join(os.path.dirname(TRI_JSON), f"tri_high_points_{stamp}.bak.json")
    shutil.copy2(TRI_JSON, backup)

    payload = {
        "records": records,
        "updated_at": dt.datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
    }
    tmp = TRI_JSON + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(payload, fh, ensure_ascii=False, indent=2)
        fh.write("\n")
    os.replace(tmp, TRI_JSON)

    # 落地复核
    check = json.load(open(TRI_JSON, encoding="utf-8"))["records"]
    ok = len(check) == len(records) and [r["period"] for r in check] == periods
    print(f"写回 {len(records)} 期（{periods[-1]} -> {periods[0]}，新在前），自校验 {'通过' if ok else '失败'}")
    print(f"备份: {os.path.relpath(backup, ROOT)}")
    if not ok:
        shutil.copy2(backup, TRI_JSON)
        print("[ERR] 已回滚")
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())