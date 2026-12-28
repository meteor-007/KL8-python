# -*- coding: utf-8 -*-
"""形态锚点发散推演 (divergent_forecast) —— 观察级 · 只记账不投票。

把"上一期形态 == 锚点 → 找历史同形态 → 三档缩水 → walk-forward" 落成可复核的 KL8 实现：
  · 锚点：上期 (和值五分位, 奇数个数, 是否有连号) 三元组；
  · 历史同形态：取锚点之前 window 期内形态相同的期，统计其**下一期**号码频率；
  · 三档：
      轻档 light   —— 频率前 16 码（覆盖优先，等价于"缩水一半"）；
      重档 heavy   —— 频率前 4 码；
      同锁 lock    —— 与上期任一号码共现率 ≥ 2× 基线的号码（"同数值/带出"式条件化）；
  · walk-forward：逐期只用当期之前的数据，输出三档命中率与随机期望对比。

数据口径与其它模块一致：`kl8_history_final.txt`；无未来函数由"只用 < period 的期"保证。
"""
from __future__ import annotations

import math
from collections import Counter, defaultdict
from typing import Dict, List, Optional, Tuple

N, DRAWN, BASE = 80, 20, 0.25


def _load() -> List[Tuple[int, List[int]]]:
    from backend.modules.table10_shadow.service import _load_chronological_draws
    return [(int(p), sorted(int(x) for x in ns)) for p, ns in _load_chronological_draws()]


def _shape(nums: List[int]) -> Tuple[int, int, int]:
    """(和值五分位 0-4, 奇数个数, 是否有连号) —— 粗粒度锚点，保证历史样本量。"""
    s = sum(nums)
    q = min(4, max(0, int((s - 480) / (1200 - 480) * 5)))
    odd = sum(1 for x in nums if x % 2 == 1)
    consec = any(nums[i + 1] - nums[i] == 1 for i in range(len(nums) - 1))
    return q, odd, 1 if consec else 0


def _anchor_stats(period: int, window: int = 400) -> Dict:
    rows = _load()
    idx = {p: i for i, (p, _) in enumerate(rows)}
    if period in idx:
        i = idx[period]
    elif rows and rows[-1][0] == period - 1:
        i = len(rows)          # 目标期尚未开奖：以已开奖序列末端为位置
    else:
        return {"status": "no_data"}
    if i < 2:
        return {"status": "no_data"}
    anchor = _shape(rows[i - 1][1])          # 以上一期形态为锚
    lo = max(1, i - window)
    freq = Counter()
    matched = 0
    for j in range(lo, i):
        if _shape(rows[j - 1][1]) == anchor:
            matched += 1
            for x in rows[j][1]:
                freq[x] += 1
    if matched < 20:
        return {"status": "insufficient", "anchor": anchor, "matched": matched}
    ranked = sorted(freq.items(), key=lambda kv: (-kv[1], kv[0]))
    light = sorted(x for x, _ in ranked[:16])
    heavy = sorted(x for x, _ in ranked[:4])
    # 同锁：与上期任一号码共现率 ≥ 2× 基线（基线 = 19/79 ≈ 24.1%）
    prev = set(rows[i - 1][1])
    co = Counter()
    for k in range(lo, i):
        if _shape(rows[k - 1][1]) != anchor:
            continue
        cur = set(rows[k][1])
        for x in prev:
            if x in cur:
                for y in rows[k][1]:
                    if y != x:
                        co[y] += 1
    lock = sorted(y for y, c in co.items() if c / matched >= 0.5 and y not in prev)[:6]
    return {
        "status": "success", "anchor": anchor, "anchor_label": _label(anchor),
        "matched": matched, "light": light, "heavy": heavy, "lock": lock,
        "freq_rate": {x: round(c / matched, 3) for x, c in ranked[:20]},
    }


def _label(a: Tuple[int, int, int]) -> str:
    q, odd, consec = a
    return f"和值五分位 Q{q + 1} · 奇数 {odd} 个 · {'有' if consec else '无'}连号"


def walk_forward(periods: int = 60, window: int = 400) -> Dict:
    rows = _load()
    tail = [p for p, _ in rows][-periods - 1:-1]
    acc = {"light": [0, 0], "heavy": [0, 0], "lock": [0, 0]}
    per = []
    for p in tail:
        st = _anchor_stats(p, window)
        if st.get("status") != "success":
            continue
        draw = dict(rows)[p]
        for k in acc:
            acc[k][0] += len(set(st[k]) & set(draw))
            acc[k][1] += len(st[k])
        per.append(p)
    out = {}
    for k, (h, t) in acc.items():
        rate = h / t if t else 0.0
        se = math.sqrt(BASE * (1 - BASE) / t) if t else 0
        out[k] = {"hits": h, "votes": t, "rate": round(rate * 100, 1),
                  "lift": round(rate / BASE, 3) if t else 0.0,
                  "z": round((rate - BASE) / se, 2) if se else 0.0}
    return {"periods": len(per), "range": (per[0], per[-1]) if per else None, "tiers": out}


def forecast(period: int, window: int = 400) -> Dict:
    st = _anchor_stats(period, window)
    if st.get("status") != "success":
        return st
    st["walk_forward"] = walk_forward(60, window)
    return st


if __name__ == "__main__":
    import json
    import sys
    per = int(sys.argv[1]) if len(sys.argv) > 1 else 0
    print(json.dumps(forecast(per) if per else walk_forward(60), ensure_ascii=False, indent=2)[:1500])
