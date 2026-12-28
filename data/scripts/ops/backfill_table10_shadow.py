# -*- coding: utf-8 -*-
"""回填「表10 同数值」影子观察的历史前瞻账 (口径B = 图表3 遗漏层并列池)。

背景
----
表10 模块 2026-11-29 上线后只往日报 4.7 节写快照, 从未进前瞻账, 于是没有累计命中率、
进不了复盘与 BH-FDR 显著性。本脚本用**与每日收割完全相同的口径**
(`table10_shadow.service.compute_table10_for_period` 的 chart3.rf_numbers) 按历史逐期重算,
再走官方入口 `record_module_picks` 幂等写账, 最后 `reconcile_module_ledger` 补 actual/hits。

无未来函数
----------
compute_table10_for_period 只迭代目标期**之前**已开奖的期来计算遗漏/同数值, 开奖号码只用于
返回 draw_set, 不参与选号 —— 与线上每日收割同一函数, 因此回填结果与当年每日实算一致。

点位来源
--------
`storage/points/points_from_sources.csv` 的 points 列 (period → 20 码), 即当日真实点位。

用法
----
  python data/scripts/ops/backfill_table10_shadow.py                # dry-run, 只列出
  python data/scripts/ops/backfill_table10_shadow.py --apply        # 写账 + 对账
  python data/scripts/ops/backfill_table10_shadow.py --apply --from 2026150 --limit 200
  python data/scripts/ops/backfill_table10_shadow.py --module table10_resonance --apply
"""
from __future__ import annotations

import argparse
import csv
import os
import sys
from pathlib import Path

DATA = Path(__file__).resolve().parents[2]
for _p in (str(DATA), str(DATA / "backend")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

CSV_PATH = DATA / "storage" / "points" / "points_from_sources.csv"
HISTORY = DATA / "storage" / "raw" / "kl8_history_final.txt"


def _load_points_map() -> dict:
    """period -> points(set[int])，来自点位源台账。"""
    out: dict = {}
    if not CSV_PATH.exists():
        return out
    with open(CSV_PATH, encoding="utf-8-sig", newline="") as f:
        for row in csv.DictReader(f):
            p = (row.get("period") or "").strip()
            pts = (row.get("points") or "").strip()
            if not p.isdigit() or not pts:
                continue
            nums = {int(x) for x in pts.replace(",", " ").split() if x.isdigit()}
            if len(nums) >= 10:
                out[int(p)] = nums
    return out


def _latest_drawn_period() -> int:
    with open(HISTORY, encoding="utf-8", errors="replace") as f:
        first = f.readline()
    for seg in first.replace(" ", "").split(","):
        if seg.startswith("period:"):
            return int(seg.split(":", 1)[1])
    raise RuntimeError("无法从 kl8_history_final.txt 读取最新期号")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--apply", action="store_true", help="真正写账(默认 dry-run)")
    ap.add_argument("--from", dest="from_period", type=int, default=0)
    ap.add_argument("--limit", type=int, default=150, help="最多回填多少期(取最近 N 期)")
    ap.add_argument("--module", default="table10_shadow",
                    choices=["table10_shadow", "table10_resonance"],
                    help="table10_shadow=口径B全池; table10_resonance=口径C 同数值∩点位")
    args = ap.parse_args()

    from backend.modules.table10_shadow.service import compute_table10_for_period
    from backend.core.module_gate import record_module_picks, reconcile_module_ledger, _load_module_ledger

    pts_map = _load_points_map()
    latest = _latest_drawn_period()
    periods = sorted(p for p in pts_map if p >= args.from_period and p <= latest)
    periods = periods[-args.limit:]

    existing = {(r.get("period"), r.get("module")) for r in _load_module_ledger()}
    print(f"点位台账: {len(pts_map)} 期 | 最新开奖: {latest} | 候选回填: {len(periods)} 期")
    print(f"模块: {args.module} | {'期号':>8} {'池(码数)':>8} {'号码'}")
    todo = []
    for p in periods:
        if (str(p), args.module) in existing:
            continue
        res = compute_table10_for_period(p)
        if res.get("status") != "success":
            print(f"{p:>8}  {'--':>8}  计算失败")
            continue
        key = "rf_point_resonance" if args.module == "table10_resonance" else "rf_numbers"
        picks = sorted({int(x) for x in (res.get("chart3", {}).get(key) or [])
                        if isinstance(x, (int, float)) and 1 <= int(x) <= 80})
        if not picks:
            print(f"{p:>8}  {0:>8}  (空池, 跳过)")
            continue
        todo.append((p, picks))
        print(f"{p:>8}  {len(picks):>8}  {' '.join(f'{n:02d}' for n in picks)}")

    print(f"── 待写入 {len(todo)} 期 ──")
    if not args.apply:
        print("dry-run 结束; 加 --apply 写入前瞻账并自动对账")
        return 0

    added = record_module_picks_batch(todo, record_module_picks, args.module)
    filled = reconcile_module_ledger()
    rows = [r for r in _load_module_ledger()
            if r.get("module") == args.module and r.get("actual") is not None]
    picks_n = sum(len(r.get("picks") or []) for r in rows)
    hits_n = sum(int(r.get("hits") or 0) for r in rows)
    print(f"✅ 写账 {added} 期, 对账补 actual {filled} 条")
    if picks_n:
        print(f"📊 {args.module} 已对账 {len(rows)} 期: 票 {picks_n} 中 {hits_n} = {hits_n / picks_n * 100:.2f}% "
              f"(Lift {hits_n / picks_n / 0.25:.2f}x)")
    return 0


def record_module_picks_batch(todo, record_fn, module: str = "table10_shadow") -> int:
    """逐期调用官方入口 (record_module_picks 一次只收一期)。"""
    added = 0
    for p, picks in todo:
        added += record_fn(int(p), {module: picks})
    return added


if __name__ == "__main__":
    raise SystemExit(main())
