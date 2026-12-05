# -*- coding: utf-8 -*-
"""三维共识 Web 落地：API 路由挂载与快照读取契约测试。"""
from __future__ import annotations


def test_consensus_route_mounted():
    from backend.api import api_server

    assert "consensus_straddle" not in api_server.RETIRED_ROUTERS_SKIPPED
    paths = set(api_server.app.openapi().get("paths", {}))
    assert "/api/consensus_straddle/summary" in paths
    assert "/api/consensus_straddle/run" in paths


def test_consensus_summary_endpoint_reads_snapshot():
    from fastapi.testclient import TestClient

    from backend.api.api_server import app

    client = TestClient(app)
    resp = client.get("/api/consensus_straddle/summary")
    # 快照未生成时允许 404（提示先跑一次），生成后必须是结构化 JSON
    assert resp.status_code in (200, 404)
    if resp.status_code == 200:
        body = resp.json()
        assert body.get("status") == "ok"
        assert isinstance(body.get("gold"), int)
        assert isinstance(body.get("defense_line"), list)
        assert isinstance(body.get("pairs"), list)