# -*- coding: utf-8 -*-
"""5期点位周期遗留追踪 API 路由"""
from __future__ import annotations

from fastapi import APIRouter, Query

from backend.modules.point_cycle5.cycle5_engine import get_point_cycle5_summary

router = APIRouter(prefix="/api/point-cycle5", tags=["point_cycle5"])


@router.get("/summary")
def api_point_cycle5_summary(cycles: int = Query(10, ge=3, le=50)):
    """获取当前 5 期点位周期（含逐期销账与待开奖遗留池）及多周期滚动验证统计。"""
    return get_point_cycle5_summary(recent_cycles=cycles)
