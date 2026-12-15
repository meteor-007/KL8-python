# -*- coding: utf-8 -*-
"""
pick_prob_model.py — 选2/选3 二元命中概率模型
=============================================
用户 2026-12-15 拍板 (C 项): 玩法层「选2/选3」不再用"票数前 N"凑组合，
改用**历史二元/三元共现概率模型**排序候选组合。

口径
----
- 数据: storage/raw/kl8_history_final.txt (按期号升序截断到目标期之前, 无未来函数)
- 选2 双中概率: 近 lookback 期两码同时开出的经验频率,
  以 Beta 先验收缩到随机基线 P0_pair = C(20,2)/C(80,2) ≈ 6.01%
- 选3 至少中2概率: 由三个二元概率 + 一个三元概率做容斥
  P(>=2) = Pab + Pac + Pbc - 2 * Pabc
- 同时给出 Wilson 95% 下界, 方便"概率高但样本薄"的组合被压下去
"""
from __future__ import annotations

import math
import os
import sys
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

_BACKEND_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_PROJ_DIR = os.path.dirname(_BACKEND_DIR)
for _p in (_BACKEND_DIR, _PROJ_DIR):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from backend.utils.history_loader import load_history  # noqa: E402

TOTAL_BALLS = 80
DRAW_BALLS = 20
LOOKBACK = 200
PRIOR_STRENGTH = 30.0


def _comb(n: int, k: int) -> int:
    return math.comb(n, k)


P0_PAIR = _comb(DRAW_BALLS, 2) / _comb(TOTAL_BALLS, 2)      # ≈ 0.06013
P0_TRIPLE = _comb(DRAW_BALLS, 3) / _comb(TOTAL_BALLS, 3)    # ≈ 0.01388


def load_period_numbers(target: Optional[str] = None,
                        lookback: int = LOOKBACK) -> List[set]:
    """按期号升序返回 {(期号, 号码集合)} → 只取 target 之前已开期, 最多 lookback 期。"""
    hist = load_history()  # 最新在前
    rows = []
    for r in hist:
        issue = str(r.get("issue") or "")
        if not issue.isdigit():
            continue
        if target is not None and str(target).isdigit() and int(issue) >= int(target):
            continue
        rows.append(set(int(x) for x in r.get("numbers") or []))
        if len(rows) >= lookback:
            break
    rows.reverse()  # 升序
    return rows


def _wilson_lo(phat: float, n: int, z: float = 1.96) -> float:
    if n <= 0:
        return 0.0
    z2 = z * z
    denom = 1.0 + z2 / n
    center = phat + z2 / (2 * n)
    margin = z * math.sqrt(max(phat * (1 - phat) / n + z2 / (4 * n * n), 0.0))
    return max(0.0, (center - margin) / denom)


def _shrunk(count: int, n: int, p0: float, strength: float = PRIOR_STRENGTH) -> float:
    return (count + strength * p0) / (n + strength)


def pair_prob(a: int, b: int, periods: Sequence[set]) -> Dict[str, Any]:
    n = len(periods)
    both = sum(1 for s in periods if a in s and b in s)
    p = _shrunk(both, n, P0_PAIR)
    return {
        "pair": (int(a), int(b)),
        "n": n,
        "both": both,
        "prob": p,
        "prob_lo": _wilson_lo(both / n if n else 0.0, n),
        "lift": p / P0_PAIR,
    }


def triple_ge2_prob(a: int, b: int, c: int, periods: Sequence[set]) -> Dict[str, Any]:
    n = len(periods)
    ab = sum(1 for s in periods if a in s and b in s)
    ac = sum(1 for s in periods if a in s and c in s)
    bc = sum(1 for s in periods if b in s and c in s)
    abc = sum(1 for s in periods if a in s and b in s and c in s)
    p_ab, p_ac, p_bc = (_shrunk(ab, n, P0_PAIR), _shrunk(ac, n, P0_PAIR),
                        _shrunk(bc, n, P0_PAIR))
    p_abc = _shrunk(abc, n, P0_TRIPLE)
    prob = max(0.0, min(1.0, p_ab + p_ac + p_bc - 2.0 * p_abc))
    return {
        "triple": (int(a), int(b), int(c)),
        "n": n,
        "ab": ab, "ac": ac, "bc": bc, "abc": abc,
        "prob": prob,
        "prob_lo": _wilson_lo(prob, max(n, 1)),
        "lift": prob / (3.0 * P0_PAIR - 2.0 * P0_TRIPLE),
    }


def rank_pairs(candidates: Iterable[int], periods: Optional[Sequence[set]] = None,
               target: Optional[str] = None, top: int = 5) -> List[Dict[str, Any]]:
    cands = sorted({int(x) for x in candidates})
    periods = load_period_numbers(target) if periods is None else periods
    out = [pair_prob(a, b, periods) for i, a in enumerate(cands) for b in cands[i + 1:]]
    out.sort(key=lambda r: (-r["prob"], -r["prob_lo"], r["pair"]))
    return out[:top]


def rank_triples(candidates: Iterable[int], periods: Optional[Sequence[set]] = None,
                 target: Optional[str] = None, top: int = 5) -> List[Dict[str, Any]]:
    cands = sorted({int(x) for x in candidates})
    periods = load_period_numbers(target) if periods is None else periods
    out = [triple_ge2_prob(a, cands[j], c, periods)
           for i, a in enumerate(cands)
           for j in range(i + 1, len(cands) - 1)
           for c in cands[j + 1:]]
    out.sort(key=lambda r: (-r["prob"], -r["prob_lo"], r["triple"]))
    return out[:top]
