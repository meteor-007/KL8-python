# -*- coding: utf-8 -*-
"""点位 × 马步 × 重码 × 连码 的组合质量分析 + 指定期优质号排序。

用法：PYTHONPATH=. python data/scripts/ops/quality_numbers.py --period 2026327
产物：data/storage/points/quality_2026327.json（同时打印历史组合条件命中率）
"""
from __future__ import annotations

import argparse
import json
import math
from pathlib import Path

BASE = Path(__file__).resolve().parent
DATA = BASE.parent.parent
OUT_DIR = DATA / "storage" / "points"
N = 80
K = 20


def load():
    import sys
    sys.path.insert(0, str(BASE))
    from parse_other_numbers import load_history
    import csv
    draws = {p: sorted(int(x) for x in v) for p, v in load_history().items()}
    points = {}
    with open(DATA / "storage" / "points" / "points_from_sources.csv", encoding="utf-8-sig") as f:
        for r in csv.DictReader(f):
            ps = [int(x) for x in r["points"].split() if x.strip()]
            if len(ps) == 20:
                points[r["period"]] = ps
    return draws, points


def cats_for(period: str, periods: list[str], draws: dict, points: dict) -> dict[int, set[str]]:
    """该期每个号码命中的维度（预测期只用开奖前数据）。"""
    out = {n: set() for n in range(1, N + 1)}
    pts = set(points.get(period, []))
    for n in pts:
        out[n].add("点位")
    if period in periods:
        i = periods.index(period)
    else:
        i = len(periods)
    if i >= 1:
        prev = set(draws[periods[i - 1]])
        for n in prev:
            out[n].add("重码")
            for m in (n - 2, n + 2):
                if 1 <= m <= N:
                    out[m].add("马步")
        for n in prev:
            for m in (n - 1, n + 1):
                if 1 <= m <= N and m not in prev:
                    out[m].add("边码")
        for n in pts:
            for m in (n - 1, n + 1):
                if m in pts:
                    out[n].add("连码")
                    out[m].add("连码")
    return out


def rates(draws, points):
    periods = [p for p in sorted(draws) if p in points]
    combos = {
        "点位": lambda c: "点位" in c,
        "重码": lambda c: "重码" in c,
        "马步": lambda c: "马步" in c,
        "边码": lambda c: "边码" in c,
        "连码": lambda c: "连码" in c,
        "点位∩重码": lambda c: {"点位", "重码"} <= c,
        "点位∩马步": lambda c: {"点位", "马步"} <= c,
        "点位∩边码": lambda c: {"点位", "边码"} <= c,
        "点位∩连码": lambda c: {"点位", "连码"} <= c,
        "点位∩重码∩马步": lambda c: {"点位", "重码", "马步"} <= c,
        "点位∩边码∩马步": lambda c: {"点位", "边码", "马步"} <= c,
        "点位∩(重码∪马步)": lambda c: "点位" in c and ("重码" in c or "马步" in c),
        "点位∩(重码∪马步∪边码)": lambda c: "点位" in c and bool(c & {"重码", "马步", "边码"}),
        "点位∩(重码∪马步∪边码∪连码)": lambda c: "点位" in c and bool(c & {"重码", "马步", "边码", "连码"}),
    }
    res = {}
    for name, fn in combos.items():
        num = hit = 0
        per_period = []
        for p in periods:
            cats = cats_for(p, sorted(draws), draws, points)
            d = set(draws[p])
            ns = [n for n in range(1, N + 1) if fn(cats[n])]
            num += len(ns)
            h = len(set(ns) & d)
            hit += h
            if ns:
                per_period.append(h / len(ns))
        rate = hit / num
        p0 = K / N
        z = (rate - p0) / math.sqrt(p0 * (1 - p0) / num) if num else 0
        res[name] = {"numbers": num, "hit_rate": round(rate, 4),
                     "vs_random_pp": round((rate - p0) * 100, 2), "z": round(z, 2),
                     "mean_per_period": round(sum(per_period) / len(per_period), 3) if per_period else None}
    return res, periods


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--period", default="2026327")
    args = ap.parse_args()
    draws, points = load()
    periods = sorted(draws)
    table, _ = rates(draws, points)

    cats = cats_for(args.period, periods, draws, points)
    sc = {}
    for n in range(1, N + 1):
        c = cats[n]
        s = 0.0
        s += 1.0 * ("点位" in c)
        s += 1.0 * ("重码" in c)
        s += 1.0 * ("马步" in c)
        s += 1.0 * ("边码" in c)
        s += 0.5 * ("连码" in c)
        sc[n] = s
    order = sorted(sc, key=lambda n: (-sc[n], n))
    tiers = {"S": [], "A": [], "B": []}
    for n in order:
        if "点位" not in cats[n]:
            continue
        if sc[n] >= 3.0:
            tiers["S"].append(n)
        elif sc[n] >= 2.0:
            tiers["A"].append(n)
        else:
            tiers["B"].append(n)
    out = {"period": args.period, "tiers": {k: [f"{n:02d}" for n in v] for k, v in tiers.items()},
           "ranked": [{"num": f"{n:02d}", "score": sc[n], "cats": sorted(cats[n])} for n in order],
           "history": table}
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    (OUT_DIR / f"quality_{args.period}.json").write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps(out, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()