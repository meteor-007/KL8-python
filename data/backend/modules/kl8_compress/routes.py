# -*- coding: utf-8 -*-
"""KL8 复式大底极限减码器 · HTTP 路由（系统级，始终挂载）。"""
from __future__ import annotations

from typing import List

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from backend.modules.kl8_compress import engine, service

router = APIRouter(prefix="/api/kl8-compress", tags=["kl8-compress"])


class CompressRequest(BaseModel):
    pool: List[int] = Field(default_factory=list, description="复式大底 2~15 码")
    keep: int = Field(default=8, description="压缩后保留码数")
    rule: str = Field(default=engine.DEFAULT_RULE, description="杀号规则 key")
    backtest_periods: int = Field(default=engine.DEFAULT_BACKTEST_PERIODS,
                                  description="回测期数 0~100")


@router.get("/catalog")
def get_catalog():
    try:
        return service.catalog()
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(status_code=500, detail=f"减码器初始化失败: {exc}")


@router.post("/compress")
def post_compress(req: CompressRequest):
    try:
        return service.compress(req.pool, req.keep, req.rule, req.backtest_periods)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(status_code=500, detail=f"减码计算失败: {exc}")
