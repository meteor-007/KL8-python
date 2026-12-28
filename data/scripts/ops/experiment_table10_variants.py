# -*- coding: utf-8 -*-
"""表10「同数值」口径变体实验 (195 期, 无未来函数)。

问题
----
现有口径B = 各遗漏层最大值前三/最小值前三里的"并列号码"全集(rf_numbers)。
195 期实测 25.86% / Lift 1.03x, 无优势。本脚本检验: 把同数值池与其它确定性条件
(今日点位 / 重码 / 交叉) 组合后, 是否存在可利用的边际。

候选口径 (全部只依赖目标期之前已开奖数据 + 当日点位)
------------------------------------------------
 A  rf 全池            = chart3.rf_numbers                     (现行基线)
 B  rf ∩ 点位          = chart3.rf_point_resonance
 C  极值池 ∩ 点位      = chart3.point_matches  (max/min 极值并集 ∩ 点位)
 D  交叉 ∩ 点位        = chart3.cross_point_resonance (max_set ∩ min_set ∩ 点位)
 E  最大值侧 ∩ 点位    = matrix.max 号码 ∪ ∩ 点位
 F  最小值侧 ∩ 点位    = matrix.min 号码 ∪ ∩ 点位
 G  截断: |rf|>12 时取 rf∩点位, 否则 rf
 H  rf ∩ 近3期开奖重码

统计
----
每口径: 票数/命中/命中率/Lift/单侧 z 与 p; ≥1 中的期数与比例; 平均池大小;
        及前 130 期(train) / 后 65 期(test) 分段表现 —— 用于判断是否为全样本过拟合。

用法
----
  python data/scripts/ops/experiment_table10_variants.py
  python data/scripts/ops/experiment_table10_variants.py --json out.json
"""
from __future__ import annotations

import argparse
import json
import math
import sys
from pathlib import Path

DATA = Path(__file__).resolve().parents[2]
for _p in (str(DATA), str(DATA / "backend")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

BASELINE = 0.25
Z_ONE_SIDE = 1.0  # 单侧 z 用连续修正


def _fmt(nums) -> str:
    return " ".join(f"{n:02d}" for n in sorted(nums))


def _score(pools, draws, label: str) -> dict:
    votes = sum(len(p) for p in pools)
    hits = sum(len(p & d) for p, d in zip(pools, draws))
    at_least_one = sum(1 for p, d in zip(pools, draws) if p & d)
    rate = hits / votes if votes else 0.0
    lift = rate / BASELINE if votes else 0.0
    z = (hits - votes * BASELINE) / math.sqrt(votes * BASELINE * (1 - BASELINE)) if votes else 0.0
    p = 0.5 * math.erfc(z / math.sqrt(2))
    return {
        "口径": label, "票数": votes, "命中": hits,
        "命中率": round(rate * 100, 2), "Lift": round(lift, 3),
        "z": round(z, 2), "p": round(p, 4),
        "≥1中": f"{at_least_one}/{len(pools)}",
        "均池": round(votes / len(pools), 1) if pools else 0,
    }


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--json", default=None)
    ap.add_argument("--from", dest="fp", type=int, default=0)
    ap.add_argument("--limit", type=int, default=200)
    args = ap.parse_args()

    from backend.modules.table10_shadow.service import (
        compute_table10_for_period, _load_chronological_draws,
    )
    chron = _load_chronological_draws()
    draws = {p: ns for p, ns in chron}
    recent = [p for p, _ in chron]

    import csv
    pts = {}
    with open(DATA / "storage" / "points" / "points_from_sources.csv",
              encoding="utf-8-sig", newline="") as f:
        for row in csv.DictReader(f):
            p = (row.get("period") or "").strip()
            s = (row.get("points") or "").strip()
            if p.isdigit() and s:
                nums = {int(x) for x in s.replace(",", " ").split() if x.isdigit()}
                if len(nums) >= 10:
                    pts[int(p)] = nums

    periods = sorted(p for p in pts if p in draws and p >= args.fp)[-args.limit:]
    variants = {k: [] for k in "ABCDEFGH"}
    ys = []
    for p in periods:
        r = compute_table10_for_period(p)
        if r.get("status") != "success" or not r.get("is_drawn"):
            continue
        c3 = r["chart3"]
        rf = set(c3["rf_numbers"])
        mx, mn = set(), set()
        for layer in c3["matrix"]:
            mx |= {it["num"] for it in layer["max"]}
            mn |= {it["num"] for it in layer["min"]}
        pt = c3.get("point_matches") or []
        pt = set(pt)
        idx = recent.index(p) if p in recent else -1
        last3 = set()
        for j in range(1, 4):
            if idx - j >= 0:
                last3 |= draws.get(recent[idx - j], set())
        variants["A"].append(rf)
        variants["B"].append(rf & pt)
        variants["C"].append((mx | mn) & pt)
        variants["D"].append(set(c3.get("cross_point_resonance") or []))
        variants["E"].append(mx & pt)
        variants["F"].append(mn & pt)
        variants["G"].append(rf & pt if len(rf) > 12 else rf)
        variants["H"].append(rf & last3)
        ys.append(p)

    names = {
        "A": "A rf全池(基线)", "B": "B rf∩点位", "C": "C 极值∩点位",
        "D": "D 交叉∩点位", "E": "E 最大侧∩点位", "F": "F 最小侧∩点位",
        "G": "G >12截断∩点位", "H": "H rf∩近3重码",
    }
    rows = []
    for k in "ABCDEFGH":
        pools = variants[k]
        keep = [i for i, x in enumerate(pools) if x]
        if not keep:
            continue
        rows.append(_score([pools[i] for i in keep], [draws[ys[i]] for i in keep], names[k]))
    print(f"样本 {len(ys)} 期 ({ys[0]}..{ys[-1]})\n")
    hdr = f"{'口径':<16}{'票':>6}{'中':>6}{'命中率':>8}{'Lift':>8}{'z':>7}{'p':>8}{'≥1中':>10}{'均池':>6}"
    print(hdr)
    print("-" * len(hdr.encode("gbk")))
    for r in rows:
        print(f"{r['口径']:<16}{r['票数']:>6}{r['命中']:>6}{r['命中率']:>7.2f}%{r['Lift']:>8.3f}{r['z']:>7.2f}{r['p']:>8.4f}{r['≥1中']:>10}{r['均池']:>6}")

    # train / test 分段
    cut = int(len(ys) * 2 / 3)
    print(f"\n分段: train 前{cut}期 / test 后{len(ys)-cut}期")
    print(f"{'口径':<16}{'train命中率':>12}{'trainLift':>10}{'test命中率':>12}{'testLift':>10}")
    for k in "ABCDEFGH":
        pools = variants[k]
        tr = [(pools[i], draws[ys[i]]) for i in range(cut) if pools[i]]
        te = [(pools[i], draws[ys[i]]) for i in range(cut, len(ys)) if pools[i]]
        def seg(xs):
            v = sum(len(a) for a, _ in xs); h = sum(len(a & b) for a, b in xs)
            return (h / v * 100 if v else 0.0, h / v / BASELINE if v else 0.0)
        trp = seg(tr); tep = seg(te)
        print(f"{names[k]:<16}{trp[0]:>11.2f}%{trp[1]:>10.3f}{tep[0]:>11.2f}%{tep[1]:>10.3f}")

    if args.json:
        Path(args.json).write_text(json.dumps({"periods": ys, "rows": rows}, ensure_ascii=False, indent=2),
                                   encoding="utf-8")
        print(f"\n已写 {args.json}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
