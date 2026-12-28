# -*- coding: utf-8 -*-
"""KL8 形态/条件分布扫描：把"预测问题"转成"条件独立检验"。

对每个角度给出统计量 + 置换检验 / z 检验，判断是否存在可利用结构：
 1. 形态锚点条件独立：以上期形态指纹(和值分位×奇偶比×连号数)分组，检验下期号码分布是否仍均匀
 2. 历史同期(月-日)号码分布均匀性
 3. 位置分布：升序第 k 位号码均值 vs 理论次序统计量均值
 4. 一阶马尔可夫动量：P(本期含 x | 上期含 x) vs 0.25
 5. 期与期重复号个数 vs 超几何分布
 6. 号码共现：两号同出的最大 z（Bonferroni 校正）
"""
from __future__ import annotations

import argparse
import math
from pathlib import Path

import numpy as np

DATA = Path(__file__).resolve().parents[2]
N, K = 80, 20


def load():
    rows = []
    for line in (DATA / "storage" / "raw" / "kl8_history_final.txt").read_text(encoding="utf-8").splitlines():
        if not line.startswith("date:"):
            continue
        d = dict(kv.split(":", 1) for kv in line.split(",") if ":" in kv)
        nums = [int(x) for x in d["numbers"].split("-")]
        rows.append((d["date"], int(d["period"]), sorted(nums)))
    rows.sort(key=lambda r: r[1])
    return rows


def shape_key(nums):
    s = sum(nums)
    even = sum(1 for x in nums if x % 2 == 0)
    runs = sum(1 for a, b in zip(nums, nums[1:]) if b - a == 1)
    return (s // 40, even // 2, min(runs, 4))


def stat_cond(draws, keys):
    """形态锚点：sum over groups of chi2 (80 bins, expected uniform)."""
    n = len(draws)
    total = 0.0
    for g in set(keys):
        idx = [i for i, k in enumerate(keys) if k == g and i + 1 < n]
        if len(idx) < 20:
            continue
        tgt = draws[[i + 1 for i in idx]].sum(0)          # 每号出现次数
        exp = len(idx) * K / N
        total += float(((tgt - exp) ** 2 / exp).sum())
    return total


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--perms", type=int, default=200)
    args = ap.parse_args()

    rows = load()
    periods = np.array([r[1] for r in rows])
    dates = [r[0] for r in rows]
    draws = np.zeros((len(rows), N), dtype=np.int8)
    for i, (_, _, nums) in enumerate(rows):
        draws[i, [x - 1 for x in nums]] = 1
    n = len(rows)
    print(f"样本 {n} 期 ({periods[0]}..{periods[-1]})")

    # ── 1. 形态锚点条件独立 ──
    keys = [shape_key([x + 1 for x in np.flatnonzero(draws[i])]) for i in range(n)]
    obs = stat_cond(draws, keys)
    rng = np.random.default_rng(7)
    null = []
    for _ in range(args.perms):
        perm = rng.permutation(n)
        d2 = draws[perm]
        k2 = [shape_key([x + 1 for x in np.flatnonzero(d2[i])]) for i in range(n)]
        null.append(stat_cond(d2, k2))
    null = np.array(null)
    p1 = (null >= obs).mean()
    print(f"[1] 形态锚点条件 χ² = {obs:.1f} | 置换 p = {p1:.3f} (null 均值 {null.mean():.1f})")

    # ── 2. 历史同期(月-日) ──
    def date_stat(dd, dsm):
        tot = 0.0
        groups = {}
        for i, md in enumerate(dd):
            groups.setdefault(md, []).append(i)
        for idx in groups.values():
            if len(idx) < 3:
                continue
            tgt = dsm[idx].sum(0)
            exp = len(idx) * K / N
            tot += float(((tgt - exp) ** 2 / exp).sum())
        return tot
    mds = [d[5:] for d in dates]   # MM-DD
    obs2 = date_stat(mds, draws)
    null2 = []
    for _ in range(args.perms):
        null2.append(date_stat(mds, draws[rng.permutation(n)]))
    null2 = np.array(null2)
    p2 = (null2 >= obs2).mean()
    print(f"[2] 历史同期 χ² = {obs2:.1f} | 置换 p = {p2:.3f} (null 均值 {null2.mean():.1f})")

    # ── 3. 位置分布 ──
    pos = np.sort(np.array([[x + 1 for x in np.flatnonzero(draws[i])] for i in range(n)]), axis=1)
    mu = np.array([(k + 1) * (N + 1) / (K + 1) for k in range(K)])
    sim = np.sort(np.argsort(rng.random((20000, N)), axis=1)[:, :K] + 1, axis=1)
    sd = sim.std(0)
    z = (pos.mean(0) - mu) / (sd / math.sqrt(n))
    print(f"[3] 位置均值 z 范围 = [{z.min():.2f}, {z.max():.2f}] 超 3σ 位置: "
          f"{[int(i + 1) for i in np.flatnonzero(np.abs(z) > 3)] or '无'}")

    # ── 4. 马尔可夫动量 ──
    prev, cur = draws[:-1], draws[1:]
    cnt1 = ((prev == 1) & (cur == 1)).sum()
    both = int(prev.sum())
    p_cond = cnt1 / both
    z4 = (cnt1 - both * K / N) / math.sqrt(both * (K / N) * (1 - K / N))
    print(f"[4] P(本期含|上期含) = {p_cond * 100:.2f}% (基线 25%) | z = {z4:.2f}")

    # ── 5. 期与期重复号个数 ──
    ov = (prev * cur).sum(1)
    from collections import Counter
    c = Counter(ov.tolist())
    # 超几何
    n1 = len(ov)
    theo = {}
    from math import comb
    for j in range(0, 13):
        theo[j] = comb(K, j) * comb(N - K, K - j) / comb(N, K)
    chi = sum(((c.get(j, 0) - n1 * theo[j]) ** 2) / (n1 * theo[j]) for j in range(13) if n1 * theo[j] > 0)
    print(f"[5] 相邻期重复号均值 = {ov.mean():.3f} (理论 5.0) | 分布 χ² = {chi:.1f} (df=12, 临界 21.0)")

    # ── 6. 号码共现 ──
    co = draws.astype(np.int32).T @ draws.astype(np.int32)
    np.fill_diagonal(co, 0)
    p_pair = (K * (K - 1)) / (N * (N - 1))
    exp = n * p_pair
    z6 = (co - exp) / math.sqrt(n * p_pair * (1 - p_pair))
    iu = np.triu_indices(N, 1)
    zz = z6[iu]
    m = len(zz)
    thr = 3.5
    print(f"[6] 共现 z: max = {zz.max():.2f}, min = {zz.min():.2f}, |z|>3.5 对数 = "
          f"{int((np.abs(zz) > thr).sum())} / {m} (Bonferroni 阈值 ≈ 4.4σ)")


if __name__ == "__main__":
    main()
