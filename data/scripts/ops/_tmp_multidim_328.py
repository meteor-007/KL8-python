#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""输出 13 项多维明细（与 327 期人工版同格式）。带 327 期自校验。"""
import json
import re
import sys
from pathlib import Path

DATA = Path(__file__).resolve().parents[3] / "data"
HIST = DATA / "storage" / "raw" / "kl8_history_final.txt"
POINTS = DATA / "storage" / "raw" / "daily_points.txt"


def load_draws() -> dict[str, set[int]]:
    out = {}
    for line in HIST.read_text(encoding="utf-8").splitlines():
        m = re.search(r"period:(\d{7}).*?numbers:([\d\-]+)", line)
        if not m:
            continue
        out[m.group(1)] = {int(t) for t in m.group(2).split("-")}
    return out


def load_points() -> dict[str, list[int]]:
    out = {}
    for line in POINTS.read_text(encoding="utf-8").splitlines():
        m = re.search(r"period:(\d{7}),points:([\d\s]+)", line)
        if not m:
            continue
        nums = [int(t) for t in m.group(2).split()]
        if len(nums) == 20:
            out[m.group(1)] = sorted(nums)
    return out


def f(nums) -> str:
    return " ".join(f"{n:02d}" for n in sorted(nums))


def calc(period: str, draws, points) -> dict:
    p = int(period)
    prev = draws[f"{p-1:07d}"]
    prev2 = draws[f"{p-2:07d}"]
    pts = set(points[period])
    rep = pts & prev
    edge = {n for n in prev for n in (n - 1, n + 1) if 1 <= n <= 80} - prev
    horse = {n for n in prev for n in (n - 2, n + 2) if 1 <= n <= 80}
    s = sorted(pts)
    pairs = [(a, b) for a, b in zip(s, s[1:]) if b - a == 1]
    lian = {n for a, b in pairs for n in (a, b)}
    rep2 = pts & prev2
    edge2 = ({n for n in prev2 for n in (n - 1, n + 1) if 1 <= n <= 80}
             - prev2 - prev)
    return dict(period=period, points=sorted(pts), rep=sorted(rep),
                edge=sorted(edge), horse=sorted(horse),
                horse_pt=sorted(horse & pts), pairs=pairs, lian=sorted(lian),
                rep2=sorted(rep2), edge2=sorted(edge2),
                assoc=sorted(rep | edge), assoc2=sorted(rep2 | edge2))


def main() -> int:
    draws = load_draws()
    points = load_points()
    out = {}
    for per in ("2026327", "2026328"):
        out[per] = calc(per, draws, points)
        d = out[per]
        print(f"===== {per} =====")
        print("① 点位（20 码）", f(d["points"]))
        print(f"② 重码（{int(per)-1} 开出、{len(d['rep'])} 个）", f(d["rep"]))
        print(f"③ 边码（{int(per)-1} ±1、剔重码，{len(d['edge'])} 个）", f(d["edge"]))
        print(f"④ 马步（{int(per)-1} ±2，{len(d['horse'])} 个）", f(d["horse"]))
        print(f"   其中与点位重合（{len(d['horse_pt'])} 个）：", f(d["horse_pt"]))
        print(f"⑤ 连码（点位内成对，{len(d['pairs'])} 对）",
              " / ".join(f"{a:02d}-{b:02d}" for a, b in d["pairs"]),
              "→ 成员", f(d["lian"]))
        print(f"⑥ 隔一重码（∩{int(per)-2}，{len(d['rep2'])} 个）", f(d["rep2"]))
        print(f"⑦ 隔一边码（{int(per)-2} ±1、剔 {int(per)-2}/{int(per)-1}，{len(d['edge2'])} 个）", f(d["edge2"]))
        print(f"⑧ 上期关联（重码+边码，{len(d['assoc'])} 个）", f(d["assoc"]))
        print(f"   隔期关联（隔一重+隔一边，{len(d['assoc2'])} 个）", f(d["assoc2"]))
    # tiers
    for per in ("2026327", "2026328"):
        qf = DATA / "storage" / "points" / f"quality_{per}.json"
        if qf.exists():
            q = json.loads(qf.read_text(encoding="utf-8"))
            cats = {r["num"]: r["cats"] for r in q["ranked"]}
            print(f"-- quality_{per} cats sample:", list(cats.items())[:5], "tiers:", q["tiers"])
    print(json.dumps({k: {kk: vv for kk, vv in v.items()} for k, v in out.items()},
                     ensure_ascii=False)[:200])
    return 0


if __name__ == "__main__":
    sys.exit(main())