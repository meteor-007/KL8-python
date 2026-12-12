# -*- coding: utf-8 -*-
"""
人工顺口溜 60 条口诀（原文规则）计算引擎
=========================================
规则来源：操盘手线下口诀截图，2026-07 人工整理成 60 条结构化规则
（storage/raw/顺口溜/顺口溜_rules.txt，一行一条：ID | 原文 | 类型 | 触发 | 输出 | 偏移 | 备注）。

与 jingle_engine 的 90 条精英规则的差别（大白话）：
- 90 条是数据挖掘产物：只认「两号齐出/单号带出」，全部 1 期偏移，权重用 OOF 命中率；
- 60 条是人工原文：含链式「A下B给C」、隔空/隔两空、对子或关系、重点加号、以及 2~3 期偏移，
  权重只能沿用规则类型给的置信度（0.65~0.85），没有 FDR 校正，也没有经过样本外筛选。

因此本模块只做「轨道三·人工口诀」展示，不并入主引擎加权推荐码，不参与投票。
"""
from __future__ import annotations

import os
import re
from typing import Any, Dict, List, Optional, Sequence, Set, Tuple

from utils.paths import get_project_root

_PROJ = get_project_root()

# 人工原文规则可选的落盘位置（优先仓库内镜像，其次老项目目录）
_RULE_CANDIDATES = [
    os.path.join(_PROJ, "storage", "raw", "顺口溜", "顺口溜_rules.txt"),
    os.path.join(os.path.dirname(_PROJ), "顺口溜", "顺口溜_rules.txt"),
    os.path.join(_PROJ, "rules_c", "顺口溜_rules.txt"),
]

# 两号齐出/三码带一的理论基线（与 jingle_engine 保持一致）
_BASE_PAIR = 20 / 80 * 19 / 79      # ≈ 0.0601
_BASE_TRIPLE = 20 / 80              # 0.25
_BASE_THREE = (20 * 19 * 18) / (80 * 79 * 78)   # 三个指定号同时开出 ≈ 0.01387

_TYPE_NAMES = {
    "coappear_give": "同开给",
    "coappear_next": "同开下",
    "coappear_give_or": "同开给二选一",
    "sit_give": "同开坐给",
    "chain": "链式下",
    "chain_or": "链式或",
    "pair_watch": "对子关注",
    "skip": "隔空下",
    "skip2": "隔两空",
    "skip2_chain": "隔两空链",
    "skip_chain": "隔空链",
    "down_give": "下给",
}


def get_default_human_rules_path() -> str:
    for p in _RULE_CANDIDATES:
        if os.path.exists(p):
            return p
    return _RULE_CANDIDATES[0]


def load_human_rules(path: Optional[str] = None) -> Tuple[List[Dict[str, Any]], str]:
    """解析人工原文规则文件，返回 (rules, path)。60 条，编号含历史缺口属正常。"""
    p = path or get_default_human_rules_path()
    rules: List[Dict[str, Any]] = []
    if not os.path.exists(p):
        return rules, p
    pat = re.compile(
        r"\[(R\d+)\]\s*(.+?)\s*\|\s*(\w+)\s*\|\s*([^|]+)\|\s*([^|]+)\|\s*(\d+)\s*\|\s*(.*)"
    )
    with open(p, "r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line or line.startswith("#"):
                continue
            m = pat.match(line)
            if not m:
                continue
            rid, raw, rtype, trig, out, offset, note = m.groups()
            rules.append({
                "rule_id": rid,
                "raw": raw.strip(),
                "rule_type": rtype,
                "triggers": [int(x) for x in re.findall(r"\d{1,2}", trig)],
                "outputs": [int(x) for x in re.findall(r"\d{1,2}", out)],
                "offset": int(offset),
                "note": note.strip(),
                "emphasis": ("重点" in raw or "重点" in note),
            })
    return rules, p


def _has_any_pair(nums: Set[int], required: Sequence[int]) -> bool:
    """对子关注：3 号式 (锚点+任一侧)，其余要求至少两个触发号同现。"""
    if len(required) == 3:
        anchor, a, b = required
        return anchor in nums and (a in nums or b in nums)
    return sum(1 for n in required if n in nums) >= 2


def _emphasis_targets(raw: str, note: str) -> Set[int]:
    return {int(m.group(1)) for m in re.finditer(r"重点\s*(\d{1,2})", f"{raw} {note}")}


def evaluate_rule(draws: Sequence[Tuple[int, str, List[int]]], idx: int,
                  rule: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """
    在 draws[idx] 为最新期的语境下判断规则是否触发。
    与老项目 rule_engine.evaluate_rule_at_index 语义保持一致：
    链式查上一期、隔空/隔两空按 offset 回看、隔空链看 idx-2。
    """
    cur = draws[idx]
    cur_nums = set(cur[2])
    prev_nums = set(draws[idx - 1][2]) if idx >= 1 else set()
    trig = rule["triggers"]
    outs = rule["outputs"]
    rtype, off = rule["rule_type"], rule["offset"]

    def _hit(pred: List[int], conf: float, matched: List[int], src_issue: int) -> Dict[str, Any]:
        return {"rule": rule, "predict": list(pred), "confidence": conf,
                "matched": list(matched), "trigger_period": src_issue}

    if rtype in ("coappear_give", "coappear_next", "coappear_give_or", "sit_give"):
        if not all(x in cur_nums for x in trig):
            return None
        pred = list(outs)
        if rtype == "sit_give" and trig:
            pred = [trig[0]] + [x for x in outs if x != trig[0]]
        conf = 0.85 if rtype == "coappear_give" else 0.75
        if rule["emphasis"]:
            conf = min(conf + 0.1, 0.95)
        return _hit(pred, conf, [x for x in trig if x in cur_nums], cur[0])

    if rtype == "chain":
        if len(trig) >= 2:
            a, b = trig[0], trig[1]
            if a in prev_nums and b in cur_nums:
                return _hit(outs, 0.80, [a, b], cur[0])
        elif len(trig) == 1 and trig[0] in cur_nums:
            return _hit(outs, 0.70, [trig[0]], cur[0])
        return None

    if rtype == "chain_or":
        if len(trig) >= 2:
            a = trig[0]
            if a not in prev_nums:
                return None
            for b in trig[1:]:
                if b in cur_nums:
                    return _hit(outs, 0.75, [a, b], cur[0])
        return None

    if rtype == "pair_watch":
        if not _has_any_pair(cur_nums, trig):
            return None
        pred = list(outs) if outs else [x for x in trig if x in cur_nums]
        return _hit(pred, 0.65, [x for x in trig if x in cur_nums], cur[0])

    if rtype == "skip":
        if not trig:
            return None
        src_idx = idx - (off - 1)
        if src_idx < 0 or src_idx >= len(draws):
            return None
        src_nums = set(draws[src_idx][2])
        ok = all(x in src_nums for x in trig) if len(trig) >= 2 else trig[0] in src_nums
        if not ok:
            return None
        return _hit(outs, 0.78, [x for x in trig if x in src_nums], draws[src_idx][0])

    if rtype in ("skip2", "skip2_chain"):
        src_idx = idx - (off - 1)
        if src_idx < 0 or src_idx >= len(draws):
            return None
        src_nums = set(draws[src_idx][2])
        need = trig[:2] if len(trig) >= 2 else trig
        if not all(x in src_nums for x in need):
            if rtype == "skip2_chain" and len(trig) >= 2:
                a, b = trig[0], trig[1]
                mid_idx = src_idx + 1
                if mid_idx < len(draws) and a in src_nums and b in set(draws[mid_idx][2]):
                    return _hit(outs, 0.76, [a, b], draws[mid_idx][0])
            return None
        return _hit(outs, 0.74, [x for x in trig if x in src_nums], draws[src_idx][0])

    if rtype == "skip_chain":
        if len(trig) < 2 or idx - 2 < 0:
            return None
        a, b = trig[0], trig[1]
        if a in set(draws[idx - 2][2]) and b in cur_nums:
            return _hit(outs, 0.77, [a, b], cur[0])
        return None

    return None


def _num_base(pred: Sequence[int]) -> float:
    if len(pred) == 1:
        return _BASE_TRIPLE
    if len(pred) == 2:
        return _BASE_PAIR
    if len(pred) == 3:
        return _BASE_THREE
    return 0.0


def _backtest(draws: Sequence[Tuple[int, str, List[int]]], rules: List[Dict[str, Any]],
              start_period: int = 2024304) -> Dict[str, Any]:
    """纯样本外自检：触发期 i → 对照 i+1 实开，统计全中条数与按规则自身基线的期望。"""
    fires = hits = 0
    expected = 0.0
    for idx in range(len(draws) - 1):
        target_issue = draws[idx + 1][0]
        if target_issue < start_period:
            continue
        actual = set(draws[idx + 1][2])
        for r in rules:
            h = evaluate_rule(draws, idx, r)
            if not h:
                continue
            fires += 1
            expected += _num_base(h["predict"])
            if h["predict"] and all(n in actual for n in h["predict"]):
                hits += 1
    lift = (hits / expected) if expected > 0 else 0.0
    return {
        "start_period": start_period,
        "end_period": draws[-1][0] if draws else 0,
        "fires": fires,
        "hits": hits,
        "hit_rate": round(hits / fires, 4) if fires else 0.0,
        "expected": round(expected, 2),
        "lift": round(lift, 2),
    }


def _scan_fired(draws: Sequence[Tuple[int, str, List[int]]], idx: int,
                rules: List[Dict[str, Any]]) -> Tuple[List[Dict[str, Any]], List[Tuple[int, float]]]:
    """扫描 idx 期（作为触发期）的全部人工规则，返回 (触发明细, 加权排序码)。"""
    fired: List[Dict[str, Any]] = []
    scores: Dict[int, float] = {}

    for r in rules:
        h = evaluate_rule(draws, idx, r)
        if not h:
            continue
        emp = _emphasis_targets(r["raw"], r["note"])
        pred = h["predict"]
        for num in pred:
            w = h["confidence"]
            if (emp and num in emp) or (not emp and r["emphasis"]):
                w *= 1.15
            scores[num] = scores.get(num, 0.0) + w
        fired.append({
            "rule_id": r["rule_id"],
            "raw": r["raw"],
            "rule_type": r["rule_type"],
            "type_name": _TYPE_NAMES.get(r["rule_type"], r["rule_type"]),
            "trigger": r["triggers"],
            "matched": h["matched"],
            "predict": pred,
            "offset": r["offset"],
            "confidence": round(h["confidence"], 2),
            "trigger_period": h["trigger_period"],
            "note": r["note"],
        })

    fired.sort(key=lambda d: (-d["confidence"], d["rule_id"]))
    ranked = sorted(scores.items(), key=lambda kv: (-kv[1], kv[0]))
    return fired, ranked


def predict_human(draws: Sequence[Tuple[int, str, List[int]]],
                  rules: Optional[List[Dict[str, Any]]] = None,
                  include_backtest: bool = True,
                  include_review: bool = False) -> Dict[str, Any]:
    """人工 60 条口诀当期推演。返回触发明细 + 加权码 + 纯文本自检指标。"""
    if rules is None:
        rules, _ = load_human_rules()
    if not draws or not rules:
        return {"status": "unavailable", "rule_count": len(rules or []),
                "fired_details": [], "recommended_numbers": [], "top3": [], "scores": {}}

    idx = len(draws) - 1
    latest_issue = draws[idx][0]
    fired, ranked = _scan_fired(draws, idx, rules)
    result = {
        "status": "ok",
        "rule_count": len(rules),
        "latest_issue": str(latest_issue),
        "target_issue": str(latest_issue + 1),
        "fired_count": len(fired),
        "fired_details": fired,
        "recommended_numbers": [n for n, _ in ranked],
        "top3": [n for n, _ in ranked[:3]],
        "scores": {str(n): round(w, 4) for n, w in ranked},
        "note": "人工原文口诀仅 observation 展示，权重取自规则类型置信度，未经 FDR 校正，不并入引擎主推码",
    }
    if include_backtest:
        try:
            result["backtest"] = _backtest(draws, rules)
        except Exception:
            result["backtest"] = {}
    if include_review:
        try:
            rv = review_human(draws, rules, n=30)
            result["review"] = {"metrics": rv.get("metrics", {}), "pairs": rv.get("pairs", [])}
        except Exception:
            result["review"] = {}
    return result


def review_human(draws: Sequence[Tuple[int, str, List[int]]],
                 rules: Optional[List[Dict[str, Any]]] = None,
                 n: int = 30) -> Dict[str, Any]:
    """近 n 期人工口诀对账复盘（无未来函数：第 t-1 期触发 → 对照第 t 期实开）。

    返回逐期流水（推荐码/实开/命中码/命中个数/理论基线/规则级命中）与汇总指标。
    """
    if rules is None:
        rules, _ = load_human_rules()
    if len(draws) < 2 or not rules:
        return {"status": "error", "message": "历史期数或人工规则库不足",
                "pairs": [], "metrics": {}}

    # 延迟导入：jingle_engine 在函数内反向导入本模块，顶层导入会成环
    from .jingle_engine import at_least_one_baseline

    start = max(1, len(draws) - n)
    pairs: List[Dict[str, Any]] = []
    for idx in range(start, len(draws)):
        fired, ranked = _scan_fired(draws, idx - 1, rules)
        if not fired:
            continue
        trigger, target = draws[idx - 1], draws[idx]
        actual = sorted(target[2])
        actual_set = set(actual)
        rec_unique = [num for num, _ in ranked]
        hit_numbers = [x for x in rec_unique if x in actual_set]
        hit_rules = [
            {"rule_id": f["rule_id"], "type_name": f["type_name"], "raw": f["raw"],
             "predict": f["predict"],
             "hit": bool(f["predict"]) and all(x in actual_set for x in f["predict"])}
            for f in fired
        ]
        k = len(rec_unique)
        pairs.append({
            "trigger_issue": trigger[0],
            "target_issue": target[0],
            "trigger_date": trigger[1],
            "target_date": target[1],
            "fired_count": len(fired),
            "recommended": rec_unique,
            "actual_numbers": actual,
            "hit_numbers": hit_numbers,
            "hit_count": len(hit_numbers),
            "at_least_one": bool(hit_numbers),
            "baseline_prob": round(at_least_one_baseline(k), 4) if k else 0.0,
            "hit_rules": hit_rules,
        })

    if not pairs:
        return {"status": "warning", "message": f"近 {n} 期人工口诀无触发记录",
                "pairs": [], "metrics": {}}

    periods = len(pairs)
    fired_total = sum(p["fired_count"] for p in pairs)
    at_one = sum(1 for p in pairs if p["at_least_one"])
    hits_total = sum(p["hit_count"] for p in pairs)
    rec_total = sum(len(p["recommended"]) for p in pairs)
    avg_base = sum(p["baseline_prob"] for p in pairs) / periods
    at_rate = at_one / periods

    rule_fires = sum(len(p["hit_rules"]) for p in pairs)
    rule_hits = sum(1 for p in pairs for d in p["hit_rules"] if d["hit"])
    rule_expected = sum(_num_base(d["predict"]) for p in pairs for d in p["hit_rules"])

    type_stats: Dict[str, Dict[str, Any]] = {}
    for p in pairs:
        for d in p["hit_rules"]:
            st = type_stats.setdefault(d["type_name"], {"fires": 0, "hits": 0})
            st["fires"] += 1
            st["hits"] += 1 if d["hit"] else 0
    for st in type_stats.values():
        st["rate"] = round(st["hits"] / st["fires"], 4) if st["fires"] else 0.0

    return {
        "status": "ok",
        "rule_count": len(rules),
        "pairs": pairs,
        "metrics": {
            "review_periods": n,
            "valid_trigger_periods": periods,
            "total_rules_fired": fired_total,
            "avg_rec_per_period": round(rec_total / periods, 2),
            "avg_hit_per_period": round(hits_total / periods, 2),
            "at_least_one_hits": at_one,
            "at_least_one_rate": round(at_rate, 4),
            "baseline_rate": round(avg_base, 4),
            "overall_lift": round(at_rate / avg_base, 2) if avg_base > 0 else 0.0,
            "rule_hits": rule_hits,
            "rule_fires": rule_fires,
            "rule_full_hit_rate": round(rule_hits / rule_fires, 4) if rule_fires else 0.0,
            "rule_expected": round(rule_expected, 2),
            "rule_lift": round(rule_hits / rule_expected, 2) if rule_expected > 0 else 0.0,
            "type_stats": type_stats,
        },
        "note": "人工原文口诀未经 FDR 校正与样本外筛选，仅 observation 展示，不并入主推码、不参与融合投票",
    }