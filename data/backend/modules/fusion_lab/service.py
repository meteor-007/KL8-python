# -*- coding: utf-8 -*-
"""今日全维度选号实验室 · 数据服务层。

聚合四类已审计产物，**只读**，不在请求线程里重算重模型：
  1. quality_<period>.json  点位×形态组合打分（quality_numbers.py）
  2. fusion_pick.json / fusion_picks.csv  多信号融合选号（fusion_picker.py）
  3. other_numbers.json / other_numbers_backtest.json  胆码/杀号/胆尾（含回测）
  4. pattern_research.json  2020 至今 2100+ 期形态研究（含合成对照零模型）

产物缺失且可安全补齐时，才用子进程调用 scripts/ops 下生成脚本（幂等）。
"""
from __future__ import annotations

import csv
import json
import os
import re
import subprocess
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional

from backend.api.deps import PROJ_DIR, data_path
from backend.utils.paths import get_project_root

# 数据目录 / 工作目录约定：backend 以 data/ 为根，脚本以仓库根为工作目录
DATA_DIR = Path(PROJ_DIR)
REPO_DIR = Path(get_project_root())
POINTS_DIR = Path(data_path("points"))


# ────────────────────────────── 基础读取 ──────────────────────────────
def _json(name: str) -> Optional[dict]:
    p = POINTS_DIR / name
    if not p.is_file():
        return None
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except Exception:
        return None


def latest_draw_period() -> Optional[str]:
    """最新一期已开奖期号（历史文件首行 period:xxxxx）。"""
    p = Path(data_path("kl8_history_final.txt"))
    try:
        with p.open(encoding="utf-8") as f:
            m = re.search(r"period:(\d+)", f.readline())
        return m.group(1) if m else None
    except Exception:
        return None


def target_period() -> Optional[str]:
    latest = latest_draw_period()
    from backend.utils.periods import next_period as _np
    return str(_np(latest)) if latest else None


def _run_script(rel_path: str, *args: str, timeout: int = 180) -> tuple[bool, str]:
    """以仓库根为 cwd、data/ 进 PYTHONPATH 跑 scripts/ops 脚本。"""
    script = REPO_DIR / rel_path
    if not script.is_file():
        return False, f"脚本不存在: {script}"
    env = dict(os.environ)
    env["PYTHONPATH"] = str(DATA_DIR) + (os.pathsep + env["PYTHONPATH"] if env.get("PYTHONPATH") else "")
    env["PYTHONIOENCODING"] = "utf-8"
    try:
        r = subprocess.run(
            [sys.executable, str(script), *args],
            cwd=str(REPO_DIR), env=env, capture_output=True, text=True,
            encoding="utf-8", errors="replace", timeout=timeout,
        )
        return r.returncode == 0, (r.stdout or "") + (r.stderr or "")
    except Exception as e:  # noqa: BLE001
        return False, f"{type(e).__name__}: {e}"


def ensure_quality(period: str) -> Optional[dict]:
    """读 quality_<period>.json；不存在则用脚本现算一份。"""
    q = _json(f"quality_{period}.json")
    if q and str(q.get("period")) == str(period):
        return q
    ok, out = _run_script("scripts/ops/quality_numbers.py", "--period", period)
    q = _json(f"quality_{period}.json")
    if q:
        q["_generated"] = ok
        return q
    return {"period": period, "error": out[-400:] or "生成失败"}


def ensure_fusion(period: str) -> Optional[dict]:
    """读 fusion_pick.json；期号不符则现算（pick 会同步刷新 json）。"""
    f = _json("fusion_pick.json")
    if f and str(f.get("period")) == str(period):
        return f
    _run_script("scripts/ops/fusion_picker.py", "pick", "--period", period)
    f = _json("fusion_pick.json")
    return f if f and str(f.get("period")) == str(period) else f


def tri_sets(period: str) -> Optional[dict]:
    t = _json("tri_high_points.json") or {}
    recs = t.get("records") or []
    for r in recs:
        if str(r.get("period")) == str(period):
            return {
                "period": r.get("period"),
                "repeat_high": r.get("repeat_high") or [],
                "edge_high_left": r.get("edge_high_left") or [],
                "edge_high_right": r.get("edge_high_right") or [],
                "cold_high": r.get("cold_high") or [],
            }
    return {"period": period, "repeat_high": [], "edge_high_left": [],
            "edge_high_right": [], "cold_high": [], "missing": True}


def other_record(period: str) -> Optional[dict]:
    o = _json("other_numbers.json") or {}
    return (o.get("periods") or {}).get(str(period))


def fusion_ledger(limit: int = 30) -> List[dict]:
    p = POINTS_DIR / "fusion_picks.csv"
    if not p.is_file():
        return []
    try:
        with p.open(encoding="utf-8-sig", newline="") as f:
            rows = list(csv.DictReader(f))
    except Exception:
        return []
    rows = rows[-limit:]
    out = []
    for r in rows:
        out.append({
            "period": r.get("period"),
            "picks": (r.get("picks") or "").split(),
            "hits": int(r["hits"]) if str(r.get("hits", "")).strip().isdigit() else None,
            "source_hits": int(r["source_hits"]) if str(r.get("source_hits", "")).strip().isdigit() else None,
        })
    return out


# ────────────────────────────── 回测/研究摘要 ──────────────────────────────
def backtests() -> dict:
    ob = _json("other_numbers_backtest.json") or {}
    fb = _json("fusion_backtest.json") or {}
    sets = fb.get("sets") or {}
    pointset = (sets.get("pointset") or {}).get("variants", {})
    alldim = (sets.get("alldim") or {}).get("variants", {})
    return {
        "other_numbers": {
            "periods": ob.get("periods"),
            "first": ob.get("first"),
            "last": ob.get("last"),
            "metrics": ob.get("metrics") or {},
        },
        "fusion": {
            "weights": fb.get("weights") or {},
            "pointset": pointset,
            "alldim": alldim,
            "note": "pointset=有源表点位的期；alldim=全维度可用期；z 对照 5 球期望",
        },
    }


def pattern() -> dict:
    p = _json("pattern_research.json") or {}
    a = p.get("A_descriptive") or {}
    c = p.get("C_strategy") or {}
    d = p.get("D_number") or {}
    e = p.get("E_points_coupling") or {}
    b = p.get("B_serial") or {}
    return {
        "range": p.get("range") or {},
        "null_model": p.get("null_model") or {},
        "descriptive": a,
        "strategies": c,
        "numbers": d,
        "coupling": e,
        "serial": b,
        "verdict": "形态维度短程非随机、长程与独立同分布无差异；组合缩码只能期望保本，不能放大命中。",
    }


def overview(period: Optional[str] = None) -> dict:
    period = str(period) if period else target_period()
    if not period:
        return {"status": "error", "message": "无开奖历史（kl8_history_final.txt 为空）"}

    q = ensure_quality(period) or {}
    f = ensure_fusion(period) or {}
    o = other_record(period) or {}
    tri = tri_sets(period)
    bt = backtests()
    pt = pattern()

    dims = (o.get("dan_groups") or []) and {
        "dan_groups": o.get("dan_groups"),
        "dan_groups_yiyuan": o.get("dan_groups_yiyuan"),
        "dan_groups_sijing2": o.get("dan_groups_sijing2"),
        "dan_groups_sijing3": o.get("dan_groups_sijing3"),
        "kill_groups": o.get("kill_groups"),
        "kill_groups2": o.get("kill_groups2"),
        "dan_codes_20": o.get("dan_codes_20"),
        "dan_tails": o.get("dan_tails"),
    } or {}
    return {
        "status": "ok",
        "period": period,
        "latest_draw": latest_draw_period(),
        "quality": q,
        "fusion": {k: f.get(k) for k in ("period", "picks", "bench", "avoid", "weights", "detail", "note")},
        "tri_high": tri,
        "other": dims,
        "backtests": bt,
        "pattern": pt,
        "ledger": fusion_ledger(12),
        "report_hint": f"reports/forecast_report_{period}.md",
    }