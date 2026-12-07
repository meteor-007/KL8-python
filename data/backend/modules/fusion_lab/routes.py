# -*- coding: utf-8 -*-
"""今日全维度选号实验室 API。

端点（GET，全部只读）：
  /api/fusion-lab/overview   一次给全：组合打分 + 融合选号 + 三高/胆码杀号 + 回测 + 形态研究
  /api/fusion-lab/quality    单期组合打分明细
  /api/fusion-lab/picks      融合选号对账台账（近 N 期）
  /api/fusion-lab/backtests  胆码/杀号/胆尾与融合选号回测
  /api/fusion-lab/pattern    2020 至今形态研究结论
"""
from __future__ import annotations

import logging
from typing import Optional

from fastapi import APIRouter, HTTPException, Query

from backend.modules.fusion_lab import service

logger = logging.getLogger("k8quant.api")
router = APIRouter(prefix="/api/fusion-lab", tags=["fusion-lab"])


@router.get("/overview")
def get_overview(period: Optional[str] = Query(None, description="目标期号，缺省=最新开奖+1")):
    try:
        res = service.overview(period)
    except Exception as e:  # noqa: BLE001
        logger.exception("fusion-lab overview 失败")
        raise HTTPException(status_code=500, detail=f"overview 失败: {e}")
    if res.get("status") == "error":
        raise HTTPException(status_code=500, detail=res.get("message"))
    return res


@router.get("/quality")
def get_quality(period: str = Query(..., description="期号")):
    q = service.ensure_quality(str(period))
    if not q:
        raise HTTPException(status_code=404, detail=f"{period} 组合打分产物不存在")
    return q


@router.get("/picks")
def get_picks(limit: int = Query(30, ge=1, le=200)):
    return {"ledger": service.fusion_ledger(limit)}


@router.get("/backtests")
def get_backtests():
    return service.backtests()


@router.get("/pattern")
def get_pattern():
    return service.pattern()