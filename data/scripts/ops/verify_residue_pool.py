# -*- coding: utf-8 -*-
"""验证：point_cycle5「7期标准档遗留池」是否能筛出优于随机的号码池。

滚动窗口（每一天都当一次目标期 T）：
  池 = T-6..T-1 六期中「±1 邻域从未开出」的点位（去重后的中心码）
  检验 T 期开奖：池内中心码命中率 vs 25%；频次排序子池；与随机同尺寸池对照。
"""
import math
import os
import random
import re
from collections import Counter
from math import comb

DATA = os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))
HIST = os.path.join(DATA, "storage", "raw", "kl8_history_final.txt")
PTS = os.path.join(DATA, "storage", "raw", "daily_points.txt")
NB = lambda p: [x for x in (p - 1, p, p + 1) if 1 <= x <= 80]


def load():
    draws = {}
    for line in open(HIST, encoding="utf-8", errors="ignore"):
        m = re.search(r"period:(\d+),numbers:([\d-]+)", line)
        if m:
            nums = {int(x) for x in m.group(2).split("-") if x.isdigit()}
            if len(nums) == 20:
                draws[int(m.group(1))] = nums
    rows, seen = [], set()
    for line in open(PTS, encoding="utf-8", errors="ignore"):
        mp = re.search(r"period:(\d+)", line)
        mq = re.search(r"points:([\d\s]+)", line)
        if not (mp and mq):
            continue
        p = int(mp.group(1))
        if p in seen:
            continue
        seen.add(p)
        pts = [int(x) for x in mq.group(1).split() if x.isdigit() and 1 <= int(x) <= 80]
        if len(pts) == 20:
            rows.append((p, pts))
    rows.sort()
    return draws, rows


def wilson(h, n, z=1.96):
    if n == 0:
        return 0.0, 0.0
    ph = h / n
    d = 1 + z * z / n
    c = ph + z * z / (2 * n)
    r = z * math.sqrt(ph * (1 - ph) / n + z * z / (4 * n * n))
    return (c - r) / d, (c + r) / d


def ztest(h, n, p0):
    z = (h - n * p0) / math.sqrt(n * p0 * (1 - p0))
    return z, math.erfc(abs(z) / math.sqrt(2))


def main():
    draws, rows = load()
    pos = dict(rows)
    rows = [(p, pts) for p, pts in rows if p in draws]
    periods = [p for p, _ in rows]
    idx = {p: i for i, p in enumerate(periods)}

    target_rows = []
    for i in range(6, len(periods)):
        T = periods[i]
        prior = periods[i - 6:i]
        # 遗留池：先验6期里邻域未开出的点位（(位,码) 去重）
        pool = []
        seen = set()
        for q in prior:
            d = draws[q]
            for j, pt in enumerate(pos[q], 1):
                if (j, pt) in seen:
                    continue
                seen.add((j, pt))
                if not (set(NB(pt)) & d):
                    pool.append((j, pt))
        if not pool:
            continue
        codes = sorted({pt for _, pt in pool})
        freq = Counter(pt for _, pt in pool)
        draw = draws[T]
        hits = len(set(codes) & draw)
        target_rows.append((T, len(pool), codes, freq, hits))

    n_codes = sum(len(c) for _, _, c, _, _ in target_rows)
    h_codes = sum(h for *_, h in target_rows)
    z, p = ztest(h_codes, n_codes, 0.25)
    lo, hi = wilson(h_codes, n_codes)
    print(f"滚动窗口期数: {len(target_rows)}  ({target_rows[0][0]}..{target_rows[-1][0]})")
    print(f"平均池大小: {sum(len(c) for _, _, c, _, _ in target_rows)/len(target_rows):.1f} 码")
    print(f"[A] 池内中心码命中: {h_codes}/{n_codes} = {h_codes/n_codes:.2%}  "
          f"基线25%  Lift={h_codes/n_codes/0.25:.3f}x  z={z:.2f} p={p:.4f}  Wilson95=[{lo:.2%},{hi:.2%}]")
    mean_hits = sum(h for *_, h in target_rows) / len(target_rows)
    exp_hits = sum(len(c) / 4 for _, _, c, _, _ in target_rows) / len(target_rows)
    print(f"[B] 每期平均命中 {mean_hits:.2f} 码（理论期望 {exp_hits:.2f}）")

    # 频次排序子池
    print("[C] 按遗留频次排序的子池:")
    for k in (3, 5, 10, 15):
        th = tn = 0
        for T, _, codes, freq, _ in target_rows:
            top = [c for c, _ in freq.most_common(k)]
            if not top:
                continue
            th += len(set(top) & draws[T])
            tn += len(top)
        zz, pp = ztest(th, tn, 0.25)
        print(f"   top{k}: {th}/{tn} = {th/tn:.2%}  Lift={th/tn/0.25:.3f}x  z={zz:.2f} p={pp:.4f}")

    # 随机对照：同尺寸随机池（每期 300 次）
    random.seed(7)
    rnd_hits = []
    all_nums = list(range(1, 81))
    for T, _, codes, _, _ in target_rows:
        n = len(codes)
        d = draws[T]
        for _ in range(300):
            rnd_hits.append(len(set(random.sample(all_nums, n)) & d))
    rn = len(rnd_hits)
    rh = sum(rnd_hits)
    rnd_hits.sort()
    p5, p95 = rnd_hits[int(0.05 * rn)], rnd_hits[int(0.95 * rn)]
    print(f"[D] 随机同尺寸对照: 每期平均 {rh/len(target_rows)/300:.2f} 码命中 "
          f"(5%~95% [{p5},{p95}])  ⇔ 号码级命中率 {(rh/len(target_rows)/300)/34:.2%}")

    # 近 100 期
    recent = target_rows[-100:]
    rn2 = sum(len(c) for _, _, c, _, _ in recent)
    rh2 = sum(h for *_, h in recent)
    z2, p2 = ztest(rh2, rn2, 0.25)
    print(f"[E] 近100期: {rh2}/{rn2} = {rh2/rn2:.2%}  Lift={rh2/rn2/0.25:.3f}x  z={z2:.2f} p={p2:.4f}")

    # 命中数分布 vs 超几何
    dist = Counter(h for *_, h in target_rows)
    print("[F] 每期命中数分布(实测/超几何期望):")
    tot = len(target_rows)
    for k in range(0, 9):
        obs = dist.get(k, 0) / tot
        # 该期池大小不同 → 用平均池近似
        navg = round(sum(len(c) for _, _, c, _, _ in target_rows) / tot)
        exp = comb(navg, k) * comb(80 - navg, 20 - k) / comb(80, 20) if k <= 20 else 0
        print(f"   中{k}码: 实测 {obs:6.2%} | 理论 {exp:6.2%}")

    # [G] 19 码变体：按遗留频次取池内 top19，与随机 19 码对照
    print("[G] 19 码变体（按遗留频次取池内 Top19）:")
    th19 = tn19 = 0
    for T, _, codes, freq, _ in target_rows:
        top = [c for c, _ in freq.most_common(19)]
        if len(top) < 19:
            continue
        th19 += len(set(top) & draws[T])
        tn19 += 19
    z19, p19 = ztest(th19, tn19, 0.25)
    print(f"   Top19: {th19}/{tn19} = {th19/tn19:.2%}  Lift={th19/tn19/0.25:.3f}x  z={z19:.2f} p={p19:.4f}")

    # 结论
    print("\n结论：池内命中率与随机无差异" if p > 0.05 else "\n结论：存在显著差异，需复核口径")


if __name__ == "__main__":
    main()

