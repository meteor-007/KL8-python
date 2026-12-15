# -*- coding: utf-8 -*-
"""前瞻账显著性 / 玩法概率模型 / 30码覆盖优化 单测。

覆盖 2026-12-15 B/C/D 三项新增能力：
- forward_significance：近 30 期半衰期加权、BH-FDR 门控、未开奖行不得计入；
- pick_prob_model：选2/选3 共现概率的收缩与排序；
- coverage_optimizer：Poisson-Binomial 分布与 ≥11 码贪心选号；
- thirty_ball_benchmark：方案9 已注册。
"""
import os
import sys
import unittest

PROJ_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if PROJ_DIR not in sys.path:
    sys.path.insert(0, PROJ_DIR)

from backend.core import forward_significance as fs
from backend.core import pick_prob_model as ppm
from backend.core import coverage_optimizer as cov
from backend.modules.spear_shield_portfolio.thirty_ball_benchmark import STRATEGY_REGISTRY


def _rows(module: str, n: int, hit_every: int, start: int = 100):
    """构造 n 期前瞻账行：每 hit_every 期中 1 期命中（hits=1）。"""
    rows = []
    for i in range(n):
        hit = bool(hit_every) and i % hit_every == 0
        rows.append({
            "period": start + i,
            "module": module,
            "picks": [1, 2, 3, 4],
            "actual": [1, 2, 3, 4] if hit else [5],
            "hits": 1 if hit else 0,
        })
    return rows


class TestForwardSignificance(unittest.TestCase):
    def test_group_stats_and_gate(self):
        rows = (_rows("m_hot", 40, 2)
                + _rows("m_cold", 40, 1000, start=100)
                + _rows("m_few", 5, 2, start=130))
        # 未开奖行（actual=None）必须被剔除，不得拉低分母
        rows.append({"period": 999, "module": "m_hot", "picks": [1], "actual": None, "hits": None})
        stats = fs.compute_module_stats(rows=rows)
        heat = stats["modules"]["m_hot"]
        cold = stats["modules"]["m_cold"]
        few = stats["modules"]["m_few"]
        self.assertGreater(heat["window_rate"], 0.45)
        self.assertLessEqual(heat["window_rate"], 0.55)
        self.assertTrue(heat["passed"])
        self.assertFalse(cold["passed"])
        self.assertTrue(few["insufficient"])
        self.assertEqual(few["weight"], 1.0)
        self.assertLess(heat["bh_q"], 0.10)
        self.assertGreater(heat["weight"], 1.0)
        wm = fs.weight_map(stats)
        self.assertGreater(wm["m_hot"], 1.0)
        self.assertEqual(wm["m_cold"], 1.0)

    def test_unsettled_rows_ignored(self):
        rows = _rows("m_only", 10, 2)
        rows.append({"period": 9999, "module": "m_only", "picks": [1], "actual": None, "hits": None})
        stats = fs.compute_module_stats(rows=rows)
        self.assertEqual(stats["modules"]["m_only"]["n_periods"], 10)


class TestPickProbModel(unittest.TestCase):
    def test_pair_and_triple_prob(self):
        periods = []
        for i in range(120):
            base = list(range(3, 81))
            nums = base[:18] + [1, 2] if i % 2 == 0 else base[:18] + [1, 3]
            periods.append(nums)
        pp = ppm.pair_prob(1, 2, periods)
        self.assertGreater(pp["lift"], 1.0)
        self.assertLessEqual(pp["prob_lo"], pp["prob"])
        self.assertGreater(pp["n"], 0)
        tp = ppm.triple_ge2_prob(1, 2, 3, periods)
        self.assertGreaterEqual(tp["prob"], 0.0)
        self.assertLessEqual(tp["prob"], 1.0)
        ranked = ppm.rank_pairs([1, 2, 3, 4, 5, 6], periods=periods, top=3)
        self.assertEqual(len(ranked), 3)
        self.assertGreaterEqual(ranked[0]["prob"], ranked[-1]["prob"])


class TestCoverageOptimizer(unittest.TestCase):
    def test_pmf_and_select(self):
        probs = {n: 0.25 for n in range(1, 81)}
        probs[1] = 1.0
        pmf = cov.poisson_binomial_pmf([probs[n] for n in sorted(probs)])
        self.assertAlmostEqual(sum(pmf), 1.0, places=9)
        self.assertGreater(cov.p_ge_from_pmf(pmf, 11), 0.0)
        res = cov.select_coverage_30(probs, swaps=0)
        picks = res["picks"]
        self.assertEqual(len(picks), 30)
        self.assertEqual(len(set(picks)), 30)
        self.assertIn(1, picks)                        # 概率 1.0 的号码必须入选
        self.assertGreater(res["p_ge"], 0.05)
        self.assertLessEqual(res["p_ge"], 0.5)


class TestBenchmarkRegistry(unittest.TestCase):
    def test_strategy9_registered(self):
        self.assertIn("strategy_9_coverage_opt", STRATEGY_REGISTRY)
        self.assertTrue(callable(STRATEGY_REGISTRY["strategy_9_coverage_opt"][1]))


if __name__ == "__main__":
    unittest.main()
