# -*- coding: utf-8 -*-
import os
import unittest

from fastapi.testclient import TestClient

from backend.core.module_gate import decree_status_of, is_module_active
from backend.modules.point_cycle5.cycle5_engine import (
    evaluate_cycle,
    get_point_cycle5_summary,
    point_neighborhood,
)
from backend.utils.paths import data_path


class TestPointCycle5(unittest.TestCase):
    def test_point_neighborhood_bounds(self):
        self.assertEqual(point_neighborhood(7), [6, 7, 8])
        self.assertEqual(point_neighborhood(1), [1, 2])
        self.assertEqual(point_neighborhood(80), [79, 80])

    def test_module_gate_observation_only(self):
        self.assertEqual(decree_status_of("point_cycle5"), "observation")
        self.assertTrue(is_module_active("point_cycle5"))

    def test_evaluate_cycle_synthetic(self):
        # 5-period synthetic cycle where period 1 point 07 ({6,7,8}) misses P1, hits in P2 via 08
        draws = {
            1: {20, 21, 22, 23, 24, 25, 26, 27, 28, 29, 30, 31, 32, 33, 34, 35, 36, 37, 38, 39},
            2: {8, 40, 41, 42, 43, 44, 45, 46, 47, 48, 49, 50, 51, 52, 53, 54, 55, 56, 57, 58},
            3: set(range(61, 81)),
            4: set(range(41, 61)),
        }
        items = [
            (1, "2026-01-01", [7, 21]),
            (2, "2026-01-02", [10, 41]),
            (3, "2026-01-03", [12, 62]),
            (4, "2026-01-04", [15, 45]),
            (5, "2026-01-05", [20, 50]),  # pending draw
        ]
        ev = evaluate_cycle(items, draws)
        self.assertFalse(ev["is_complete_drawn"])
        self.assertEqual(ev["steps"][0]["own_unopened_count"], 1)  # pt 7 unopened in P1
        self.assertEqual(ev["steps"][1]["incoming_residual_opened_count"], 1)  # pt 7 opened by 08 in P2
        # Step 5 pending should hold pt 10 (from P2), pt 12 (from P3), pt 15 (from P4) -> 3 residuals
        s5 = ev["steps"][4]
        self.assertFalse(s5["is_drawn"])
        self.assertEqual(s5["incoming_residual_count"], 3)

    def test_summary_api_and_frontend_build(self):
        res = get_point_cycle5_summary(recent_cycles=10)
        self.assertEqual(res["status"], "success")
        self.assertGreaterEqual(res["non_overlapping_audit"]["cycles_count"], 60)
        self.assertGreaterEqual(res["rolling_audit"]["cycles_count"], 300)
        self.assertEqual(len(res["latest_cycle"]["steps"]), 5)

        from backend.api.api_server import app
        client = TestClient(app)
        resp = client.get("/api/point-cycle5/summary?cycles=8")
        self.assertEqual(resp.status_code, 200)
        body = resp.json()
        self.assertEqual(body["status"], "success")
        self.assertEqual(len(body["recent_cycles"]), 8)

        index_path = data_path("frontend", "static", "index.html")
        with open(index_path, "r", encoding="utf-8") as f:
            html = f.read()
        self.assertIn("point_cycle5_cockpit", html)

    def test_ladder_5_to_7_with_7_standard(self):
        from backend.modules.point_cycle5.cycle5_engine import get_point_cycle_ladder

        res = get_point_cycle_ladder()
        self.assertEqual(res["status"], "success")
        self.assertEqual(res["standard_cycle"], 7)
        self.assertEqual([r["n"] for r in res["ladder"]], [5, 6, 7])
        for row in res["ladder"]:
            self.assertEqual(row["status"], "success")
            self.assertGreaterEqual(row["cycles"], 30)
            self.assertEqual(row["unopened_periods"], row["n"] - 1)
            self.assertIn("pos", row)
            self.assertIn("balls", row)
            self.assertGreaterEqual(row["any_hit_cycle_rate"], 0.0)
            self.assertGreater(row["pos"]["total"], 0)
            self.assertEqual(row["is_standard"], row["n"] == 7)
        self.assertNotIn("current_pools", res)

        summary = get_point_cycle5_summary(recent_cycles=5)
        self.assertIn("ladder_audit", summary)
        self.assertEqual(
            [r["n"] for r in summary["ladder_audit"]["ladder"]], [5, 6, 7]
        )
        cd = summary.get("cycle_detail") or {}
        self.assertEqual(cd.get("status"), "success")
        self.assertEqual(cd.get("cycle_len"), 7)
        self.assertEqual(len(cd.get("steps") or []), 7)
        for st in cd["steps"]:
            for e in st.get("unopened") or []:
                self.assertIn("misses", e)
                self.assertIn("balls", e)
        self.assertTrue(cd.get("number_misses"))

    def test_report_renders_ladder_section(self):
        import importlib.util

        report_path = data_path("scripts", "ops", "point_cycle5_report.py")
        spec = importlib.util.spec_from_file_location("point_cycle5_report_mod", report_path)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)  # type: ignore[union-attr]
        text = "\n".join(mod.build("2026337"))
        self.assertIn("5→7 期点位遗漏阶梯", text)
        self.assertIn("★标准", text)
        self.assertIn("7 期逐期点位未出明细", text)
        self.assertIn("号码未出次数", text)
        self.assertNotIn("累计未开出的点位", text)
        self.assertNotIn("当前各档未出点位池", text)
        self.assertIn("| 周期N |", text)


if __name__ == "__main__":
    unittest.main()
