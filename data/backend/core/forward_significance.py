# -*- coding: utf-8 -*-
"""
forward_significance.py — 前瞻账滚动显著性 (半衰期加权 + BH-FDR 门控)
=====================================================================
用户 2026-12-15 拍板 (B/D 项):

- 按 **近 30 期前瞻账命中率** 做 rolling **半衰期权重**（越近越重）；
- 融合只采信 **BH-FDR q < 0.10** 的模块（未过门者权重固定 1.0，不做加码）；
- 输出「前瞻账显著性看板」——每模块自动挂 通过 / 未通过 / 样本不足，
  隔离档（Lift 明显低于 1 且期数足够）单列，供报告与人工决策使用。

口径
----
- 数据源: storage/cache/paper_trading_modules.jsonl (C5 模块前瞻账, 只追加)
- 基线: 单码随机命中 20/80 = 0.25
- 半衰期权重: w = 0.5 ** (age / half_life), age = 距窗口最新期的期数
- p 值: 单侧二项正态近似 + 连续性校正 (H0: rate <= 0.25)
- BH-FDR: 跨在册模块统一校正, alpha 默认 0.10 (用户指定 q<0.1)
- 加权命中率用加权 hits/trials; p 值用**未加权**整数计数, 避免权重虚增样本量
"""
from __future__ import annotations

import json
import math
import os
import sys
from datetime import datetime
from typing import Any, Dict, List, Optional, Tuple

_BACKEND_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_PROJ_DIR = os.path.dirname(_BACKEND_DIR)
for _p in (_BACKEND_DIR, _PROJ_DIR):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from backend.core.multiple_testing import bh_fdr  # noqa: E402
from backend.utils.paths import get_cache_dir, get_outputs_dir, get_reports_dir  # noqa: E402

BASELINE = 0.25
WINDOW = 30
HALF_LIFE = 15.0
FDR_ALPHA = 0.10
MIN_PERIODS = 8            # 少于该期数不进 BH 检验族 (标样本不足)
ISOLATE_LIFT = 0.85        # Lift 低于此值且期数>=15 → 隔离档

LEDGER_NAME = "paper_trading_modules.jsonl"


def _load_ledger(proj_dir: Optional[str] = None) -> List[Dict[str, Any]]:
    cache = get_cache_dir() if proj_dir is None else os.path.join(proj_dir, "storage", "cache")
    path = os.path.join(cache, LEDGER_NAME)
    rows: List[Dict[str, Any]] = []
    if not os.path.exists(path):
        return rows
    with open(path, "r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            try:
                row = json.loads(line)
            except Exception:
                continue
            # 只用"已结算"行：actual is not None。已结算但 hits=0 的行 actual 是开奖号码列表，
            # 不能用真值判断（[:0] 空列表会把零命中期整期丢掉，虚高命中率）。
            if row.get("actual") is not None and row.get("picks"):
                rows.append(row)
    return rows


def _wilson_lo(phat: float, n: float, z: float = 1.96) -> float:
    if n <= 0:
        return 0.0
    z2 = z * z
    denom = 1.0 + z2 / n
    center = phat + z2 / (2 * n)
    margin = z * math.sqrt(max(phat * (1 - phat) / n + z2 / (4 * n * n), 0.0))
    return max(0.0, (center - margin) / denom)


def _one_sided_p(phat: float, p0: float, n: int) -> float:
    """单侧二项正态近似 + 连续性校正: P(X>=k | p0, n)。"""
    if n <= 0:
        return 1.0
    z = (phat - p0 - 0.5 / n) / math.sqrt(max(p0 * (1 - p0) / n, 1e-12))
    return float(0.5 * (1.0 - math.erf(z / math.sqrt(2.0))))


def _retired_ids() -> set:
    """退役模块不进检验族 —— 与收割器同一地板。

    历史账里仍留有 retired 模块的行 (2026-12-16 前 consensus_engine 绕过栅栏照记)，
    把它们算进 BH-FDR 会平白多算试验、稀释真信号的 q 值，看板也会把退役票
    当成"当期现役推荐"排在最前面。读取侧再做一次过滤，防历史脏账回流。
    """
    try:
        from backend.core.module_gate import ModuleGate
        return set(ModuleGate().retired_ids())
    except Exception:
        return set()


def compute_module_stats(
    rows: Optional[List[Dict[str, Any]]] = None,
    window: int = WINDOW,
    half_life: float = HALF_LIFE,
    alpha: float = FDR_ALPHA,
    min_periods: int = MIN_PERIODS,
) -> Dict[str, Any]:
    """按近 window 期前瞻账计算每模块半衰期加权命中率与 BH-FDR 判决。"""
    rows = _load_ledger() if rows is None else rows
    settled = [r for r in rows if r.get("actual") is not None]
    periods = sorted({str(r.get("period")) for r in settled
                      if str(r.get("period", "")).isdigit()}, key=lambda p: int(p))
    if not periods:
        return {"modules": {}, "family_size": 0, "passed_count": 0,
                "window": window, "half_life": half_life, "alpha": alpha,
                "generated_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S")}
    win_periods = periods[-window:]
    age_of = {p: (len(win_periods) - 1 - i) for i, p in enumerate(win_periods)}

    modules: Dict[str, Dict[str, Any]] = {}
    retired = _retired_ids()
    for r in settled:
        p = str(r.get("period"))
        if p not in age_of:
            continue
        mid = str(r.get("module") or "unknown")
        if mid in retired:
            continue
        picks = r.get("picks") or []
        actual = set(int(x) for x in (r.get("actual") or []))
        if not picks:
            continue
        hits = len(set(int(x) for x in picks) & actual)
        w = 0.5 ** (age_of[p] / float(half_life))
        slot = modules.setdefault(mid, {"w_hits": 0.0, "w_trials": 0.0,
                                        "hits": 0, "trials": 0, "n_periods": 0})
        slot["w_hits"] += w * hits
        slot["w_trials"] += w * len(picks)
        slot["hits"] += hits
        slot["trials"] += len(picks)
        slot["n_periods"] += 1

    # 先算每模块原始统计
    for mid, s in modules.items():
        s["weighted_rate"] = (s["w_hits"] / s["w_trials"]) if s["w_trials"] else 0.0
        s["window_rate"] = (s["hits"] / s["trials"]) if s["trials"] else 0.0
        s["lift"] = s["weighted_rate"] / BASELINE if s["w_trials"] else 0.0
        s["lift_ci_lo"] = _wilson_lo(s["weighted_rate"], s["w_trials"]) / BASELINE \
            if s["w_trials"] else 0.0
        s["p_value"] = _one_sided_p(s["window_rate"], BASELINE, s["trials"])
        s["insufficient"] = s["n_periods"] < min_periods

    # BH-FDR: 仅样本足够的模块进入检验族 (样本不足者不虚增 m)
    family = [mid for mid, s in modules.items() if not s["insufficient"]]
    q_map: Dict[str, float] = {}
    if family:
        _sig, qs = bh_fdr([modules[mid]["p_value"] for mid in family], alpha=alpha)
        q_map = {mid: float(q) for mid, q in zip(family, qs)}
    for mid, s in modules.items():
        q = q_map.get(mid)
        s["bh_q"] = q
        s["passed"] = bool(q is not None and q <= alpha and s["lift"] > 1.0)
        if s["passed"]:
            s["weight"] = min(2.0, max(1.0, round(s["lift"], 4)))
            s["action"] = "主推"
        elif s["insufficient"]:
            s["weight"] = 1.0
            s["action"] = "样本不足"
        elif s["lift"] < ISOLATE_LIFT and s["n_periods"] >= 15:
            s["weight"] = 1.0
            s["action"] = "隔离"
        else:
            s["weight"] = 1.0
            s["action"] = "观察"
        # 名称 (可选, 缺省用 id)
        s.setdefault("name", mid)

    ordered = dict(sorted(modules.items(), key=lambda kv: (-kv[1]["lift"], kv[0])))
    return {
        "generated_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "window": window,
        "half_life": half_life,
        "alpha": alpha,
        "baseline": BASELINE,
        "family_size": len(family),
        "passed_count": sum(1 for s in ordered.values() if s["passed"]),
        "modules": ordered,
    }


def significance_dir() -> str:
    path = os.path.join(get_outputs_dir(), "significance")
    os.makedirs(path, exist_ok=True)
    return path


def artifact_path(target: str) -> str:
    return os.path.join(significance_dir(), f"module_significance_{target}.json")


def write_artifacts(target: str, stats: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """写 JSON 产物 + 显著性看板 Markdown。"""
    stats = compute_module_stats() if stats is None else stats
    stats = dict(stats)
    stats["target"] = str(target)
    path = artifact_path(target)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(stats, f, ensure_ascii=False, indent=2)

    md = dashboard_markdown(stats)
    md_path = os.path.join(get_reports_dir(), f"significance_dashboard_{target}.md")
    with open(md_path, "w", encoding="utf-8") as f:
        f.write(md)
    return {"json": path, "markdown": md_path, "stats": stats}


def load_significance(target: Optional[str] = None) -> Dict[str, Any]:
    """读已落盘产物; 缺失或目标期不符时现算并落盘。"""
    if target:
        path = artifact_path(str(target))
        if os.path.exists(path):
            try:
                with open(path, "r", encoding="utf-8") as f:
                    data = json.load(f)
                if data.get("modules"):
                    return data
            except Exception:
                pass
        return write_artifacts(str(target))["stats"]
    return compute_module_stats()


def weight_map(stats: Dict[str, Any]) -> Dict[str, float]:
    return {mid: float(s.get("weight", 1.0)) for mid, s in (stats.get("modules") or {}).items()}


def dashboard_markdown(stats: Dict[str, Any]) -> str:
    mods = stats.get("modules") or {}
    target = stats.get("target", "")
    lines = [
        f"# 前瞻账显著性看板 · 第 {target} 期",
        "",
        f"- 生成时间：{stats.get('generated_at', '—')}",
        f"- 窗口：近 {stats.get('window', WINDOW)} 期 · 半衰期 {stats.get('half_life', HALF_LIFE)} 期"
        f" · BH-FDR α={stats.get('alpha', FDR_ALPHA)}",
        f"- 检验族：{stats.get('family_size', 0)} 个模块 · 通过门控：{stats.get('passed_count', 0)} 个"
        f"（未过门者融合权重固定 1.0）",
        "",
        "| 模块 | 期数 | 试验数 | 加权命中率 | Lift | 95%CI下界 | p | BH-q | 判决 | 权重 |",
        "| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |",
    ]
    for mid, s in mods.items():
        q = s.get("bh_q")
        q_txt = "—" if q is None else f"{q:.3f}"
        verdict = {"主推": "✅ 通过", "观察": "⚠️ 观察",
                   "隔离": "⛔ 隔离", "样本不足": "… 样本不足"}.get(s.get("action"), s.get("action", "—"))
        lines.append(
            f"| {s.get('name', mid)} | {s.get('n_periods', 0)} | {s.get('trials', 0)} | "
            f"{s.get('weighted_rate', 0):.1%} | {s.get('lift', 0):.2f} | "
            f"{s.get('lift_ci_lo', 0):.2f} | {s.get('p_value', 1):.3f} | {q_txt} | {verdict} | "
            f"{s.get('weight', 1.0):.2f} |"
        )
    if not mods:
        lines.append("| —（前瞻账尚无可用记录） | — | — | — | — | — | — | — | — | — |")
    lines += [
        "",
        "> 口径：基线 25%；半衰期权重 w=0.5^(age/15)；p 值为未加权单侧二项检验；"
        "BH-q 为跨在册模块多重检验校正。仅「通过」模块在融合中按 Lift 加权，"
        "其余权重固定 1.0，避免假阳性放大。",
        "",
    ]
    return "\n".join(lines)


if __name__ == "__main__":
    _target = sys.argv[1] if len(sys.argv) > 1 else "latest"
    out = write_artifacts(_target)
    print(f"JSON: {out['json']}")
    print(f"MD:   {out['markdown']}")
