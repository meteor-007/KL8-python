# -*- coding: utf-8 -*-
"""KL8 复式大底极限减码器 · 引擎单元测试（不依赖真实历史文件）。"""
from __future__ import annotations

import os
import random
import sys

_HERE = os.path.dirname(os.path.abspath(__file__))
_DATA = os.path.dirname(_HERE)
if _DATA not in sys.path:
    sys.path.insert(0, _DATA)
if os.path.join(_DATA, "backend") not in sys.path:
    sys.path.insert(0, os.path.join(_DATA, "backend"))

from backend.modules.kl8_compress import engine  # noqa: E402


def make_draws(n: int):
    rng = random.Random(20261210)
    draws = []
    for t in range(n):
        nums = sorted(rng.sample(range(1, 81), 20))
        draws.append({"period": str(2026000 + t), "date": f"2026-01-{(t % 28) + 1:02d}",
                      "numbers": nums})
    return draws


def test_normalize_pool_dedup_and_bounds():
    assert engine.normalize_pool([8, 3, 8, 1]) == [1, 3, 8]
    try:
        engine.normalize_pool([1])
    except ValueError as exc:
        assert "至少" in str(exc)
    else:
        raise AssertionError("单码大底应报错")
    try:
        engine.normalize_pool(list(range(1, 17)))
    except ValueError as exc:
        assert "最多" in str(exc)
    else:
        raise AssertionError("超过 15 码应报错")


def test_wilson_interval_contains_point_estimate():
    lo, hi = engine.wilson_interval(18, 30)
    assert 0.0 <= lo <= 18 / 30 <= hi <= 1.0
    assert engine.wilson_interval(0, 0) == (0.0, 0.0)


def test_random_keep_hit_prob_edges():
    assert engine._random_keep_hit_prob(0, 10, 5) == 0.0
    assert engine._random_keep_hit_prob(6, 10, 5) == 1.0
    p = engine._random_keep_hit_prob(3, 10, 5)
    assert 0.8 < p < 1.0


def test_all_rules_produce_valid_split_and_determinism():
    draws = make_draws(80)
    pool = [3, 8, 14, 19, 23, 27, 33, 38, 42, 49, 56, 61, 67, 72, 78]
    first = engine.compute(draws, pool, 6, "ensemble", 12)
    second = engine.compute(draws, pool, 6, "ensemble", 12)
    assert first["kept"] == second["kept"] and first["killed"] == second["killed"]
    assert len(first["kept"]) == 6 and len(first["killed"]) == 9
    assert set(first["kept"]).isdisjoint(first["killed"])
    assert set(first["kept"]) | set(first["killed"]) == set(pool)
    for rk in engine.RULE_KEYS:
        out = engine.compute(draws, pool, 6, rk, 6)
        assert len(out["kept"]) == 6 and len(out["killed"]) == 9, rk
        assert out["backtest"]["periods"] == 6
        assert 0.0 <= out["backtest"]["wilson_low"] <= out["backtest"]["wilson_high"] <= 1.0


def test_no_lookahead_matches_same_period_backtest_row():
    """用前 T 期算出的「当期」结果，必须等于用 T+1 期回测时第 T 期那条记录。"""
    draws = make_draws(70)
    pool = [4, 9, 15, 21, 26, 32, 37, 43, 48, 55, 60, 66, 71, 76, 79]
    short = engine.compute(draws[:-1], pool, 5, "ensemble", 0)
    full = engine.compute(draws, pool, 5, "ensemble", 1)
    row = full["backtest"]["rows"][0]
    assert row["period"] == draws[-1]["period"]
    assert short["kept"] == row["kept"]
    assert short["killed"] == row["killed"]
    assert short["kept"] == [n for n in short["kept"]]
    assert set(short["kept"]).isdisjoint(short["killed"])


def test_keep_must_be_less_than_pool():
    draws = make_draws(40)
    try:
        engine.compute(draws, [1, 2, 3], 3, "ensemble", 5)
    except ValueError as exc:
        assert "小于" in str(exc)
    else:
        raise AssertionError("keep 等于池大小时应报错")


def test_numbers_payload_covers_all_80():
    out = engine.compute(make_draws(40), [5, 10, 20, 30], 2, "hot10", 5)
    assert len(out["numbers"]) == 80
    assert sum(1 for x in out["numbers"] if x["in_pool"]) == 4
    assert {x["n"] for x in out["numbers"] if x["kill"]} == set(out["killed"])
    assert out["rule_catalog"] and len(out["rule_catalog"]) == 10
