# -*- coding: utf-8 -*-
"""按位置规则体系 v2：精确分布 + 逐位置回测 + 多重检验 + 结构性新规律。

口径
----
* 数据 data/storage/raw/kl8_history_final.txt，每期 20 号，按升序记 x[1..20]。
* 规则 A：三球和值 012 路 == 目标球 012 路（理论 1/3）。
* 规则 B：三球和值尾数大小 == 目标球尾数大小（理论 1/2）。
* 位置规则：把 A/B 的"和值"换成"同一位次最近 3 期之和"，目标为下期同位。

输出 out/position_rules.json，并打印紧凑摘要。
"""
from __future__ import annotations

import json
import math
import os
import re

import numpy as np
from scipy import stats

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, "..", ".."))
RAW = os.path.join(ROOT, "storage", "raw", "kl8_history_final.txt")
OUT = os.path.join(HERE, "out")
N, K = 80, 20
TOTAL = math.comb(N, K)


def load() -> tuple[list[int], np.ndarray]:
    rows: dict[int, list[int]] = {}
    pat = re.compile(r"period:(\d+),numbers:(.+)$")
    with open(RAW, encoding="utf-8-sig") as f:
        for line in f:
            m = pat.search(line.strip())
            if not m:
                continue
            nums = sorted(int(x) for x in re.split(r"[,\-]", m.group(2)) if x.strip())
            if len(nums) != K or len(set(nums)) != K:
                raise ValueError(f"bad draw {m.group(1)}")
            rows[int(m.group(1))] = nums
    periods = sorted(rows)
    return periods, np.array([rows[p] for p in periods], dtype=int)


def pmf(k: int) -> tuple[np.ndarray, np.ndarray]:
    """第 k 位（1-based）的精确分布。"""
    vals = np.arange(k, N - K + k + 1)
    p = np.array(
        [math.comb(int(v) - 1, k - 1) * math.comb(N - int(v), K - k) / TOTAL for v in vals],
        dtype=float,
    )
    return vals, p


def q(p: np.ndarray, vals: np.ndarray, alpha: float) -> int:
    c = np.cumsum(p)
    return int(vals[np.searchsorted(c, alpha)])


def tail_size(v):
    return (np.asarray(v) % 10) >= 5  # 5..9 大, 0..4 小


def max_run(b: np.ndarray) -> int:
    best = cur = 0
    for x in b:
        cur = cur + 1 if x else 0
        best = max(best, cur)
    return best


def bh(pvals: list[float], q: float = 0.05) -> list[bool]:
    m = len(pvals)
    order = np.argsort(pvals)
    thr = q * (np.arange(1, m + 1)) / m
    passed = np.asarray(pvals)[order] <= thr
    if not passed.any():
        return [False] * m
    kmax = np.max(np.where(passed)[0])
    out = np.zeros(m, dtype=bool)
    out[order[: kmax + 1]] = True
    return out.tolist()


def main() -> None:
    periods, X = load()
    n = len(X)
    pos_stats = []
    for k in range(1, K + 1):
        vals, p = pmf(k)
        mu = float((vals * p).sum())
        sd = float(np.sqrt(((vals - mu) ** 2 * p).sum()))
        lo, hi = q(p, vals, 0.05), q(p, vals, 0.95)
        col = X[:, k - 1]
        cover = float(((col >= lo) & (col <= hi)).mean())
        cover14 = float(((col[-14:] >= lo) & (col[-14:] <= hi)).mean())
        # 精确尾数/余数分布
        tail_big = float(p[(vals % 10) >= 5].sum())
        road = [float(p[vals % 3 == r].sum()) for r in range(3)]
        pos_stats.append(
            dict(k=k, mean=round(mu, 3), sd=round(sd, 3), q05=lo, q95=hi,
                 cover=round(cover, 4), cover14=round(cover14, 4),
                 tail_big=round(tail_big, 4), road=[round(r, 4) for r in road],
                 emp_mean=round(float(col.mean()), 3), emp_sd=round(float(col.std(ddof=0)), 3))
        )

    # ── 逐位置候选规则回测（A/B 的位置版），零假设用**该位置精确基准率** ──
    # 位置 k 的尾数偏大率 tb_k、余数分布 road_k 由精确 pmf 给出；位置 1 的 tb=0.255、
    # 位置 20 的 tb=0.611，若一律用 0.5 会把结构性偏斜误判成"规律"。
    def nfold(p: np.ndarray, vals: np.ndarray, times: int) -> dict[int, float]:
        dist = {0: 1.0}
        for _ in range(times):
            nxt: dict[int, float] = {}
            for s, ps in dist.items():
                for v, pv in zip(vals, p):
                    nxt[s + int(v)] = nxt.get(s + int(v), 0.0) + ps * float(pv)
            dist = nxt
        return dist

    rules = {}
    for name, fn, nper in (
        ("tail3", lambda a, b, c, d: tail_size(a + b + c) == tail_size(d), 3),
        ("road3", lambda a, b, c, d: (a + b + c) % 3 == d % 3, 3),
        ("tail1", lambda a, b, c, d: tail_size(b) == tail_size(d), 1),
        ("road1", lambda a, b, c, d: b % 3 == d % 3, 1),
    ):
        rate, zs, ps, streaks, p0s = [], [], [], [], []
        for k in range(K):
            col = X[:, k]
            vals, pk = pmf(k + 1)
            tb = float(pk[(vals % 10) >= 5].sum())
            road = np.array([pk[vals % 3 == r].sum() for r in range(3)])
            if name.startswith("tail"):
                if nper == 1:
                    p0 = tb * tb + (1 - tb) * (1 - tb)
                else:
                    d3 = nfold(pk, vals, 3)
                    p0 = sum(p3 * (tb if (s % 10) >= 5 else 1 - tb) for s, p3 in d3.items())
            else:
                if nper == 1:
                    p0 = float((road ** 2).sum())
                else:
                    d3 = nfold(pk, vals, 3)
                    p0 = sum(p3 * road[s % 3] for s, p3 in d3.items())
            hits = np.array([fn(col[t - 2], col[t - 1], col[t], col[t + 1]) for t in range(2, n - 1)])
            h = int(hits.sum()); m = len(hits)
            z = (h / m - p0) / math.sqrt(p0 * (1 - p0) / m)
            pv = 2 * (1 - stats.norm.cdf(abs(z)))
            rate.append(h / m); zs.append(z); ps.append(pv); streaks.append(max_run(hits)); p0s.append(p0)
        rules[name] = dict(rate=[round(r, 4) for r in rate], z=[round(z, 3) for z in zs],
                           p=[round(v, 5) for v in ps], bh=bh(ps),
                           max_streak=max(streaks), mean_rate=round(float(np.mean(rate)), 4),
                           p0=[round(v, 4) for v in p0s], mean_p0=round(float(np.mean(p0s)), 4))

    # ── 纯随机零假设下的最长连中（20 位 × 2146 期） ──
    rng = np.random.default_rng(20261206)
    null = {}
    for p0 in (0.5, 1 / 3):
        reps = 400
        sim = rng.random((reps, K, n)) < p0
        run = np.zeros((reps, K), dtype=int)
        best = np.zeros((reps, K), dtype=int)
        for t in range(n):
            run = np.where(sim[:, :, t], run + 1, 0)
            best = np.maximum(best, run)
        mx = best.max(axis=1)
        null[str(p0)] = dict(median=float(np.median(mx)), q95=float(np.quantile(mx, 0.95)),
                             q99=float(np.quantile(mx, 0.99)), mean=round(float(mx.mean()), 2))

    # ── 结构规律 ──
    # 1) 对称位和值：x_k + x_(21-k)
    pair = []
    for k in range(1, 11):
        s = X[:, k - 1] + X[:, K - k]
        mu, sd = float(s.mean()), float(s.std(ddof=1))
        pair.append(dict(k=k, mean=round(mu, 3), sd=round(sd, 3),
                         z=round((mu - 81) / (sd / math.sqrt(n)), 3)))
    per_draw = np.mean([X[:, k - 1] + X[:, K - k] for k in range(1, 11)], axis=0)
    pz = (per_draw.mean() - 81) / (per_draw.std(ddof=1) / math.sqrt(n))

    # 1b) 位置镜像：x_k 与 81-x_(21-k) 同分布（KS）
    mirror = []
    for k in range(1, 11):
        a = X[:, k - 1]
        b = 81 - X[:, K - k]
        ks = stats.ks_2samp(a, b)
        mirror.append(dict(k=k, ks=round(float(ks.statistic), 4), p=round(float(ks.pvalue), 4),
                           mean_a=round(float(a.mean()), 2), mean_b=round(float(b.mean()), 2)))
    mirror_bh = bh([m["p"] for m in mirror])

    # 2) 邻位间隔：E[# gap=d] = (N-d)*C(N-d-1,K-2)/C(N,K)
    gaps = X[:, 1:] - X[:, :-1]
    obs = np.bincount(gaps.ravel(), minlength=25)[1:25].astype(float)
    exp = np.array([(N - d) * math.comb(N - d - 1, K - 2) / TOTAL for d in range(1, 25)]) * n
    # 分组保证期望>=5
    bo = [obs[:12].sum()]
    be = [exp[:12].sum()]
    for d in range(12, 24):  # d=13..24 -> index 12..23
        bo.append(obs[d]); be.append(exp[d])
    bo = np.array(bo); be = np.array(be)
    keep = be >= 5
    chi2 = float(((bo[keep] - be[keep]) ** 2 / be[keep]).sum())
    df = int(keep.sum() - 1)
    gap_p = float(1 - stats.chi2.cdf(chi2, df))
    gap12 = (gaps >= 12).sum(axis=1)
    exp12 = float((exp[11:]).sum())

    # 3) 同尾对：E = C(20,2)*(8-1)/(80-1)
    tails = X % 10
    same = np.zeros(n, dtype=int)
    for i in range(n):
        c = np.bincount(tails[i], minlength=10)
        same[i] = (c * (c - 1) // 2).sum()
    e_same = K * (K - 1) / 2 * 7 / 79
    z_same = (same.mean() - e_same) / (same.std(ddof=1) / math.sqrt(n))

    # 4) 和值 / 跨度 / 前半区和
    S = X.sum(axis=1)
    span = X[:, -1] - X[:, 0]
    first10 = X[:, :10].sum(axis=1)

    out = dict(
        n=n, first=periods[0], last=periods[-1],
        positions=pos_stats, rules=rules, null=null,
        pair=pair, pair_draw_mean=round(float(per_draw.mean()), 3),
        pair_z=round(float(pz), 3), mirror=mirror, mirror_bh=mirror_bh,
        gap=dict(obs12=int(gap12.sum()), exp12=round(exp12, 1), per_draw=round(float(gap12.mean()), 3),
                 exp_per_draw=round(exp12 / n, 3), chi2=round(chi2, 2), df=df, p=round(gap_p, 4)),
        same_tail=dict(mean=round(float(same.mean()), 3), expect=round(e_same, 3),
                       z=round(float(z_same), 3), sd=round(float(same.std(ddof=1)), 3)),
        total=dict(mean=round(float(S.mean()), 2), sd=round(float(S.std(ddof=1)), 2),
                   span_mean=round(float(span.mean()), 2), first10_mean=round(float(first10.mean()), 2),
                   tail_big_rate=round(float(tail_size(S).mean()), 4),
                   tail_big_z=round(float((tail_size(S).mean() - 0.5) / math.sqrt(0.25 / n)), 2)),
    )
    os.makedirs(OUT, exist_ok=True)
    with open(os.path.join(OUT, "position_rules.json"), "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, indent=1)

    # ── 打印 ──
    print(f"n={n} {periods[0]}..{periods[-1]}")
    print(" k   mu    sd   band      cover  c14   tailB  emp_mu emp_sd")
    for s in pos_stats:
        print(f"{s['k']:2d} {s['mean']:6.2f} {s['sd']:5.2f} [{s['q05']:2d},{s['q95']:2d}] "
              f"{s['cover']:.3f} {s['cover14']:.2f}  {s['tail_big']:.3f}  {s['emp_mean']:6.2f} {s['emp_sd']:5.2f}")
    print("\nrules (mean rate | mean p0 | max streak | BH hits)")
    for name, r in rules.items():
        print(f"{name:6s} {r['mean_rate']:.4f} vs p0={r['mean_p0']:.4f}  max={r['max_streak']:2d}  "
              f"BH={sum(r['bh'])}  rate_range=[{min(r['rate'])}, {max(r['rate'])}]")
    print("\nnull max streak:", null)
    print("pair mean", out["pair_draw_mean"], "z", out["pair_z"])
    print("mirror KS:", [(m["k"], m["ks"], m["p"]) for m in mirror], "BH", sum(mirror_bh))
    print("gap", out["gap"])
    print("same-tail", out["same_tail"])
    print("total", out["total"])


if __name__ == "__main__":
    main()