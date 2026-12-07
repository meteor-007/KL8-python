# -*- coding: utf-8 -*-
"""胆尾 / 胆组 / 杀号 / 20 码全历史回测（对比随机基线）。

输入：data/storage/points/other_numbers_history.json（extract_other_numbers_history.py 产物）
      + parse_other_numbers.load_history() 的开奖历史
输出：data/storage/points/other_numbers_backtest.json + 控制台表

指标：
- 杀号：被杀号码命中率（越低越好）、全杀率、每组全空率（组内所有号码都不出现）
- 胆组：每组命中率（出现≥1）、全中率（组内号码全出）
- 胆尾：3 个尾数命中数（每尾 10 码，随机命中率 97.4%/尾 ≈ 2.92/3）
- 20 码：命中数分布，期望 5

用法：PYTHONPATH=. python data/scripts/ops/other_numbers_backtest.py
"""
from __future__ import annotations

import json
import math
from collections import Counter
from pathlib import Path

from parse_other_numbers import load_history

BASE = Path(__file__).resolve().parent
DATA = BASE.parent.parent
OUT = DATA / "storage" / "points" / "other_numbers_backtest.json"
HIST = DATA / "storage" / "points" / "other_numbers_history.json"
N, K = 80, 20


def hg_prob(k: int, hits: int) -> float:
    """超几何：从 80 抽 20，指定 k 个号码恰好命中 hits 个的概率。"""
    if hits < 0 or hits > k or k > N:
        return 0.0
    return math.comb(k, hits) * math.comb(N - k, K - hits) / math.comb(N, K)


def tail(n: int) -> int:
    return n % 10


def main() -> int:
    hist = load_history()
    draws = {p: sorted(int(x) for x in v) for p, v in hist.items()}
    recs = json.load(open(HIST, encoding="utf-8"))["records"]
    periods = sorted((p for p in recs if p in draws), key=int)

    st = {k: {"n": 0, "num": 0, "hit": 0, "all_miss": 0, "full": 0, "groups": 0}
          for k in ("kill", "kill2", "dan", "yiyuan", "sijing2", "sijing3")}
    tails = []
    h20 = Counter()
    h20_obs = 0
    replay_diff = 0

    for p in periods:
        d = set(draws[p])
        r = recs[p]

        def groups_of(key):
            gs = r.get(key) or []
            return [[int(x) for x in g if 1 <= int(x) <= N] for g in gs]

        # 杀号
        killed = set()
        for key in ("kill_groups", "kill_groups2"):
            gs = groups_of(key)
            if not gs:
                continue
            tag = "kill" if key == "kill_groups" else "kill2"
            for g in gs:
                st[tag]["groups"] += 1
                hit_any = any(x in d for x in g)
                if not hit_any:
                    st[tag]["all_miss"] += 1
            killed |= {x for g in gs for x in g}
        if killed:
            hit = len(killed & d)
            st["kill"]["n"] += 1
            st["kill"]["num"] += len(killed)
            st["kill"]["hit"] += hit
            if hit == 0:
                st["kill"]["global_all"] = st["kill"].get("global_all", 0) + 1
            # 全杀期望：killed 全不中的概率
            st["kill"].setdefault("exp_all_miss", []).append(hg_prob(len(killed), 0))

        # 胆组
        for key, tag in (("dan_groups", "dan"), ("dan_groups_yiyuan", "yiyuan"),
                         ("dan_groups_sijing2", "sijing2"), ("dan_groups_sijing3", "sijing3")):
            gs = groups_of(key)
            for g in gs:
                st[tag]["groups"] += 1
                hits = len(set(g) & d)
                st[tag]["num"] += len(g)
                st[tag].setdefault("sizes", []).append(len(g))
                st[tag]["hit"] += hits
                if hits > 0:
                    st[tag]["all_miss"] += 1  # 复用字段：命中组数
                if hits == len(g):
                    st[tag]["full"] += 1
            if gs:
                st[tag]["n"] += 1

        # 胆尾
        if r.get("dan_tails"):
            ts = [int(t) for t in r["dan_tails"]]
            have = {tail(x) for x in d}
            tails.append(sum(1 for t in ts if t in have))

        # 20 码
        codes = r.get("dan_codes_20") or []
        if len(codes) == 20:
            hits = len({int(x) for x in codes} & d)
            h20[hits] += 1
            h20_obs += 1

    def prop(num, n):
        return round(num / n, 4) if n else None

    out = {"periods": len(periods), "first": periods[0] if periods else None,
           "last": periods[-1] if periods else None, "metrics": {}}

    def z_prop(obs, n, p0):
        return round((obs / n - p0) / math.sqrt(p0 * (1 - p0) / n), 2) if n else None

    # 杀号
    n, num, hit = st["kill"]["n"], st["kill"]["num"], st["kill"]["hit"]
    exp_all = sum(st["kill"].get("exp_all_miss") or []) / n if n else 0
    obs_all = st["kill"].get("global_all", 0) / n if n else 0
    out["metrics"]["kill"] = {
        "periods": n, "avg_killed": round(num / n, 2) if n else None,
        "hit_rate": prop(hit, num), "random_hit_rate": K / N,
        "z": z_prop(hit, num, K / N),
        "all_kill_rate": round(obs_all, 4), "all_kill_expected": round(exp_all, 4),
    }
    n2 = st["kill2"]["groups"]
    out["metrics"]["kill_group2"] = {
        "groups": n2, "all_miss_rate": round(st["kill2"]["all_miss"] / n2, 4) if n2 else None,
        "expected_all_miss": round(hg_prob(2, 0), 4),
    }
    for tag in ("dan", "yiyuan", "sijing2", "sijing3"):
        g = st[tag]["groups"]
        sizes = round(st[tag]["num"] / g, 2) if g else None
        exp_hit = None
        if g:
            # 按每组实际大小算命中期望
            exp_hit = sum(1 - hg_prob(sz, 0) for sz in st[tag].get("sizes", [])) / g
        out["metrics"][tag] = {
            "groups": g, "avg_size": sizes,
            "group_hit_rate": round(st[tag]["all_miss"] / g, 4) if g else None,
            "random_group_hit": round(exp_hit, 4) if exp_hit else None,
            "full_hit_rate": round(st[tag]["full"] / g, 4) if g else None,
            "random_full_hit": round(hg_prob(3, 3), 5) if sizes == 3 else None,
        }
    if tails:
        mt = sum(tails) / len(tails)
        p_tail = 1 - hg_prob(8, 0)  # 每个尾数 8 个号码（0-9 尾各 8 个，1..80）
        exp_tail = 3 * p_tail
        out["metrics"]["dan_tails"] = {
            "periods": len(tails), "mean_hit": round(mt, 4),
            "random_per_tail": round(p_tail, 4),
            "random_total": round(exp_tail, 4),
            "z": round((mt - exp_tail) / math.sqrt(3 * p_tail * (1 - p_tail) / len(tails)), 2),
            "dist": {str(k): tails.count(k) for k in range(4)},
        }
    if h20_obs:
        mean20 = sum(k * v for k, v in h20.items()) / h20_obs
        p6 = sum(v for k, v in h20.items() if k >= 6) / h20_obs
        exp6 = sum(hg_prob(20, k) for k in range(6, 21))
        out["metrics"]["codes20"] = {
            "periods": h20_obs, "mean_hit": round(mean20, 4), "random_mean": 5.0,
            "p_ge6": round(p6, 4), "random_p_ge6": round(exp6, 4),
            "dist": {str(k): h20[k] for k in range(0, 21) if h20[k]},
        }

    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps(out, ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())