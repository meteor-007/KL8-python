# -*- coding: utf-8 -*-
"""全系统汇总池 / 30码大底 / 缺口 / 速发 / 选1-10 / 概率预算 —— 研报切片读服务。

纯读 `storage/reports/全模块预测明细_<期号>.md`（标准全模块研报），不产号码、
不参与投票、不写任何产物。所有解析失败一律兜底返回原始切片，绝不 500。
"""
from __future__ import annotations

import json
import os
import re
from datetime import datetime
from typing import Any, Dict, List, Optional

from backend.utils.paths import get_reports_dir, get_storage_dir

_NUM_RE = re.compile(r"\d{1,2}")
_TABLE_SEP_RE = re.compile(r"^:?-{2,}:?$")


# ────────────────────────── 基础 IO ──────────────────────────
def _report_dir() -> str:
    return get_reports_dir()


def list_periods() -> List[str]:
    """全部「全模块预测明细_」期号，降序。"""
    d = _report_dir()
    if not os.path.isdir(d):
        return []
    periods: List[str] = []
    for fn in os.listdir(d):
        m = re.fullmatch(r"全模块预测明细_(\d{6,8})\.md", fn)
        if m:
            periods.append(m.group(1))
    return sorted(set(periods), reverse=True)


def _path_of(period: str) -> str:
    return os.path.join(_report_dir(), f"全模块预测明细_{period}.md")


def _read_report(period: str) -> str:
    with open(_path_of(period), "r", encoding="utf-8", errors="replace") as f:
        return f.read()


# ────────────────────────── 切片工具 ──────────────────────────
def _find(lines: List[str], pred, start: int = 0) -> int:
    for i in range(start, len(lines)):
        if pred(lines[i]):
            return i
    return -1


def _slice(lines: List[str], start_pred, end_pred=None) -> str:
    i = _find(lines, start_pred)
    if i < 0:
        return ""
    j = len(lines)
    if end_pred is not None:
        k = _find(lines, end_pred, i + 1)
        if k > 0:
            j = k
    return "\n".join(lines[i:j]).strip()


def _nums(text: str) -> List[int]:
    return [int(x) for x in _NUM_RE.findall(text or "")]


def _value_of(line: str) -> str:
    """【标签】 : 值  ->  值"""
    parts = re.split(r"[:：]", line, maxsplit=1)
    return parts[1].strip() if len(parts) > 1 else ""


# ────────────────────────── 结构化解析 ──────────────────────────
def _parse_vote_pool(summary: str) -> List[Dict[str, int]]:
    """解析【票王/票池 (N票及以上)】:  08 (6票) ｜ 01 (4票)"""
    for line in summary.splitlines():
        if line.lstrip().startswith("【") and "票及以上" in line:
            out: List[Dict[str, int]] = []
            for m in re.finditer(r"(\d{1,2})\s*[（(]\s*(\d+)\s*票\s*[）)]", _value_of(line)):
                out.append({"num": int(m.group(1)), "votes": int(m.group(2))})
            if out:
                return out
    return []


def _parse_summary_lanes(summary: str) -> Dict[str, List[int]]:
    """解析【xx】: 号码 型字段（除票池/共识/最优/精选/十全/30码外都算 lane）。"""
    fields: Dict[str, List[int]] = {}
    skip_prefix = ("票王", "票池", "多模块共识梯队", "最优", "精选", "十全", "30码", "快乐8")
    for line in summary.splitlines():
        s = line.strip()
        if not s.startswith("【"):
            continue
        end = s.find("】")
        if end < 0:
            continue
        name = s[1:end].strip()
        if name.startswith(skip_prefix):
            continue
        nums = _nums(_value_of(s))
        if nums:
            fields[name] = nums
    return fields


def _parse_thirty_ball(thirty: str) -> Dict[str, Any]:
    method = ""
    m = re.search(r"成员算法[:：]\s*(.+?)\s*[)）]*】", thirty)
    if m:
        method = m.group(1).strip()
    picks: List[int] = []
    for line in thirty.splitlines():
        if ("30码大底全集" in line) or ("30码黄金大底" in line and "冲11" in line):
            picks = _nums(_value_of(line))
            if len(picks) >= 20:
                break
    return {"method": method or "未标注", "picks": picks}


def _parse_gap_lines(gaps: str) -> List[str]:
    out: List[str] = []
    for i, line in enumerate(gaps.splitlines()):
        s = line.strip()
        if not s or s == "---" or s.startswith("## "):
            continue
        out.append(s)
    return out


def _parse_probability_table(prob: str) -> List[Dict[str, str]]:
    rows: List[Dict[str, str]] = []
    for line in prob.splitlines():
        s = line.strip()
        if not s.startswith("|"):
            continue
        cells = [c.strip() for c in s.strip("|").split("|")]
        if len(cells) < 3:
            continue
        if all(_TABLE_SEP_RE.match(c) for c in cells if c):
            continue
        if cells[0] in ("玩法", ""):
            continue
        rows.append({"play": cells[0], "expect": cells[1], "hit_all": cells[2]})
    return rows


def _parse_battle(battle: str) -> Dict[str, Any]:
    """选1-10：优先取「📋 一键复制文本块」代码块，其次取 精选阵容 行。"""
    lines = battle.splitlines()
    copy_lines: List[str] = []
    i = _find(lines, lambda l: "选1至选10 操盘速查一键复制文本块" in l)
    if i >= 0:
        j = i + 1
        while j < len(lines) and not lines[j].strip().startswith("```"):
            j += 1
        if j < len(lines):
            j += 1  # 跳过开始围栏
            k = j
            while k < len(lines) and not lines[k].strip().startswith("```"):
                if lines[k].strip():
                    copy_lines.append(lines[k].strip())
                k += 1
    if not copy_lines:
        for line in lines:
            s = line.strip()
            if "精选阵容" in s and "**" in s:
                copy_lines.append(s)
    tiers = []
    for line in copy_lines:
        m = re.match(r"[•·\-]?\s*选\s*(\d{1,2})\s*[:：]\s*(.+)$", line)
        if m:
            tiers.append({"name": f"选{m.group(1)}", "raw": line})
    return {"copy_text": "\n".join(copy_lines), "tiers": tiers}


# ────────────────────────── 主入口 ──────────────────────────
def load_system_pool(period: Optional[str] = None) -> Dict[str, Any]:
    """读取指定期（缺省最新）全模块研报并结构化：票池/共识/30码/缺口/速发/选1-10。"""
    periods = list_periods()
    if not periods:
        return {"period": period or "", "error": "未找到全模块预测明细产物", "sections_md": {}}

    p = str(period).strip() if period else periods[0]
    if p not in periods:
        return {"period": p, "error": f"未找到 全模块预测明细_{p}.md", "sections_md": {}}

    try:
        md = _read_report(p)
    except Exception as e:  # pragma: no cover - IO 级兜底
        return {"period": p, "error": f"读取失败: {e}", "sections_md": {}}

    try:
        updated_at = datetime.fromtimestamp(os.path.getmtime(_path_of(p))).isoformat(timespec="seconds")
    except OSError:
        updated_at = ""

    lines = md.splitlines()
    sections = {
        "probability": _slice(lines, lambda l: l.startswith("## ⚠️ 概率事实"),
                              lambda l: l.startswith("## ")),
        "budget": _slice(lines, lambda l: l.startswith("## 💰 预算与期望回报"),
                         lambda l: l.startswith("## ")),
        "summary": _slice(lines, lambda l: l.startswith("## 四、"),
                          lambda l: l.startswith("## ")),
        "thirty_ball": _slice(lines, lambda l: "30 码黄金实战大底" in l or "30码黄金实战大底" in l,
                              lambda l: l.startswith("## ")),
        "gaps": _slice(lines, lambda l: l.startswith("## 五、"),
                       lambda l: l.startswith("## ")),
        "quick": _slice(lines, lambda l: l.startswith("## 附录："), None),
        "battle": _slice(lines, lambda l: l.startswith("## 🏆 七、"),
                         lambda l: l.startswith("## ")),
        "review": _slice(lines, lambda l: l.startswith("## 八、"), None),
    }

    try:
        summary = sections["summary"]
        result: Dict[str, Any] = {
            "period": p,
            "source_file": f"全模块预测明细_{p}.md",
            "updated_at": updated_at,
            "vote_pool": _parse_vote_pool(summary),
            "consensus": _nums(_value_of(next(
                (ln for ln in summary.splitlines() if "多模块共识梯队" in ln), ""))),
            "best3": _nums(_value_of(next(
                (ln for ln in summary.splitlines() if ln.strip().startswith("【最优")), ""))),
            "top5": _nums(_value_of(next(
                (ln for ln in summary.splitlines() if ln.strip().startswith("【精选")), ""))),
            "defense10": _nums(_value_of(next(
                (ln for ln in summary.splitlines() if ln.strip().startswith("【十全")), ""))),
            "lanes": [{"name": k, "nums": v} for k, v in _parse_summary_lanes(summary).items()],
            "thirty_ball": _parse_thirty_ball(sections["thirty_ball"]),
            "gap_lines": _parse_gap_lines(sections["gaps"]),
            "quick_text": sections["quick"],
            "battle_rank": _parse_battle(sections["battle"]),
            "probability_table": _parse_probability_table(sections["probability"]),
            "sections_md": sections,
        }
        if not result["thirty_ball"]["picks"]:
            # 兜底：从汇总框的【30码黄金大底】行取
            for ln in summary.splitlines():
                if "30码黄金大底" in ln:
                    result["thirty_ball"]["picks"] = _nums(_value_of(ln))
                    break
        return result
    except Exception as e:
        return {"period": p, "error": f"解析失败: {e}", "sections_md": sections}


def load_raw(period: Optional[str] = None) -> Dict[str, Any]:
    """整份研报原文。"""
    periods = list_periods()
    p = str(period).strip() if period else (periods[0] if periods else "")
    if not p:
        return {"period": "", "content": "", "error": "未找到全模块预测明细产物"}
    try:
        return {"period": p, "content": _read_report(p)}
    except Exception as e:
        return {"period": p, "content": "", "error": f"读取失败: {e}"}


def load_multi_resonance() -> Dict[str, Any]:
    """多维共振专家表决产物（storage/stats/multi_resonance_consensus.json）。"""
    path = os.path.join(get_storage_dir(), "stats", "multi_resonance_consensus.json")
    try:
        with open(path, "r", encoding="utf-8") as f:
            raw = json.load(f)
        st = raw.get("summary_takeaways") or {}
        top5 = [int(x) for x in (st.get("golden_core_5") or [])][:5]
        if not top5:
            top5 = [int(d["number"]) for d in (raw.get("golden_core_details") or [])
                    if isinstance(d, dict) and "number" in d][:5]
        return {
            "ok": True,
            "period": str(raw.get("target_period") or raw.get("based_on_period") or ""),
            "top5": top5,
            "updated_at": datetime.fromtimestamp(os.path.getmtime(path)).isoformat(timespec="seconds"),
            "raw": raw,
        }
    except Exception as e:
        return {"ok": False, "error": f"{type(e).__name__}: {e}"}