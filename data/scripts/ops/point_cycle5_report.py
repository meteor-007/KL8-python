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

DEFAULT_HEADING = "### 5期点位周期遗留追踪与滚动验证（point_cycle5）—— 【观察级 · 只记账不投票】"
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
    """把引擎 summary 渲染成 markdown 行（不含前后分隔线）。"""
    pc5 = summary or {}
    L: list[str] = [heading, ""]
    if pc5.get("status") != "success":
        L.append(f"{missing_marker}(5期点位周期引擎本次输出异常/缺失)")
        L.append("")
        return L

    _lc = pc5["latest_cycle"]
    _s5 = _lc["steps"][-1]
    _noa = pc5.get("non_overlapping_audit", {}) or {}
    _rla = pc5.get("rolling_audit", {}) or {}
    _pos5 = _noa.get("step5_residual_pos", {}) or {}
    _bal5 = _noa.get("step5_residual_balls", {}) or {}
    _rpos5 = _rla.get("step5_residual_pos", {}) or {}
    _mc = pc5.get("mc_significance", {}) or {}

    L.append(f"> **操盘手大白话提示**：{pc5.get('verdict', '')}")
    L.append("")
    _drawn_tag = "已开奖" if _s5.get("is_drawn") else "待开奖"
    L.append(
        f"- **当前活跃 5 期周期**：`{_lc.get('cycle_range', '')}`"
        f"（第5期 `{_s5.get('period', '')}` {_drawn_tag}）"
    )
    if not _s5.get("is_drawn"):
        _res_str = " ".join(
            f"第{r.get('origin_step')}期位{r.get('pos_idx')}·{int(r.get('point', 0)):02d}"
            for r in _s5.get("incoming_residuals", [])
        )
        _pool_str = " ".join(f"{x:02d}" for x in _s5.get("incoming_unique_balls", []))
        L.append(
            f"- **⏳ 进入第5期未开出遗留位置"
            f" ({_s5.get('incoming_residual_count', 0)}个)**：`{_res_str or '已清零'}`"
        )
        L.append(
            f"- **📦 遗留展开去重号码池"
            f" ({_s5.get('incoming_unique_balls_count', 0)}码)**：`{_pool_str or '无'}`"
        )
    L.append(
        f"- **📊 {_noa.get('cycles_count', 0)}个完整周期第5期收官**："
        f"点位级(三中一) `{_pos5.get('hits', 0)}/{_pos5.get('total', 0)}` "
        f"(`{_pos5.get('hit_rate', 0) * 100:.1f}%`, Lift=`{_pos5.get('lift', 0):.3f}x`) "
        f"｜ 单码 `{_bal5.get('hits', 0)}/{_bal5.get('total', 0)}` "
        f"(`{_bal5.get('hit_rate', 0) * 100:.1f}%`, Lift=`{_bal5.get('lift', 0):.3f}x`) "
        f"｜ {_rla.get('cycles_count', 0)}个滚动窗Lift=`{_rpos5.get('lift', 0):.3f}x`"
    )
    if _mc.get("status") == "success":
        L.append(
            f"- **🧪 MC置换检验(近{_mc.get('cycles', 0)}块, 固定遗留池×随机开奖"
            f"{_mc.get('n_sim', 0)}次)**：实测 `{_mc.get('real_hits', 0)}/"
            f"{_mc.get('monitored_positions', 0)}` vs null "
            f"`{_mc.get('null_mean', 0)}±{_mc.get('null_std', 0)}` "
            f"｜ z=`{_mc.get('z', 0)}` 双尾p=`{_mc.get('p_two_sided', 1)}` "
            f"→ **{_mc.get('verdict', '')}**"
        )
    _tk = pc5.get("topk_ladder", {}) or {}
    if _tk.get("status") == "success" and _tk.get("ladder"):
        _lad = " ｜ ".join(
            f"Top{x['k']}:`{x['hit_balls']}/{x['stake']}`"
            f"(Lift=`{x['lift']}x`,≥1中`{x['any_hit_block_rate'] * 100:.0f}%`)"
            for x in _tk["ladder"]
        )
        L.append(
            f"- **💰 Top-k 成本召回阶梯(近{_tk.get('cycles', 0)}块s5遗留池,"
            f"按遗留频次排序)**：{_lad}"
        )
    _la = pc5.get("ladder_audit", {}) or {}
    _lad_rows = [r for r in (_la.get("ladder") or []) if r.get("status") == "success"]
    if _lad_rows:
        L.append("- **📈 5→7 期点位遗漏阶梯（同一口径：前 N-1 期累计未出点位在第 N 期回补｜7期=标准档）**：")
        L.append("")
        L.append("| 周期N | 完整周期 | 点位命中率 | 点位Lift | 单码命中率 | 单码Lift | ≥1码中周期 | 近12周期Lift |")
        L.append("|---|---|---|---|---|---|---|---|")
        for _r in _lad_rows:
            _pos = _r.get("pos") or {}
            _balls = _r.get("balls") or {}
            _n_label = f"{_r.get('n')}期 ★标准" if _r.get("is_standard") else f"{_r.get('n')}期"
            L.append(
                f"| {_n_label} | {_r.get('cycles', 0)} | "
                f"{_pos.get('hit_rate', 0) * 100:.1f}% | {_pos.get('lift', 0):.3f}x | "
                f"{_balls.get('hit_rate', 0) * 100:.1f}% | {_balls.get('lift', 0):.3f}x | "
                f"{_r.get('any_hit_cycle_rate', 0) * 100:.0f}% | {_r.get('recent_lift', 0):.3f}x |"
            )
        L.append("")
    _pools = _la.get("current_pools") or []
    if _pools:
        L.append("- **🧮 当前各档未出点位池（最新窗口）**：")
        for _p in _pools:
            _tag = "已开奖" if _p.get("is_drawn") else "待开奖"
            if _p.get("is_standard"):
                _tag = f"标准档·{_tag}"
            _bl = _p.get("balls") or []
            _bl_s = " ".join(f"{int(b):02d}" for b in _bl[:30])
            _more = "" if len(_bl) <= 30 else f" …共{len(_bl)}码"
            L.append(
                f"  - **{_p.get('n')}期（{_p.get('unopened_periods')}期未出）**："
                f"点位{_p.get('residual_count', 0)}个/号码{_p.get('balls_count', 0)}码 [{_tag}]"
                f"：`{_bl_s or '无'}{_more}`"
            )
        L.append("")
    L.append("")
    L.append(
        "> ⚠️ 本模块为**观察级账本**（前瞻账实测与随机基线无统计差异）："
        "只记账、不投票、不产号码，因此不进模块票数汇总、不进收割前瞻账、"
        "不参与选1~选10。"
    )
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
