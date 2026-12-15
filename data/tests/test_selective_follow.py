# -*- coding: utf-8 -*-
"""单胆选择性跟注判定（build_hit_review_section 第 8.3 节）单测。

2026-12-15 D 项：100 期单胆 Wilson95 下界 > 25% → 通过；否则观察/暂停。
"""
import json
import os
import sys
import tempfile
import unittest

PROJ_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if PROJ_DIR not in sys.path:
    sys.path.insert(0, PROJ_DIR)

from backend.pipeline.generate_standard_full_report import build_hit_review_section


def _write_n100(tmp: str, hits: int, n: int = 100) -> None:
    cache = os.path.join(tmp, "storage", "cache", "sixteen_period")
    os.makedirs(cache, exist_ok=True)
    rate = hits / n * 100
    payload = {
        "stats": {
            "n_periods": n,
            "gold_hit_count": hits,
            "gold_hit_rate": rate,
            "gold_lift": (hits / n) / 0.25,
        },
        "rows": [],
    }
    with open(os.path.join(cache, "latest_review_n100.json"), "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False)


class TestSelectiveFollow(unittest.TestCase):
    def test_pass_when_wilson_lo_above_baseline(self):
        with tempfile.TemporaryDirectory() as tmp:
            _write_n100(tmp, 40)  # 40% * 100 → Wilson lo ≈ 31% > 25%
            sec = build_hit_review_section(tmp, "2026999")
            self.assertIn("选择性跟注", sec)
            self.assertIn("✅ 通过", sec)

    def test_pause_when_not_above_baseline(self):
        with tempfile.TemporaryDirectory() as tmp:
            _write_n100(tmp, 10)  # 10% 单胆命中率, 明显低于基线
            sec = build_hit_review_section(tmp, "2026999")
            self.assertIn("选择性跟注", sec)
            self.assertIn("⏸ 暂停", sec)

    def test_no_cache_is_neutral(self):
        with tempfile.TemporaryDirectory() as tmp:
            sec = build_hit_review_section(tmp, "2026999")
            self.assertIn("无 100 期复盘缓存", sec)


if __name__ == "__main__":
    unittest.main()
