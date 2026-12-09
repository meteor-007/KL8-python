# -*- coding: utf-8 -*-
import os
import unittest

from fastapi.testclient import TestClient

from backend.core.module_gate import decree_status_of, is_module_active
from backend.modules.table10_shadow.service import (
    compute_table10_for_period,
    get_period_detail,
    get_shadow_summary,
)
from backend.utils.paths import data_path


class TestTable10Shadow(unittest.TestCase):
    def test_module_gate_observation_only(self):
        self.assertEqual(decree_status_of("table10_shadow"), "observation")
        self.assertTrue(is_module_active("table10_shadow"))
        self.assertNotEqual(decree_status_of("table10_shadow"), "votable")

    def test_computed_317_and_318_same_value(self):
        c317 = compute_table10_for_period(2026317)
        self.assertEqual(c317["status"], "success")
        # 317 图表3口诀实证：13,56 (OUT=1同112), 19,22,52,40,75 (OUT=3同60/58), 60,68 (OUT=1最小同93)
        for num in (13, 56, 19, 22, 52, 40, 75, 60, 68):
            self.assertIn(num, c317["chart3"]["rf_numbers"])

        c318 = compute_table10_for_period(2026318)
        self.assertEqual(c318["status"], "success")
        self.assertIn(40, c318["chart10"]["rf_numbers"])
        self.assertIn(67, c318["chart10"]["rf_numbers"])
        self.assertEqual(c318["chart3"]["rf_numbers"], [18, 20, 28, 32, 41, 52, 58, 77, 78])

    def test_shadow_summary_and_period_detail(self):
        summary = get_shadow_summary()
        self.assertEqual(summary["status"], "success")
        self.assertEqual(summary["module_status"], "observation")
        self.assertGreaterEqual(summary["metrics"]["total_periods"], 10)
        self.assertIsNotNone(summary["latest"])
        self.assertIsNotNone(summary["computed_target"])
        self.assertIn("60", summary["oos_audit"]["windows"])

        detail_318 = get_period_detail(318)
        self.assertEqual(detail_318["status"], "success")
        self.assertTrue(detail_318["is_drawn"])
        self.assertTrue(len(detail_318["matrix"]) > 0)

        # 未开奖期必须"动态取最新期的下一期"：写死 320 到 2026-12 已被开奖，断言会随数据增长失效。
        target = summary.get("computed_target") or {}
        self.assertTrue(target.get("period"), "computed_target 缺失，无法验证未开奖期明细")
        detail_next = get_period_detail(target["period"])
        self.assertEqual(detail_next["status"], "success")
        self.assertFalse(detail_next["is_drawn"])
        # 未开奖期在台账里还没有遗漏分层行，matrix 允许为空（是同数值计算的输入，不是输出）
        self.assertIsInstance(detail_next["matrix"], list)

        detail_317 = get_period_detail(317)
        self.assertEqual(detail_317["status"], "success")

    def test_api_endpoints_and_frontend_build(self):
        from backend.api.api_server import app

        client = TestClient(app)
        resp = client.get("/api/table10-shadow/summary")
        self.assertEqual(resp.status_code, 200)
        body = resp.json()
        self.assertEqual(body["status"], "success")
        self.assertEqual(body["module_status"], "observation")

        resp_c = client.get("/api/table10-shadow/computed/2026318")
        self.assertEqual(resp_c.status_code, 200)
        self.assertIn(40, resp_c.json()["chart10"]["rf_numbers"])

        resp_p = client.get("/api/table10-shadow/period/318")
        self.assertEqual(resp_p.status_code, 200)
        self.assertEqual(resp_p.json()["period"], 318)

        resp_404 = client.get("/api/table10-shadow/period/999999")
        self.assertEqual(resp_404.status_code, 404)

        index_path = data_path("frontend", "static", "index.html")
        self.assertTrue(os.path.exists(index_path))
        with open(index_path, "r", encoding="utf-8") as f:
            html = f.read()
        self.assertIn("table10_shadow_cockpit", html)


if __name__ == "__main__":
    unittest.main()
