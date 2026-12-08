#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""多维明细（点位/重码/边码/马步/连码/隔期/三高/胆组/杀号/胆尾/融合主推/分档）。

用途：把每天研报里原本"只给融合 20 码"这一层，展开成 ①~⑬ 的可核对维度清单，
并给出「点位×形态」的分档表（与 quality_numbers.py 的维度口径完全一致）。

口径（与 2026327 期人工版逐项对过）：
  ② 重码 = 点位 ∩ 上期开奖
  ③ 边码 = (上期开奖 ±1) − 上期开奖            ← 不裁点位，是全量边码池
  ④ 马步 = 上期开奖 ±2（不剔重码），并单独给"与点位重合"
  ⑤ 连码 = 点位内相邻成对
  ⑥ 隔一重码 = 点位 ∩ 上上期开奖
  ⑦ 隔一边码 = (上上期开奖 ±1) − 上上期 − 上期
  ⑧ 上期关联 = 重码 ∪ 边码；隔期关联 = 隔一重 ∪ 隔一边
  ⑨ 三高 = 源表点位图自带的 重高 / 边高(左+右) / 冷高
  ⑧ 分档分 = 点位 1 + 重码 1 + 边码 1 + 马步 1 + 连码 0.5

用法：
    python scripts/ops/multidim_report.py --period 2026328
    python scripts/ops/multidim_report.py --period 2026328 --out storage/reports/多维明细_2026328.md
"""
from __future__ import annotations

import argparse
import csv
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
DATA = ROOT / "data"
HIST = DATA / "storage" / "raw" / "kl8_history_final.txt"
POINTS = DATA / "storage" / "raw" / "daily_points.txt"
SRC_CSV = DATA / "storage" / "points" / "points_from_sources.csv"
OTHER_JSON = DATA / "storage" / "points" / "other_numbers.json"
QUALITY = DATA / "storage" / "points" / "quality_{period}.json"
FUSION = DATA / "storage" / "points" / "fusion_pick.json"


def f(nums) -> str:
    return " ".join(f"{int(n):02d}" for n in sorted(nums))


def load_draws() -> dict[str, set[int]]:
    out = {}
    if not HIST.exists():
        return out
    for line in HIST.read_text(encoding="utf-8").splitlines():
        m = re.search(r"period:(\d{7}).*?numbers:([\d\-]+)", line)
        if m:
            out[m.group(1)] = {int(t) for t in m.group(2).split("-")}
    return out


def load_points() -> dict[str, list[int]]:
    out = {}
    if not POINTS.exists():
        return out
    for line in POINTS.read_text(encoding="utf-8").splitlines():
        m = re.search(r"period:(\d{7}),points:([\d\s]+)", line)
        if m:
            out[m.group(1)] = [int(t) for t in m.group(2).split()]
    return out


def load_source_row(period: str) -> dict:
    if not SRC_CSV.exists():
        return {}
    with open(SRC_CSV, encoding="utf-8-sig", newline="") as fh:
        for r in csv.DictReader(fh):
            if r.get("period") == period:
                return r
    return {}


def _split(s: str) -> list[int]:
    return [int(t) for t in (s or "").split() if t.strip().isdigit()]


def build(period: str) -> list[str]:
    """返回该期的 markdown 明细行（不写文件）。缺数据的分项降级为「—」。"""
    p = int(period)
    draws, points = load_draws(), load_points()
    prev_key, prev2_key = f"{p - 1:07d}", f"{p - 2:07d}"
    prev, prev2 = draws.get(prev_key, set()), draws.get(prev2_key, set())
    pts = set(points.get(period, []))

    L: list[str] = []
    A = L.append
    A(f"## 十一、多维明细（{period} 期 · ①~⑬ 全维度核对）")
    A("")

    if not pts:
        A("> ⚠️ 本期点位未录入（daily_points.txt 缺该期），以下维度无法计算。")
        return L

    A(f"**① 点位（{len(pts)} 码）**　{f(pts)}")
    A("")

    if prev:
        rep = pts & prev
        edge = {n for n in prev for n in (n - 1, n + 1) if 1 <= n <= 80} - prev
        horse = {n for n in prev for n in (n - 2, n + 2) if 1 <= n <= 80}
        A(f"**② 重码（{prev_key} 开出、{len(rep)} 个）**　{f(rep) if rep else '—'}")
        A("")
        A(f"**③ 边码（{prev_key} ±1、剔重码，{len(edge)} 个）**　{f(edge) if edge else '—'}")
        A("")
        A(f"**④ 马步（{prev_key} ±2，{len(horse)} 个）**　{f(horse) if horse else '—'}　"
          f"其中与点位重合（{len(horse & pts)} 个）：{f(horse & pts) if horse & pts else '—'}")
        A("")
    else:
        rep = edge = horse = set()
        A(f"> ⚠️ 缺上期（{prev_key}）开奖，②③④ 无法计算。")
        A("")

    s = sorted(pts)
    pairs = [(a, b) for a, b in zip(s, s[1:]) if b - a == 1]
    lian = {n for a, b in pairs for n in (a, b)}
    A(f"**⑤ 连码（点位内成对，{len(pairs)} 对）**　"
      + (" / ".join(f"{a:02d}-{b:02d}" for a, b in pairs) if pairs else "—")
      + (f"　→ 成员 {f(lian)}" if lian else ""))
    A("")

    if prev2:
        rep2 = pts & prev2
        edge2 = {n for n in prev2 for n in (n - 1, n + 1) if 1 <= n <= 80} - prev2 - prev
        A(f"**⑥ 隔一重码（∩{prev2_key}，{len(rep2)} 个）**　{f(rep2) if rep2 else '—'}")
        A("")
        A(f"**⑦ 隔一边码（{prev2_key} ±1、剔 {prev2_key}/{prev_key}，{len(edge2)} 个）**　"
          f"{f(edge2) if edge2 else '—'}")
        A("")
        A(f"**⑧ 上期关联（重码+边码，{len(rep | edge)} 个）**　{f(rep | edge) if rep | edge else '—'}")
        A(f"　隔期关联（隔一重+隔一边，{len(rep2 | edge2)} 个）：{f(rep2 | edge2) if rep2 | edge2 else '—'}")
        A("")
    else:
        rep2 = edge2 = set()
        A(f"> ⚠️ 缺上上期（{prev2_key}）开奖，⑥⑦⑧ 部分无法计算。")
        A("")

    row = load_source_row(period)
    rh = _split(row.get("repeat_high", ""))
    el, er = _split(row.get("edge_high_left", "")), _split(row.get("edge_high_right", ""))
    ch = _split(row.get("cold_high", ""))
    A("**⑨ 三高**（源表点位图自带）")
    A("")
    A(f"- 重高（{len(rh)}）　{f(rh) if rh else '—'}")
    A(f"- 边高（左 {len(el)} + 右 {len(er)} = {len(set(el) | set(er))}）　"
      f"{f(set(el) | set(er)) if set(el) | set(er) else '—'}")
    A(f"- 冷高（{len(ch)}）　{f(ch) if ch else '—'}")
    A("")

    other = {}
    if OTHER_JSON.exists():
        try:
            other = json.loads(OTHER_JSON.read_text(encoding="utf-8")).get("periods", {}).get(period, {})
        except Exception:
            other = {}
    if not other:
        try:
            hist = json.loads((DATA / "storage/points/other_numbers_history.json").read_text(encoding="utf-8"))
            other = hist.get("records", {}).get(period, {})
        except Exception:
            other = {}

    dg = other.get("dan_groups") or []
    kg = other.get("kill_groups") or []
    kg2 = other.get("kill_groups2") or []
    tails = other.get("dan_tails")
    A(f"**⑩ 胆组（{len(dg)} 组）**　" + (" / ".join(" ".join(g) for g in dg) if dg else "—"))
    A("")
    A(f"**⑪ 杀号（{len(kg)} 组）**　" + (" / ".join(" ".join(g) for g in kg) if kg else "—"))
    A("")
    A(f"　杀号2（{len(kg2)} 组）：" + (" / ".join(" ".join(g) for g in kg2) if kg2 else "—"))
    A("")
    A("**⑫ 胆尾**　" + (" ".join(str(t) for t in tails) if tails else
                     "该期胆图未提供胆尾列（源表缺项），暂无"))
    A("")

    picks = []
    if FUSION.exists():
        try:
            fp = json.loads(FUSION.read_text(encoding="utf-8"))
            if str(fp.get("period")) == period:
                picks = list(fp.get("picks") or [])
        except Exception:
            picks = []
    A(f"**⑬ 融合主推（{len(picks) or '—'} 码）**　{f(picks) if picks else '—'}")
    A("")

    qf = Path(str(QUALITY).format(period=period))
    if not qf.exists():
        A("> ⚠️ 缺 quality 产物，分档表跳过（先跑 scripts/ops/quality_numbers.py）。")
        return L

    q = json.loads(qf.read_text(encoding="utf-8"))
    cats = {r["num"]: r["cats"] for r in q.get("ranked", [])}
    buckets: dict[float, list] = {}
    for num, cs in cats.items():
        sc = sum(1.0 for c in cs if c != "连码") + (0.5 if "连码" in cs else 0.0)
        buckets.setdefault(sc, []).append((int(num), "点位" in cs, cs))

    A("### 分档（点位 1 + 重码 1 + 边码 1 + 马步 1 + 连码 0.5）")
    A("")
    A("| 分 | 号码 | 构成 |")
    A("| --- | --- | --- |")
    for sc in sorted(buckets, reverse=True):
        if sc <= 0:
            continue
        items = sorted(buckets[sc])
        nums = f([x[0] for x in items])
        tags = "；".join(
            f"{num:02d}=" + "+".join(c for c in cs) for num, inp, cs in items
        ) if sc >= 1.5 else "（单维，略）"
        A(f"| {sc:g} | {nums} | {tags} |")
    zero = sorted(n for sc, items in buckets.items() if sc <= 0 for n in [x[0] for x in items])
    if zero:
        A("")
        A(f"**0 分（{len(zero)} 个，非点位且不沾任何形态）**　{f(zero)}")
    A("")
    return L


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--period", required=True)
    ap.add_argument("--out", default="")
    args = ap.parse_args()
    lines = build(args.period)
    text = "\n".join(lines) + "\n"
    if args.out:
        out = Path(args.out)
        if not out.is_absolute():
            out = DATA / out
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(text, encoding="utf-8")
        print(f"[ok] {out}")
    else:
        sys.stdout.write(text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())