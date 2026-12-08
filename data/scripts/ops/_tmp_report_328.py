#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""按 327 期人工版格式，输出 2026328 的 13 项多维明细。"""
import csv
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
DATA = ROOT / "data"
PERIOD = "2026328"
PREV = "2026327"

FUSION20 = "59 27 57 75 76 29 50 52 20 23 66 28 56 77 11 15 49 53 31 60"


def f(nums):
    return " ".join(f"{int(n):02d}" for n in sorted(nums))


def load_draws():
    out = {}
    for line in (DATA / "storage/raw/kl8_history_final.txt").read_text(encoding="utf-8").splitlines():
        m = re.search(r"period:(\d{7}).*?numbers:([\d\-]+)", line)
        if m:
            out[m.group(1)] = {int(t) for t in m.group(2).split("-")}
    return out


def load_points():
    out = {}
    for line in (DATA / "storage/raw/daily_points.txt").read_text(encoding="utf-8").splitlines():
        m = re.search(r"period:(\d{7}),points:([\d\s]+)", line)
        if m:
            out[m.group(1)] = [int(t) for t in m.group(2).split()]
    return out


def main():
    draws = load_draws()
    points = load_points()
    p = int(PERIOD)
    prev, prev2 = draws[f"{p-1:07d}"], draws[f"{p-2:07d}"]
    pts = set(points[PERIOD])

    rep = pts & prev
    edge = {n for n in prev for n in (n - 1, n + 1) if 1 <= n <= 80} - prev
    horse = {n for n in prev for n in (n - 2, n + 2) if 1 <= n <= 80}
    s = sorted(pts)
    pairs = [(a, b) for a, b in zip(s, s[1:]) if b - a == 1]
    lian = {n for a, b in pairs for n in (a, b)}
    rep2 = pts & prev2
    edge2 = {n for n in prev2 for n in (n - 1, n + 1) if 1 <= n <= 80} - prev2 - prev

    print("① 点位（20 码）", f(pts))
    print(f"\n② 重码（{p-1} 开出、{len(rep)} 个）", f(rep))
    print(f"\n③ 边码（{p-1} ±1、剔重码，{len(edge)} 个）", f(edge))
    print(f"\n④ 马步（{p-1} ±2，{len(horse)} 个）", f(horse))
    print(f"   其中与点位重合（{len(horse & pts)} 个）：", f(horse & pts))
    print(f"\n⑤ 连码（点位内成对，{len(pairs)} 对）",
          " / ".join(f"{a:02d}-{b:02d}" for a, b in pairs), "→ 成员", f(lian))
    print(f"\n⑥ 隔一重码（∩{p-2} 的 {f(prev2)}，{len(rep2)} 个）", f(rep2))
    print(f"\n⑦ 隔一边码（与 {p-2} ±1、剔 {p-2}/{p-1}，{len(edge2)} 个）", f(edge2))
    print(f"\n⑧ 上期关联（重码+边码，{len(rep | edge)} 个）", f(rep | edge))
    print(f"   隔期关联（隔一重+隔一边，{len(rep2 | edge2)} 个）", f(rep2 | edge2))

    # ⑨ 三高：来自 points_from_sources.csv（源表点位图自带）
    with open(DATA / "storage/points/points_from_sources.csv", encoding="utf-8-sig") as fh:
        row = [r for r in csv.DictReader(fh) if r["period"] == PERIOD][0]

    def sp(x):
        return [int(t) for t in (x or "").split() if t.strip()]
    rh = sp(row["repeat_high"])
    el, er = sp(row["edge_high_left"]), sp(row["edge_high_right"])
    ch = sp(row["cold_high"])
    print(f"\n⑨ 三高")
    print(f"   重高（{len(rh)}）：", f(rh))
    print(f"   边高（{len(el)}左+{len(er)}右={len(set(el) | set(er))}）：", f(set(el) | set(er)),
          f"   [左 {f(el)} / 右 {f(er)}]")
    print(f"   冷高（{len(ch)}）：", f(ch))

    # ⑩⑪⑫ 胆组/杀号/胆尾
    other = json.loads((DATA / "storage/points/other_numbers.json").read_text(encoding="utf-8"))
    o = other["periods"][PERIOD]
    dg = o.get("dan_groups") or []
    kg = o.get("kill_groups") or []
    kg2 = o.get("kill_groups2") or []
    print(f"\n⑩ 胆组（{len(dg)} 组）", " / ".join(" ".join(g) for g in dg))
    print(f"\n⑪ 杀号（{len(kg)} 组）", " / ".join(" ".join(g) for g in kg))
    print(f"   杀号2（{len(kg2)} 组）：", " / ".join(" ".join(g) for g in kg2))
    tails = o.get("dan_tails")
    print(f"\n⑫ 胆尾：", (" ".join(map(str, tails)) if tails else f"{PERIOD} 源文件未抽到（该期胆图缺胆尾列），暂无"))
    print(f"\n⑬ 融合主推（20 码）", FUSION20)

    # 分档
    q = json.loads((DATA / "storage/points/quality_2026328.json").read_text(encoding="utf-8"))
    cats = {r["num"]: r["cats"] for r in q["ranked"]}
    buckets = {}
    for n, cs in cats.items():
        sc = sum(1.0 for c in cs if c != "连码") + (0.5 if "连码" in cs else 0.0)
        buckets.setdefault(sc, []).append((int(n), "点位" in cs, cs))
    print("\n分档\t号码")
    for sc in sorted(buckets, reverse=True):
        items = sorted(buckets[sc])
        flag = "点位内" if any(x[1] for x in items) and not all(x[1] for x in items) else ("非点位" if not any(x[1] for x in items) else "点位内")
        detail = []
        for num, inp, cs in items:
            tag = "+".join(c.replace("码", "") for c in cs if c != "点位") or "点位"
            detail.append(f"{num:02d}({tag})")
        print(f"{sc:g}\t{f([x[0] for x in items])}   [{flag}]")
        if sc >= 1.5:
            print(f"    {' ｜ '.join(detail)}")


if __name__ == "__main__":
    main()