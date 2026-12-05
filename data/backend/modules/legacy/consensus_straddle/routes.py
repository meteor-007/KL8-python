# -*- coding: utf-8 -*-
"""三维交集共识定胆与选2冷热对冲 API 路由

数据口径与研报第 1.2 节完全一致：引擎落盘的
storage/outputs/reports/consensus_straddle_report_{期号}.md 与
consensus_straddle_latest.json 结构化快照。
"""
from __future__ import annotations

import json
import os

from fastapi import APIRouter, HTTPException, Query

from backend.utils.paths import get_outputs_dir

router = APIRouter(prefix="/api/consensus_straddle", tags=["consensus_straddle"])

_SNAPSHOT = "reports/consensus_straddle_latest.json"


def _snapshot_path() -> str:
    return os.path.join(get_outputs_dir(), _SNAPSHOT)


def _load_snapshot():
    path = _snapshot_path()
    if not os.path.exists(path):
        return None
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return None


@router.get("/summary")
def api_consensus_summary():
    """读取最近一次三维共识推演的结构化快照（前端驾驶舱主数据）。"""
    data = _load_snapshot()
    if not data:
        raise HTTPException(status_code=404, detail="暂无三维共识快照，请先运行一次 (POST /api/consensus_straddle/run)")
    return {"status": "ok", **data}


@router.get("/report")
def api_consensus_report(period: int | None = Query(None, description="指定期号，缺省取 latest")):
    """返回当期 markdown 研报原文（与标准研报第 1.2 节同源）。"""
    name = f"consensus_straddle_report_{period}.md" if period else "consensus_straddle_report_latest.md"
    path = os.path.join(get_outputs_dir(), "reports", name)
    if not os.path.exists(path):
        raise HTTPException(status_code=404, detail=f"未找到研报: {name}")
    with open(path, encoding="utf-8") as f:
        return {"status": "ok", "period": period, "markdown": f.read()}


@router.post("/run")
def api_consensus_run(period: int | None = Query(None, description="目标期号，缺省=下一期")):
    """重算一次三维共识（同步执行，供驾驶舱手动刷新）。"""
    from backend.modules.legacy.consensus_straddle.engine import run_consensus_prediction

    try:
        result = run_consensus_prediction(target_period=period)
    except Exception as e:  # noqa: BLE001
        raise HTTPException(status_code=500, detail=f"三维共识推演失败: {e}")
    return {"status": "ok", "target_period": result.target_period, "gold": result.consensus_gold}