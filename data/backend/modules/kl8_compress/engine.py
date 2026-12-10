# -*- coding: utf-8 -*-
"""KL8 复式大底极限减码器 · 核心引擎
====================================================================
把 2~15 码复式大底按「留强杀弱」压到指定码数。所有打分只用「该期之前」
的历史，逐期滚动时绝不偷看当期开奖（walk-forward）。

三模型（等权融合）:
  1) 贝叶斯收缩: 每号近 200 期命中次数 + Beta(2, 6) 先验（均值 0.25、强度 8），
     后验均值 = (命中 + 2) / (期数 + 8)。小样本 0/1 不会直接顶到 0% / 100%。
  2) 二阶马尔可夫: 状态 = (上期是否开出, 上上期是否开出) 共 4 态，
     用全历史统计 P(本期开出 | 状态)，Laplace(+1/+2) 平滑。
  3) 关联规则: 池内两两同开。对每个 i，取其余 j 的条件概率
     P(i 开出 | j 开出) 的均值，按 4 期 / 25% 先验平滑。

融合: 三模型在池内做 z 分数，等权平均得到综合分；综合分最低的先杀。
其余 6 个规则是显式的单因子口径（热号 10/30/50、冷号、重号、连号），
每个规则的方向都在 RULE_CATALOG 里写清楚，避免「规则名玄学」。

重要口径: 压缩只改变覆盖结构，不改变每个号码 25% 的开出概率。
"""
from __future__ import annotations

import math
from typing import Any, Dict, Iterable, List, Sequence, Tuple

TOTAL_NUMBERS = 80
BASE_RATE = 0.25
MIN_POOL = 2
MAX_POOL = 15
BAYES_WINDOW = 200
BAYES_ALPHA = 2.0
BAYES_BETA = 6.0
ASSOC_WINDOW = 100
ASSOC_PRIOR_DRAWS = 4.0
HOT_WINDOWS = (10, 30, 50)
DEFAULT_BACKTEST_PERIODS = 30
MAX_BACKTEST_PERIODS = 100
DEFAULT_RULE = "ensemble"

RULE_CATALOG: List[Dict[str, str]] = [
    {"key": "hot10", "label": "热号 · 近10期", "short": "热10",
     "desc": "按近 10 期出现频次排序，频次低的先杀（留近期最热）。"},
    {"key": "hot30", "label": "热号 · 近30期", "short": "热30",
     "desc": "按近 30 期出现频次排序，频次低的先杀。"},
    {"key": "hot50", "label": "热号 · 近50期", "short": "热50",
     "desc": "按近 50 期出现频次排序，频次低的先杀。"},
    {"key": "cold", "label": "冷号 · 遗漏最长", "short": "冷号",
     "desc": "按当前遗漏期数排序，遗漏最长（最冷）的先杀。"},
    {"key": "repeat", "label": "重号 · 上期已开", "short": "重号",
     "desc": "上期开出的 20 码优先杀；池内非重号按近 30 期热度保序。"},
    {"key": "adjacent", "label": "连号 · 上期边码", "short": "连号",
     "desc": "与上期开出号相邻（n±1）的边码优先杀；其余按热度保序。"},
    {"key": "bayes", "label": "贝叶斯 · 收缩概率", "short": "贝叶斯",
     "desc": "近 200 期 Beta(2,6) 收缩后的开出概率，低的先杀。"},
    {"key": "markov", "label": "马尔可夫 · 二阶转移", "short": "马尔可夫",
     "desc": "按（上期/上上期）4 状态的转移概率，低的先杀。"},
    {"key": "assoc", "label": "关联规则 · 池内同开", "short": "关联",
     "desc": "池内其余号码开出时 i 同开的条件概率均值，低的先杀。"},
    {"key": "ensemble", "label": "三模型综合", "short": "综合",
     "desc": "贝叶斯/马尔可夫/关联规则 z 分数等权平均，综合分低的先杀。"},
]
RULE_KEYS = [r["key"] for r in RULE_CATALOG]


def rule_catalog() -> List[Dict[str, str]]:
    return [dict(r) for r in RULE_CATALOG]


def normalize_pool(pool: Iterable[Any]) -> List[int]:
    """去重、排序、校验号码池；非法直接抛 ValueError（带人话原因）。"""
    out: List[int] = []
    seen = set()
    for raw in pool:
        try:
            n = int(str(raw).strip())
        except (TypeError, ValueError):
            raise ValueError(f"号码池里有非数字项: {raw!r}")
        if not 1 <= n <= TOTAL_NUMBERS:
            raise ValueError(f"号码 {n} 超出 01-80 范围")
        if n in seen:
            continue
        seen.add(n)
        out.append(n)
    out.sort()
    if len(out) < MIN_POOL:
        raise ValueError(f"复式大底至少 {MIN_POOL} 码，当前 {len(out)} 码")
    if len(out) > MAX_POOL:
        raise ValueError(f"复式大底最多 {MAX_POOL} 码，当前 {len(out)} 码")
    return out


def wilson_interval(hits: int, n: int, z: float = 1.96) -> Tuple[float, float]:
    """二项比例 Wilson 95% 置信区间；n=0 返回 (0, 0)。"""
    if n <= 0:
        return 0.0, 0.0
    p = hits / n
    denom = 1.0 + z * z / n
    center = (p + z * z / (2 * n)) / denom
    half = z * math.sqrt(max(p * (1 - p) / n + z * z / (4 * n * n), 0.0)) / denom
    return max(0.0, center - half), min(1.0, center + half)


def _zscores(values: Dict[int, float]) -> Dict[int, float]:
    if not values:
        return {}
    xs = list(values.values())
    mean = sum(xs) / len(xs)
    var = sum((x - mean) ** 2 for x in xs) / len(xs)
    sd = math.sqrt(var)
    if sd <= 1e-12:
        return {n: 0.0 for n in values}
    return {n: (v - mean) / sd for n, v in values.items()}


def _build_cumulative(draw_sets: Sequence[set]) -> List[List[int]]:
    """cum[n][t] = 号码 n 在第 0..t-1 期出现的次数（时间轴：旧 -> 新）。"""
    n_draws = len(draw_sets)
    cum = [[0] * (n_draws + 1) for _ in range(TOTAL_NUMBERS + 1)]
    for t, s in enumerate(draw_sets):
        for n in range(1, TOTAL_NUMBERS + 1):
            cum[n][t + 1] = cum[n][t]
        for n in s:
            cum[n][t + 1] += 1
    return cum


def _markov_scores(counts: List[List[List[int]]], t: int,
                   draw_sets: Sequence[set]) -> Dict[int, float]:
    """t = 待预测期下标；状态取 t-1 / t-2 两期。"""
    out: Dict[int, float] = {}
    if t < 2:
        return {n: BASE_RATE for n in range(1, TOTAL_NUMBERS + 1)}
    d1, d2 = draw_sets[t - 1], draw_sets[t - 2]
    for n in range(1, TOTAL_NUMBERS + 1):
        state = (1 if n in d1 else 0) | ((1 if n in d2 else 0) << 1)
        c0, c1 = counts[n][state]
        out[n] = (c1 + 1.0) / (c0 + c1 + 2.0)
    return out


def _markov_update(counts: List[List[List[int]]], t: int, draw_sets: Sequence[set]) -> None:
    """把「用 t-2,t-1 预测 t」这条转移计入统计（t >= 2）。"""
    d1, d2, cur = draw_sets[t - 1], draw_sets[t - 2], draw_sets[t]
    for n in range(1, TOTAL_NUMBERS + 1):
        state = (1 if n in d1 else 0) | ((1 if n in d2 else 0) << 1)
        counts[n][state][1 if n in cur else 0] += 1


def _assoc_scores(t: int, pool: Sequence[int], draw_sets: Sequence[set]) -> Dict[int, float]:
    """池内两两同开：P(i 开出 | j 开出) 的池内均值，Beta(4期,25%) 先验平滑。"""
    if len(pool) <= 1:
        return {n: BASE_RATE for n in pool}
    window = draw_sets[max(0, t - ASSOC_WINDOW):t]
    appear = {n: 0 for n in pool}
    for s in window:
        for n in pool:
            if n in s:
                appear[n] += 1
    pair = {i: {j: 0 for j in pool if j != i} for i in pool}
    for s in window:
        present = [n for n in pool if n in s]
        for a in range(len(present)):
            for b in range(a + 1, len(present)):
                i, j = present[a], present[b]
                pair[i][j] += 1
                pair[j][i] += 1
    out: Dict[int, float] = {}
    for i in pool:
        vals = []
        for j in pool:
            if j == i:
                continue
            co = pair[i][j]
            nj = appear[j]
            vals.append((co + BASE_RATE * ASSOC_PRIOR_DRAWS) / (nj + ASSOC_PRIOR_DRAWS))
        out[i] = sum(vals) / len(vals) if vals else BASE_RATE
    return out


def _metrics_at(t: int, numbers: Sequence[int], cum: List[List[int]],
                last_idx: List[int], draw_sets: Sequence[set],
                markov_counts: List[List[List[int]]]) -> Dict[int, Dict[str, float]]:
    """只使用第 0..t-1 期历史，返回这些号码在「第 t 期开奖前」的可观测指标。"""
    n_draws = len(draw_sets)
    last = draw_sets[t - 1] if t >= 1 else set()
    out: Dict[int, Dict[str, float]] = {}
    mk = _markov_scores(markov_counts, t, draw_sets)
    for n in numbers:
        feats: Dict[str, float] = {}
        for w in HOT_WINDOWS:
            lo = max(0, t - w)
            win_len = max(1, t - lo)
            feats[f"freq{w}"] = (cum[n][t] - cum[n][lo]) / win_len
        b_lo = max(0, t - BAYES_WINDOW)
        b_len = max(1, t - b_lo)
        b_hits = cum[n][t] - cum[n][b_lo]
        feats["bayes_p"] = (b_hits + BAYES_ALPHA) / (b_len + BAYES_ALPHA + BAYES_BETA)
        feats["markov_p"] = mk.get(n, BASE_RATE)
        feats["omission"] = (t - 1 - last_idx[n]) if last_idx[n] >= 0 else min(t, 200)
        feats["in_last"] = 1.0 if n in last else 0.0
        feats["is_adjacent"] = 1.0 if ((n - 1) in last or (n + 1) in last) else 0.0
        out[n] = feats
    return out


def _rule_scores(rule: str, m: Dict[int, Dict[str, float]], pool: Sequence[int]) -> Dict[int, float]:
    """分数越高越该保留；同一规则内排序后最低者先杀。"""
    if rule == "hot10":
        return {n: m[n]["freq10"] for n in pool}
    if rule == "hot30":
        return {n: m[n]["freq30"] for n in pool}
    if rule == "hot50":
        return {n: m[n]["freq50"] for n in pool}
    if rule == "cold":
        return {n: -min(m[n]["omission"], 200.0) / 200.0 + 1e-6 * m[n]["freq30"] for n in pool}
    if rule == "repeat":
        return {n: (1.0 + 1e-6 * m[n]["freq30"]) if m[n]["in_last"] < 0.5 else 0.0 for n in pool}
    if rule == "adjacent":
        return {n: (1.0 + 1e-6 * m[n]["freq30"]) if m[n]["is_adjacent"] < 0.5 else 0.0 for n in pool}
    if rule == "bayes":
        return {n: m[n]["bayes_p"] for n in pool}
    if rule == "markov":
        return {n: m[n]["markov_p"] for n in pool}
    if rule == "assoc":
        return {n: m[n].get("assoc_p", BASE_RATE) for n in pool}
    if rule == "ensemble":
        zb = _zscores({n: m[n]["bayes_p"] for n in pool})
        zm = _zscores({n: m[n]["markov_p"] for n in pool})
        za = _zscores({n: m[n].get("assoc_p", BASE_RATE) for n in pool})
        return {n: (zb[n] + zm[n] + za[n]) / 3.0 for n in pool}
    raise ValueError(f"未知规则: {rule}")


def _split(pool: Sequence[int], scores: Dict[int, float], keep: int) -> Tuple[List[int], List[int]]:
    """综合分从低到高杀，返回 (保留, 杀出)，均升序。"""
    ordered = sorted(pool, key=lambda n: (scores[n], n))
    kill_count = len(ordered) - keep
    killed = ordered[:kill_count]
    kept = ordered[kill_count:]
    return sorted(kept), sorted(killed)


def _random_keep_hit_prob(pool_hits: int, pool_size: int, keep: int) -> float:
    """随机从池内留 K 码时，至少中 1 码的精确概率（超几何）。"""
    if pool_hits <= 0:
        return 0.0
    if pool_size - pool_hits < keep:
        return 1.0
    return 1.0 - math.comb(pool_size - pool_hits, keep) / math.comb(pool_size, keep)


def _summarize(records: List[Dict[str, Any]], keep: int, pool_size: int) -> Dict[str, Any]:
    n = len(records)
    if n <= 0:
        return {"periods": 0, "hit_rate": 0.0, "wilson_low": 0.0, "wilson_high": 0.0,
                "random_hit_rate": 0.0, "edge": 0.0, "avg_keep_hits": 0.0,
                "avg_kill_hits": 0.0, "random_keep_hits": 0.0}
    hits = sum(1 for r in records if r["keep_has_hit"])
    rate = hits / n
    lo, hi = wilson_interval(hits, n)
    random_rate = sum(r["random_keep_hit_prob"] for r in records) / n
    avg_keep = sum(r["keep_hits"] for r in records) / n
    avg_kill = sum(r["kill_hits"] for r in records) / n
    random_keep = sum(keep * r["pool_hits"] / pool_size for r in records) / n
    return {
        "periods": n,
        "hit_rate": round(rate, 4),
        "wilson_low": round(lo, 4),
        "wilson_high": round(hi, 4),
        "random_hit_rate": round(random_rate, 4),
        "edge": round(rate - random_rate, 4),
        "avg_keep_hits": round(avg_keep, 3),
        "avg_kill_hits": round(avg_kill, 3),
        "random_keep_hits": round(random_keep, 3),
    }


def compute(draws: Sequence[Dict[str, Any]], pool: Sequence[Any], keep: int,
            rule: str = DEFAULT_RULE, backtest_periods: int = DEFAULT_BACKTEST_PERIODS) -> Dict[str, Any]:
    """主入口。draws 必须按时间升序（旧 -> 新），每项含 period/date/numbers。"""
    pool = normalize_pool(pool)
    if rule not in RULE_KEYS:
        raise ValueError(f"未知规则: {rule}")
    try:
        keep = int(keep)
    except (TypeError, ValueError):
        raise ValueError(f"保留码数不是整数: {keep!r}")
    if keep < 1:
        raise ValueError("保留码数至少 1")
    if keep >= len(pool):
        raise ValueError(f"保留码数必须小于大底码数（{len(pool)} 码最多杀到 1 码，当前保留 {keep}）")
    try:
        backtest_periods = int(backtest_periods)
    except (TypeError, ValueError):
        backtest_periods = DEFAULT_BACKTEST_PERIODS
    backtest_periods = max(0, min(backtest_periods, MAX_BACKTEST_PERIODS))
    if len(draws) < 30:
        raise ValueError(f"历史开奖不足 30 期（当前 {len(draws)} 期），无法做可靠滚动回测")

    n_draws = len(draws)
    draw_sets = [set(int(x) for x in d["numbers"]) for d in draws]
    cum = _build_cumulative(draw_sets)
    last_idx = [-1] * (TOTAL_NUMBERS + 1)
    markov_counts = [[[0, 0] for _ in range(4)] for _ in range(TOTAL_NUMBERS + 1)]
    t_start = max(2, n_draws - backtest_periods) if backtest_periods > 0 else n_draws

    records: Dict[str, List[Dict[str, Any]]] = {k: [] for k in RULE_KEYS}
    for t in range(n_draws):
        if t >= t_start:
            m = _metrics_at(t, pool, cum, last_idx, draw_sets, markov_counts)
            assoc = _assoc_scores(t, pool, draw_sets)
            for n in pool:
                m[n]["assoc_p"] = assoc[n]
            actual = draw_sets[t]
            pool_hits = len(actual.intersection(pool))
            random_prob = _random_keep_hit_prob(pool_hits, len(pool), keep)
            for rk in RULE_KEYS:
                scores = _rule_scores(rk, m, pool)
                kept, killed = _split(pool, scores, keep)
                keep_hits = len(actual.intersection(kept))
                kill_hits = len(actual.intersection(killed))
                records[rk].append({
                    "period": draws[t]["period"],
                    "date": draws[t].get("date", ""),
                    "draw": sorted(actual),
                    "pool_hits": pool_hits,
                    "keep_hits": keep_hits,
                    "kill_hits": kill_hits,
                    "keep_has_hit": keep_hits >= 1,
                    "kept": kept,
                    "killed": killed,
                    "random_keep_hit_prob": round(random_prob, 6),
                })
        last_idx_draw = draw_sets[t]
        for n in last_idx_draw:
            last_idx[n] = t
        if t >= 2:
            _markov_update(markov_counts, t, draw_sets)

    # ── 当前期（目标期）打分：用完整历史，t = n_draws ──
    cur_t = n_draws
    all_numbers = list(range(1, TOTAL_NUMBERS + 1))
    cur_m = _metrics_at(cur_t, all_numbers, cum, last_idx, draw_sets, markov_counts)
    cur_assoc = _assoc_scores(cur_t, pool, draw_sets)
    for n in pool:
        cur_m[n]["assoc_p"] = cur_assoc[n]
    cur_scores = _rule_scores(rule, cur_m, pool)
    kept, killed = _split(pool, cur_scores, keep)
    ordered_asc = sorted(pool, key=lambda n: (cur_scores[n], n))
    kill_rank = {n: i + 1 for i, n in enumerate(ordered_asc)}

    numbers_out: List[Dict[str, Any]] = []
    for n in all_numbers:
        f = cur_m[n]
        item = {
            "n": n,
            "in_pool": n in pool,
            "bayes_p": round(f["bayes_p"], 4),
            "markov_p": round(f["markov_p"], 4),
            "assoc_p": round(f.get("assoc_p", 0.0), 4) if n in pool else None,
            "freq10": round(f["freq10"], 4),
            "freq30": round(f["freq30"], 4),
            "freq50": round(f["freq50"], 4),
            "omission": int(f["omission"]),
            "in_last": bool(f["in_last"]),
            "is_adjacent": bool(f["is_adjacent"]),
            "score": round(cur_scores[n], 6) if n in pool else None,
            "kill_rank": kill_rank.get(n),
            "kill": n in killed,
        }
        if n in pool and rule == "ensemble":
            item["composite"] = round(cur_scores[n], 4)
        else:
            item["composite"] = None
        numbers_out.append(item)

    rule_label = next((r["label"] for r in RULE_CATALOG if r["key"] == rule), rule)
    backtest = _summarize(records[rule], keep, len(pool))
    backtest["rule"] = rule
    backtest["rule_label"] = rule_label
    backtest["rows"] = list(reversed(records[rule][-20:]))  # 最近 20 期，新 -> 旧
    backtest["rows_total"] = len(records[rule])

    rule_backtests = []
    for rk in RULE_KEYS:
        s = _summarize(records[rk], keep, len(pool))
        s["rule"] = rk
        s["label"] = next((r["label"] for r in RULE_CATALOG if r["key"] == rk), rk)
        rule_backtests.append(s)

    last_draw = draws[-1]
    return {
        "status": "ok",
        "latest_period": last_draw["period"],
        "latest_date": last_draw.get("date", ""),
        "latest_numbers": sorted(int(x) for x in last_draw["numbers"]),
        "period": str(int(last_draw["period"]) + 1) if str(last_draw["period"]).isdigit() else "",
        "history_periods": n_draws,
        "pool": pool,
        "pool_size": len(pool),
        "keep": keep,
        "kill_count": len(pool) - keep,
        "rule": rule,
        "rule_label": rule_label,
        "kept": kept,
        "killed": killed,
        "numbers": numbers_out,
        "weights": {"bayes": 1 / 3, "markov": 1 / 3, "assoc": 1 / 3},
        "windows": {"bayes": BAYES_WINDOW, "assoc": ASSOC_WINDOW},
        "priors": {"bayes_alpha": BAYES_ALPHA, "bayes_beta": BAYES_BETA,
                   "assoc_prior_draws": ASSOC_PRIOR_DRAWS, "base_rate": BASE_RATE},
        "backtest": backtest,
        "rule_backtests": rule_backtests,
        "rule_catalog": rule_catalog(),
        "notes": [
            "分数越高越该保留，综合分最低的先杀；同分按号码升序定序，结果完全可复现。",
            "回测为 walk-forward：第 t 期只用第 0..t-1 期历史训练，池子固定为你输入的大底。",
            "随机对照=同一期、同一池、同一保留码数下随机留码至少中 1 的精确超几何概率均值。",
            "压缩只改变覆盖结构，不改变每个号码 25% 的开出概率。",
        ],
    }
