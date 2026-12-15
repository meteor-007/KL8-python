# -*- coding: utf-8 -*-
"""
coverage_optimizer.py — 30 码「≥11 码覆盖」优化器 (Poisson-Binomial)
==================================================================
用户 2026-12-15 拍板 (C 项): 30 码大底从"频次 Top30"升级为
**以 P(命中≥11) 为目标的覆盖优化**（当前 7.0% vs 随机 5.6%）。

做法
----
1. 每码命中概率 p_i 用近 lookback 期频次做 Beta(1,3) 收缩（均值=25% 基线）；
2. 选码问题：在 80 码中挑 30 码，最大化 Poisson-Binomial 分布的
   P(Σ Bernoulli(p_i) ≥ 11)（精确 DP，非正态近似）；
3. 贪心加法构建 + 少量单点交换（局部搜索）；
4. 全程只读目标期之前的历史，无未来函数。
"""
from __future__ import annotations

import math
from typing import Any, Dict, List, Optional, Sequence, Tuple

TOTAL_BALLS = 80
PORTFOLIO = 30
TARGET_K = 11


def estimate_code_probs(periods: Sequence[set], prior_a: float = 1.0,
                        prior_b: float = 3.0) -> Dict[int, float]:
    """近窗频次 + Beta 先验收缩 → 每码单期命中概率。"""
    n = len(periods)
    counts = {i: 0 for i in range(1, TOTAL_BALLS + 1)}
    for s in periods:
        for x in s:
            if 1 <= int(x) <= TOTAL_BALLS:
                counts[int(x)] += 1
    return {i: (counts[i] + prior_a) / (n + prior_a + prior_b) for i in range(1, TOTAL_BALLS + 1)}


def poisson_binomial_pmf(ps: Sequence[float]) -> List[float]:
    """Σ Bernoulli(p_i) 的精确分布, 返回 pmf[0..len(ps)]。"""
    pmf = [1.0]
    for p in ps:
        q = 1.0 - p
        new = [0.0] * (len(pmf) + 1)
        for j, v in enumerate(pmf):
            new[j] += v * q
            new[j + 1] += v * p
        pmf = new
    return pmf


def p_at_least(ps: Sequence[float], k: int = TARGET_K) -> float:
    pmf = poisson_binomial_pmf(ps)
    return sum(pmf[k:]) if k < len(pmf) else 0.0


def p_ge_from_pmf(pmf: Sequence[float], k: int = TARGET_K) -> float:
    """公开的 P(Σ X_i >= k)，输入已算好的 pmf（避免重复卷积）。"""
    return sum(pmf[k:]) if k < len(pmf) else 0.0


def _p_ge_from_pmf(pmf: Sequence[float], k: int) -> float:
    return p_ge_from_pmf(pmf, k)


def _add_to_pmf(pmf: Sequence[float], p: float) -> List[float]:
    q = 1.0 - p
    new = [0.0] * (len(pmf) + 1)
    for j, v in enumerate(pmf):
        new[j] += v * q
        new[j + 1] += v * p
    return new


def select_coverage_30(probs: Dict[int, float], k: int = TARGET_K,
                       swaps: int = 1) -> Dict[str, Any]:
    """贪心 + 单点交换, 选出 30 码最大化 P(命中 >= k)。"""
    codes = sorted(probs)
    remaining = set(codes)
    chosen: List[int] = []
    pmf: List[float] = [1.0]

    while len(chosen) < PORTFOLIO and remaining:
        best_code, best_p, best_pmf = None, -1.0, None
        for c in remaining:
            cand_pmf = _add_to_pmf(pmf, probs[c])
            p_ge = _p_ge_from_pmf(cand_pmf, k)
            if p_ge > best_p:
                best_code, best_p, best_pmf = c, p_ge, cand_pmf
        chosen.append(best_code)
        remaining.discard(best_code)
        pmf = best_pmf

    # 单点交换: 用未选码替换已选码，只要 P(>=k) 提升
    for _ in range(max(0, swaps)):
        best_gain, best_pair = 0.0, None
        for out_c in list(chosen):
            rest = [probs[c] for c in chosen if c != out_c]
            rest_pmf = poisson_binomial_pmf(rest)
            base_p = _p_ge_from_pmf(rest_pmf, k)
            for in_c in remaining:
                p_ge = _p_ge_from_pmf(_add_to_pmf(rest_pmf, probs[in_c]), k)
                if p_ge - base_p > best_gain:
                    best_gain, best_pair = p_ge - base_p, (out_c, in_c)
        if best_pair is None:
            break
        out_c, in_c = best_pair
        chosen[chosen.index(out_c)] = in_c
        remaining.discard(in_c)
        remaining.add(out_c)
        pmf = poisson_binomial_pmf([probs[c] for c in chosen])

    ps = [probs[c] for c in chosen]
    return {
        "picks": sorted(chosen),
        "p_ge": _p_ge_from_pmf(pmf, k),
        "p_ge_at_least": k,
        "mean_hits": sum(ps),
        "prob_by_code": {c: probs[c] for c in sorted(chosen)},
    }
