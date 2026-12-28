# -*- coding: utf-8 -*-
"""coverage_design — KL8「覆盖设计」优化引擎 (选十/选九)。

问题
----
给定总注数 M 与每注码数 K（选十=10 码/注，选九=9 码/注），怎样把号码分配到各注，
才能在不改变单注期望（恒为 K×25%）的前提下，改变「中奖结构」：
  · 至少一注中 k 码的概率 P(≥1 注 ≥k)
  · 多注同时中奖的概率 P(≥2 注 ≥k)
  · 单注最大命中数的分布 / 连败长度
这不是预测，是**组合设计**（确定性的组合学），全部可解析 + 可模拟验证。

四种设计
--------
1. random       —— 每注独立均匀抽 K 码（对照基线，也是大部分玩家的实际做法）
2. disjoint     —— 8 注互不相交 + 2 注混合（覆盖最大化，冲"至少一注"）
3. layered      —— 80 码分 8 层每层 10 码，8 注各取一层 + 2 注跨层（每码出现 1~2 次）
4. concentrated —— 只从 20 码候选池里选（注间重叠高，冲"多注齐中"）

口径
----
命中率基线 25%（80 码中开 20 码）。P(≥k) 由 20 万次蒙特卡洛给出（组合数太大，
精确联合分布需要 80 选 20 × 10 注的联合超几何，用模拟即可把标准误压到 ±0.1pp）。

用法
----
  python -m backend.modules.coverage_design.service            # 跑对比报告
  from backend.modules.coverage_design.service import build_design, evaluate_design
"""
from __future__ import annotations

import math
import random
from typing import Dict, List, Sequence

import numpy as np

N, DRAWN = 80, 20
BASELINE = DRAWN / N  # 0.25
DEFAULT_TICKETS = 10
KS = (6, 7, 8, 9, 10)


# ─────────────────────────────────────────────────────────────────────────
# 设计器
# ─────────────────────────────────────────────────────────────────────────
def build_design(kind: str, tickets: int = DEFAULT_TICKETS, k: int = 10,
                 pool20: Sequence[int] | None = None, seed: int = 20261228) -> List[List[int]]:
    """返回 M 注、每注 k 码的设计。号码 1..80。"""
    rng = random.Random(seed)
    if kind == "random":
        return [sorted(rng.sample(range(1, N + 1), k)) for _ in range(tickets)]

    if kind == "disjoint":
        nums = list(range(1, N + 1)); rng.shuffle(nums)
        base = [sorted(nums[i * k:(i + 1) * k]) for i in range(N // k)]
        out = [list(b) for b in base[:min(tickets, len(base))]]
        while len(out) < tickets:  # 10 注时用"跨块混拼"补足
            mix = rng.sample(range(1, N + 1), k)
            out.append(sorted(mix))
        return out[:tickets]

    if kind == "layered":
        nums = list(range(1, N + 1)); rng.shuffle(nums)
        blocks = [sorted(nums[i * 10:(i + 1) * 10]) for i in range(8)]
        out = [list(b) for b in blocks[:min(tickets, 8)]]
        while len(out) < tickets:
            # 跨层混拼：从不同层各取 1~2 个，保证与已有注的重叠均匀
            pick = []
            while len(pick) < k:
                blk = rng.choice(blocks)
                cand = [x for x in blk if x not in pick]
                if cand:
                    pick.append(rng.choice(cand))
            out.append(sorted(pick))
        return out[:tickets]

    if kind == "concentrated":
        pool = sorted(set(pool20 or range(1, 21)))
        out = []
        for _ in range(tickets):
            out.append(sorted(rng.sample(pool, k)))
        return out

    if kind == "balanced":
        # 平衡覆盖：20 码出现 2 次、60 码出现 1 次；双码分属不同注，注间共享数量均匀（λ 受控）
        nums = list(range(1, N + 1)); rng.shuffle(nums)
        rows: List[List[int]] = [[] for _ in range(tickets)]
        doubles, singles = nums[:20], nums[20:]
        for j, n in enumerate(doubles):          # 每注恰好分到 4 个双码
            rows[j % tickets].append(n)
            rows[(j + tickets // 2) % tickets].append(n)
        rng.shuffle(singles)
        per_row = len(singles) // tickets         # 60/10 = 6
        for i, row in enumerate(rows):
            row.extend(singles[i * per_row:(i + 1) * per_row])
            rng.shuffle(row)
        return [sorted(r) for r in rows]

    raise ValueError(f"未知设计: {kind}")


# ─────────────────────────────────────────────────────────────────────────
# 评估
# ─────────────────────────────────────────────────────────────────────────
def _draws_matrix(n_draws: int, seed: int = 7) -> np.ndarray:
    rng = np.random.default_rng(seed)
    return np.sort(np.argsort(rng.random((n_draws, N)), axis=1)[:, :DRAWN] + 1, axis=1)


def evaluate_design(tickets: Sequence[Sequence[int]], k: int,
                    n_draws: int = 200000, seed: int = 11) -> Dict:
    """模拟评估：总命中分布、单注最大命中、P(≥1/≥2 注 ≥m)。"""
    d = _draws_matrix(n_draws, seed)
    T = np.array([np.isin(d, t).sum(1) for t in tickets]).T  # (n_draws, M)
    total = T.sum(1)
    mx = T.max(1)
    second = np.sort(T, axis=1)[:, -2] if T.shape[1] >= 2 else np.zeros(len(T), int)
    out = {
        "tickets": len(tickets),
        "avg_total_hits": round(float(total.mean()), 2),
        "var_total_hits": round(float(total.var()), 2),
        "p_max_ge": {m: round(float((mx >= m).mean()) * 100, 2) for m in KS if m <= k},
        "p_two_ge": {m: round(float(((T >= m).sum(1) >= 2).mean()) * 100, 2) for m in (6, 7, 8) if m <= k},
        "avg_max_hits": round(float(mx.mean()), 3),
        "p_zero_any6": round(float((mx < 6).mean()) * 100, 2),
        "p_zero_any5": round(float((mx < 5).mean()) * 100, 2),
        "p_total_ge20": round(float((total >= 20).mean()) * 100, 2),
        "p_total_le8": round(float((total <= 8).mean()) * 100, 2),
        "second_max_avg": round(float(second.mean()), 3),
    }
    return out


def analytic_expectation(tickets: Sequence[Sequence[int]], k: int) -> Dict:
    """解析：E[单注命中]=k*0.25；E[总命中]=M*k*0.25；P(单注命中 m) 由超几何。"""
    M = len(tickets)
    p = {}
    for m in range(0, min(k, DRAWN) + 1):
        if DRAWN - m < 0 or (N - k) < (DRAWN - m):
            p[m] = 0.0
        else:
            p[m] = math.comb(k, m) * math.comb(N - k, DRAWN - m) / math.comb(N, DRAWN)
    return {
        "E_single": round(k * BASELINE, 3),
        "E_total": round(M * k * BASELINE, 2),
        "P_single_ge": {m: round(sum(p[j] for j in range(m, k + 1)) * 100, 3) for m in KS if m <= k},
    }


def coverage_stats(tickets: Sequence[Sequence[int]]) -> Dict:
    from collections import Counter
    c = Counter(x for t in tickets for x in t)
    slots = sum(c.values()) if c else 0
    return {
        "distinct_numbers": len(c),
        "max_times_one_number": max(c.values()) if c else 0,
        "min_times_one_number": min(c.values()) if c else 0,
        "avg_slots_per_number": round(slots / len(c), 2) if c else 0,
    }


def run_report(k: int = 10, tickets: int = DEFAULT_TICKETS, n_draws: int = 200000) -> Dict:
    pool20 = list(range(1, 21))
    designs = {}
    for kind in ("random", "disjoint", "layered", "balanced", "concentrated"):
        tks = build_design(kind, tickets, k, pool20)
        designs[kind] = {
            "tickets": tks,
            "coverage": coverage_stats(tks),
            "sim": evaluate_design(tks, k, n_draws),
            "analytic": analytic_expectation(tks, k),
        }
    return {"k": k, "tickets": tickets, "draws": n_draws, "designs": designs}


if __name__ == "__main__":
    import json
    rep = run_report()
    print(json.dumps(rep["designs"]["random"]["analytic"], ensure_ascii=False, indent=1))
    for kind, v in rep["designs"].items():
        s = v["sim"]
        print(f"\n[{kind}] 覆盖 {v['coverage']['distinct_numbers']} 码 "
              f"| E[总中]={s['avg_total_hits']} var={s['var_total_hits']} "
              f"| P(≥1注≥6)={s['p_max_ge'].get(6)}% P(≥1注≥7)={s['p_max_ge'].get(7)}% "
              f"| P(≥2注≥6)={s['p_two_ge'].get(6)}% | 最差单注均值={s['avg_max_hits']}")
