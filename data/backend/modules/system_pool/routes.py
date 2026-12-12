# -*- coding: utf-8 -*-
"""全系统汇总池 / 30码大底 / 缺口 / 速发 / 选1-10 / 多维共振 API 路由"""
from __future__ import annotations

from typing import Any, Dict, Optional

from fastapi import APIRouter, Query

from backend.modules.system_pool.service import (
    list_periods,
    load_multi_resonance,
    load_raw,
    load_system_pool,
)

router = APIRouter(prefix="/api/system_pool", tags=["system_pool"])


@router.get("/latest")
def api_system_pool_latest(period: Optional[str] = Query(None, description="期号，缺省取最新")):
    """全系统汇总：票池/共识梯队/30码大底/缺口/速发票面/选1-10/概率预算。"""
    return load_system_pool(period=period)


@router.get("/periods")
def api_system_pool_periods() -> Dict[str, Any]:
    """可选期号列表（降序）。"""
    return {"periods": list_periods()}


@router.get("/raw")
def api_system_pool_raw(period: Optional[str] = Query(None, description="期号，缺省取最新")):
    """整份全模块预测明细原文。"""
    return load_raw(period=period)


@router.get("/multi-resonance")
def api_system_pool_multi_resonance() -> Dict[str, Any]:
    """多维共振专家表决产物（只读 json，缺失/损坏时 ok=false 且 HTTP 200）。"""
    return load_multi_resonance()