# -*- coding: utf-8 -*-
"""point_cycle5「5期点位周期遗留追踪」统一渲染器 —— 三处共用同一份文案。

为什么要有这个文件
------------------
同一块内容（活跃5期周期、遗留位置、遗留号码池、历史收官账、MC 置换检验、
Top-k 成本召回阶梯）原先只写在
`backend/pipeline/generate_standard_full_report.py` 里，导致：

  * 全模块预测明细有这一节；
  * 预测研报 forecast_report_<period>.md **没有**；
  * 全系统研报 daily_master_report_<period>.md **没有**。

用户每天看到的"研报"因此少一大块详细数据，且各文件格式对不上。
现在把渲染抽到这里，三处都调用 `build()`，文案只有一份，不会再漂。

用法
----
    python scripts/ops/point_cycle5_report.py --period 2026329
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

DATA = Path(__file__).resolve().parents[2]
if str(DATA) not in sys.path:
    sys.path.insert(0, str(DATA))

DEFAULT_HEADING = "### 点位周期遗留追踪（7期=标准档）与滚动验证（point_cycle5）—— 【观察级 · 只记账不投票】"
DEFAULT_MISSING = "⚠️ 数据缺失"


def load_summary(recent_cycles: int = 10) -> dict:
    """调用 point_cycle5 引擎；任何异常都降级成空 dict，绝不打断研报。"""
    try:
        from backend.modules.point_cycle5.cycle5_engine import (  # noqa: PLC0415
            get_point_cycle5_summary,
        )
    except Exception:
        return {}
    try:
        return get_point_cycle5_summary(recent_cycles=recent_cycles) or {}
    except Exception:
        return {}


def render(
    summary: dict,
    heading: str = DEFAULT_HEADING,
    missing_marker: str = DEFAULT_MISSING,
) -> list[str]:
    """把引擎 summary 渲染成 markdown 行（不含前后分隔线）。

    2026-12-30 用户要求：本节只输出 7 行「未出号码」清单（第1→7期顺序），
    统计口径、MC 检验、Top-k 阶梯等一律不再渲染。
    """
    pc5 = summary or {}
    L: list[str] = [heading, ""]
    if pc5.get("status") != "success":
        L.append(f"{missing_marker}(5期点位周期引擎本次输出异常/缺失)")
        L.append("")
        return L
    cd = pc5.get("cycle_detail", {}) or {}
    for st in (cd.get("steps") or []):
        nums = sorted({int(e["point"]) for e in (st.get("unopened") or [])
                       if e.get("point") is not None})
        L.append("未出号码：" + (" ".join(f"{n:02d}" for n in nums) if nums else "无"))
    L.append("")
    return L


def build(
    period: str | None = None,
    recent_cycles: int = 10,
    heading: str = DEFAULT_HEADING,
    missing_marker: str = DEFAULT_MISSING,
) -> list[str]:
    """period 仅用于日志/标题语境；引擎本身按最新周期算。"""
    return render(load_summary(recent_cycles), heading=heading, missing_marker=missing_marker)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--period", default=None)
    ap.add_argument("--recent-cycles", type=int, default=10)
    args = ap.parse_args()
    text = "\n".join(build(args.period, args.recent_cycles))
    print(text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
