# -*- coding: utf-8 -*-
"""表10「同数值」影子观察 API 路由"""
from __future__ import annotations

from fastapi import APIRouter, HTTPException

from backend.modules.table10_shadow.service import (
    compute_table10_for_period,
    get_period_detail,
    get_shadow_summary,
)

router = APIRouter(prefix="/api/table10-shadow", tags=["table10_shadow"])


@router.get("/summary")
def api_table10_shadow_summary():
    """获取表10「同数值」影子观察汇总、双口径自动计算、样本外回测与逐期对账流水。"""
    return get_shadow_summary()


@router.get("/period/{period}")
def api_table10_shadow_period(period: int):
    """获取指定期号的表10遗漏分层明细矩阵。"""
    res = get_period_detail(period)
    if res.get("status") == "not_found":
        raise HTTPException(status_code=404, detail=f"未找到期号 {period} 的表10录入记录")
    return res


@router.get("/computed/{period}")
def api_table10_shadow_computed(period: int):
    """按历史开奖自动计算指定期号的表10（图表3 + 图表10）全量矩阵与同数值池。"""
    res = compute_table10_for_period(period)
    if res.get("status") != "success":
        raise HTTPException(status_code=404, detail=f"无法计算期号 {period} 的表10数据")
    return res
