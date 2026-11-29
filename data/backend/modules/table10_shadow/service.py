# -*- coding: utf-8 -*-
"""
表10「同数值」影子观察服务 (Shadow Observation Engine)

双轨协同：
1. 读取本地台账 `storage/表10_前三排行_识别台账.xlsx`，并与实时开奖历史自动对账；
2. 基于 `kl8_history_final.txt` 与 `daily_points.txt` 自动计算双口径「同数值(并列)」与样本外回测：
   - 口径 A（图表10·总次数 Hits）：对应 App《表10.前三排行》，按历史总命中次数在各遗漏层排前三；
   - 口径 B（图表3·当前遗漏层命中次数）：对应 309~317 Excel 复盘图，按号码在当前 OUT 遗漏值上的历史命中次数排前三；
   严守“只记账不投票”原则：不参与主系统任何打分或投票，仅追踪胜率与转正进度。
"""
from __future__ import annotations

import os
import re
from collections import Counter, defaultdict
from typing import Any, Dict, List, Optional, Set, Tuple

import openpyxl

from backend.utils.paths import data_path


LEDGER_REL_PATH = os.path.join("storage", "表10_前三排行_识别台账.xlsx")
HISTORY_REL_PATH = os.path.join("storage", "raw", "kl8_history_final.txt")
POINTS_REL_PATH = os.path.join("storage", "raw", "daily_points.txt")
GRADUATION_MIN_CLEAN_PERIODS = 15
GRADUATION_MIN_LIFT = 1.12
BASELINE_PROB = 0.25


def _normalize_period(p: int, latest_year: int) -> int:
    """将 3 位短期号（如 318）映射为 7 位完整期号（如 2026318）。"""
    return (latest_year * 1000 + p) if p < 10000 else p


def _load_chronological_draws(history_path: Optional[str] = None) -> List[Tuple[int, Set[int]]]:
    """按期号升序加载开奖历史 [(full_issue, set_of_20_nums), ...]。"""
    path = history_path or data_path(HISTORY_REL_PATH)
    draws: List[Tuple[int, Set[int]]] = []
    if not os.path.exists(path):
        return draws
    with open(path, "r", encoding="utf-8", errors="ignore") as f:
        for line in f:
            m = re.search(r"period:(\d+),numbers:([\d-]+)", line)
            if m:
                issue = int(m.group(1))
                nums = {int(x) for x in m.group(2).split("-") if x.isdigit() and 1 <= int(x) <= 80}
            else:
                parts = line.strip().replace(",", " ").split()
                if len(parts) < 22 or not parts[0].isdigit():
                    continue
                issue = int(parts[0])
                nums = {int(x) for x in parts[2:22] if x.isdigit() and 1 <= int(x) <= 80}
            if len(nums) == 20:
                draws.append((issue, nums))
    draws.sort(key=lambda x: x[0])
    return draws


def _load_draws_map(history_path: Optional[str] = None) -> Dict[int, Set[int]]:
    """从 kl8_history_final.txt 加载 {期号: 开奖20码集合}（同时兼容 7 位与当年 3 位短期号）。"""
    chron = _load_chronological_draws(history_path)
    draws: Dict[int, Set[int]] = {issue: nums for issue, nums in chron}
    if draws:
        latest_year = max(draws.keys()) // 1000
        for issue in list(draws.keys()):
            if issue // 1000 == latest_year:
                draws[issue % 1000] = draws[issue]
    return draws


def _load_daily_points_map(points_path: Optional[str] = None) -> Dict[int, Set[int]]:
    """加载 daily_points.txt 中的 {期号: 点位集合}。"""
    path = points_path or data_path(POINTS_REL_PATH)
    pts_map: Dict[int, Set[int]] = {}
    if not os.path.exists(path):
        return pts_map
    with open(path, "r", encoding="utf-8", errors="ignore") as f:
        for line in f:
            m_p = re.search(r"period:(\d+)", line)
            m_pts = re.search(r"points:([\d\s]+)", line)
            if m_p and m_pts:
                issue = int(m_p.group(1))
                pts = {int(x) for x in m_pts.group(1).split() if x.isdigit() and 1 <= int(x) <= 80}
                pts_map[issue] = pts
                pts_map[issue % 1000] = pts
    return pts_map


def _rank_layer_metric(
    items: List[Tuple[int, int]],
) -> Dict[str, Any]:
    """给定某遗漏层 [(num, metric_val), ...]，提取最大值前三、最小值前三及同数值(并列)集合。"""
    cnt = Counter(v for _, v in items)
    desc = sorted(items, key=lambda x: (-x[1], x[0]))
    asc = sorted(items, key=lambda x: (x[1], x[0]))
    top3_max_vals = sorted({v for _, v in desc}, reverse=True)[:3]
    top3_min_vals = sorted({v for _, v in asc})[:3]

    max_picks = [
        {"num": n, "val": v, "is_tie": cnt[v] > 1}
        for n, v in desc
        if v in top3_max_vals
    ]
    min_picks = [
        {"num": n, "val": v, "is_tie": cnt[v] > 1}
        for n, v in asc
        if v in top3_min_vals
    ]
    tie_nums = {p["num"] for p in max_picks + min_picks if p["is_tie"]}
    return {
        "max": max_picks,
        "min": min_picks,
        "tie_nums": tie_nums,
        "max_nums": {p["num"] for p in max_picks},
        "min_nums": {p["num"] for p in min_picks},
    }


def _build_snapshot_from_state(
    cur_om: Dict[int, int],
    h_om: Dict[int, Dict[int, int]],
    total_hits: Counter,
    draw_set: Optional[Set[int]] = None,
    pts_set: Optional[Set[int]] = None,
) -> Dict[str, Any]:
    """基于任意历史时点的遗漏与命中累计状态，计算图表3与图表10的完整榜单与同数值信号。"""
    by_om: Dict[int, List[int]] = defaultdict(list)
    for n in range(1, 81):
        by_om[cur_om[n]].append(n)

    def _build_mode(metric_fn) -> Dict[str, Any]:
        rf_set: Set[int] = set()
        max_set: Set[int] = set()
        min_set: Set[int] = set()
        all_set: Set[int] = set()
        matrix: List[Dict[str, Any]] = []

        for ov in sorted(by_om.keys()):
            nums = by_om[ov]
            ranked = _rank_layer_metric([(n, metric_fn(n, ov)) for n in nums])
            rf_set |= ranked["tie_nums"]
            max_set |= ranked["max_nums"]
            min_set |= ranked["min_nums"]
            all_set |= ranked["max_nums"] | ranked["min_nums"]

            for side in ("max", "min"):
                for item in ranked[side]:
                    n = item["num"]
                    item["is_hit"] = (n in draw_set) if draw_set else None
                    item["is_point"] = (n in pts_set) if pts_set else False

            matrix.append({
                "out_val": ov,
                "layer_size": len(nums),
                "max": ranked["max"],
                "min": ranked["min"],
            })

        blk_set = all_set - rf_set
        cross_overlap = sorted(max_set & min_set)
        rf_sorted = sorted(rf_set)
        blk_sorted = sorted(blk_set)
        pt_matches = sorted(all_set & pts_set) if pts_set else []
        rf_point_resonance = sorted(rf_set & pts_set) if pts_set else []
        cross_point_resonance = sorted((max_set & min_set) & pts_set) if pts_set else []

        rf_hits = sorted(rf_set & draw_set) if draw_set else []
        blk_hits = sorted(blk_set & draw_set) if draw_set else []
        cross_hits = sorted((max_set & min_set) & draw_set) if draw_set else []

        rf_rate = round(len(rf_hits) / len(rf_sorted), 4) if (draw_set and rf_sorted) else None
        blk_rate = round(len(blk_hits) / len(blk_sorted), 4) if (draw_set and blk_sorted) else None

        return {
            "rf_numbers": rf_sorted,
            "rf_count": len(rf_sorted),
            "rf_hits": len(rf_hits) if draw_set else None,
            "rf_hit_numbers": rf_hits,
            "rf_hit_rate": rf_rate,
            "rf_lift": round(rf_rate / BASELINE_PROB, 2) if rf_rate is not None else None,
            "blk_count": len(blk_sorted),
            "blk_hits": len(blk_hits) if draw_set else None,
            "blk_hit_rate": blk_rate,
            "cross_overlap": cross_overlap,
            "cross_hits": len(cross_hits) if draw_set else None,
            "point_matches": pt_matches,
            "rf_point_resonance": rf_point_resonance,
            "cross_point_resonance": cross_point_resonance,
            "matrix": matrix,
        }

    return {
        "chart3": _build_mode(lambda n, ov: h_om[n][ov]),
        "chart10": _build_mode(lambda n, _ov: total_hits[n]),
    }


def compute_table10_for_period(
    target_period: int,
    history_path: Optional[str] = None,
    points_path: Optional[str] = None,
) -> Dict[str, Any]:
    """为指定目标期自动计算图表3（同层命中次数）与图表10（总命中次数）的榜单及同数值(并列)信号。"""
    chron = _load_chronological_draws(history_path)
    if not chron:
        return {"status": "empty", "period": target_period}

    latest_year = chron[-1][0] // 1000
    full_target = _normalize_period(target_period, latest_year)
    pts_map = _load_daily_points_map(points_path)
    pts_set = pts_map.get(full_target) or pts_map.get(target_period) or set()

    last_hit = {n: -1 for n in range(1, 81)}
    h_om: Dict[int, Dict[int, int]] = {n: defaultdict(int) for n in range(1, 81)}
    total_hits: Counter = Counter()

    pre_count = 0
    draw_set: Optional[Set[int]] = None
    for issue, ns in chron:
        if issue < full_target:
            for n in ns:
                om_val = pre_count - last_hit[n] - 1
                h_om[n][om_val] += 1
                last_hit[n] = pre_count
                total_hits[n] += 1
            pre_count += 1
        elif issue == full_target:
            draw_set = ns
            break

    cur_om = {n: pre_count - 1 - last_hit[n] for n in range(1, 81)}
    snap = _build_snapshot_from_state(cur_om, h_om, total_hits, draw_set=draw_set, pts_set=pts_set)
    return {
        "status": "success",
        "period": target_period,
        "full_period": full_target,
        "base_draws_count": pre_count,
        "is_drawn": draw_set is not None,
        "draw_numbers": sorted(draw_set) if draw_set else [],
        "daily_points": sorted(pts_set),
        "chart3": snap["chart3"],
        "chart10": snap["chart10"],
    }


def compute_oos_audit(
    windows: Tuple[int, ...] = (30, 60, 120),
    history_path: Optional[str] = None,
) -> Dict[str, Any]:
    """无未来函数地对最近 N 期开奖历史自动滚动回测图表3与图表10的同数值胜率。"""
    chron = _load_chronological_draws(history_path)
    if len(chron) < 60:
        return {"status": "insufficient", "windows": {}}

    max_w = max(windows)
    start_idx = max(1, len(chron) - max_w)
    last_hit = {n: -1 for n in range(1, 81)}
    h_om: Dict[int, Dict[int, int]] = {n: defaultdict(int) for n in range(1, 81)}
    total_hits: Counter = Counter()

    per_draw_stats: List[Dict[str, Any]] = []
    for t, (issue, ns) in enumerate(chron):
        if t >= start_idx:
            cur_om = {n: (t - 1) - last_hit[n] for n in range(1, 81)}
            snap = _build_snapshot_from_state(cur_om, h_om, total_hits, draw_set=ns)
            c3, c10 = snap["chart3"], snap["chart10"]
            per_draw_stats.append({
                "issue": issue,
                "c3_rf_tot": c3["rf_count"],
                "c3_rf_hit": c3["rf_hits"] or 0,
                "c3_blk_tot": c3["blk_count"],
                "c3_blk_hit": c3["blk_hits"] or 0,
                "c3_cross_tot": len(c3["cross_overlap"]),
                "c3_cross_hit": c3["cross_hits"] or 0,
                "c10_rf_tot": c10["rf_count"],
                "c10_rf_hit": c10["rf_hits"] or 0,
                "c10_blk_tot": c10["blk_count"],
                "c10_blk_hit": c10["blk_hits"] or 0,
            })

        for n in ns:
            om_val = t - last_hit[n] - 1
            h_om[n][om_val] += 1
            last_hit[n] = t
            total_hits[n] += 1

    out: Dict[str, Any] = {}
    for w in windows:
        sl = per_draw_stats[-w:]
        if not sl:
            continue

        def _agg(tot_k: str, hit_k: str) -> Dict[str, Any]:
            tot = sum(x[tot_k] for x in sl)
            hit = sum(x[hit_k] for x in sl)
            rate = round(hit / tot, 4) if tot else 0.0
            lift = round(rate / BASELINE_PROB, 3) if tot else 0.0
            return {"hits": hit, "total": tot, "hit_rate": rate, "lift": lift}

        out[str(w)] = {
            "periods": len(sl),
            "period_range": f"{sl[0]['issue']}..{sl[-1]['issue']}",
            "chart3_rf": _agg("c3_rf_tot", "c3_rf_hit"),
            "chart3_blk": _agg("c3_blk_tot", "c3_blk_hit"),
            "chart3_cross": _agg("c3_cross_tot", "c3_cross_hit"),
            "chart10_rf": _agg("c10_rf_tot", "c10_rf_hit"),
            "chart10_blk": _agg("c10_blk_tot", "c10_blk_hit"),
        }
    return {"status": "success", "windows": out}


def _load_ledger_rows(excel_path: Optional[str] = None) -> List[Dict[str, Any]]:
    """读取 `明细台账_结构化` 工作表的所有记录。"""
    path = excel_path or data_path(LEDGER_REL_PATH)
    if not os.path.exists(path):
        return []
    wb = openpyxl.load_workbook(path, data_only=True, read_only=True)
    if "明细台账_结构化" not in wb.sheetnames:
        wb.close()
        return []
    ws = wb["明细台账_结构化"]
    rows: List[Dict[str, Any]] = []
    for idx, row in enumerate(ws.iter_rows(values_only=True)):
        if idx == 0 or not row or row[0] is None:
            continue
        try:
            period = int(row[0])
            board_type = str(row[1] or "")
            out_val = int(row[2])
            slot_idx = int(row[3])
            num = int(row[4])
        except (TypeError, ValueError):
            continue
        raw_text = str(row[5] or num)
        has_star = str(row[6] or "") == "是"
        is_red_font = str(row[7] or "") == "是"
        mark_bg = str(row[8] or "否")
        source = str(row[10] or "") if len(row) > 10 else ""
        rows.append({
            "period": period,
            "board_type": board_type,
            "out_val": out_val,
            "slot_idx": slot_idx,
            "num": num,
            "raw_text": raw_text,
            "has_star": has_star,
            "is_red_font": is_red_font,
            "mark_bg": mark_bg,
            "source": source,
        })
    wb.close()
    return rows


def get_shadow_summary(
    excel_path: Optional[str] = None,
    history_path: Optional[str] = None,
    points_path: Optional[str] = None,
) -> Dict[str, Any]:
    """计算表10「同数值」影子观察完整汇总、双口径自动计算与样本外滚动审计。"""
    rows = _load_ledger_rows(excel_path)
    draws = _load_draws_map(history_path)
    chron = _load_chronological_draws(history_path)
    latest_full_issue = chron[-1][0] if chron else 0
    auto_target_full = latest_full_issue + 1 if latest_full_issue else 0
    oos_audit = compute_oos_audit(windows=(30, 60, 120), history_path=history_path)
    computed_target = (
        compute_table10_for_period(auto_target_full, history_path=history_path, points_path=points_path)
        if auto_target_full
        else None
    )

    if not rows:
        return {
            "status": "empty",
            "message": "表10识别台账暂无数据",
            "periods": [],
            "latest": None,
            "computed_target": computed_target,
            "oos_audit": oos_audit,
            "metrics": {
                "total_periods": 0,
                "clean_periods": 0,
                "clean_rf_total": 0,
                "clean_rf_hits": 0,
                "clean_rf_hit_rate": 0.0,
                "clean_rf_lift": 0.0,
                "clean_blk_total": 0,
                "clean_blk_hits": 0,
                "clean_blk_hit_rate": 0.0,
                "graduation_target_periods": GRADUATION_MIN_CLEAN_PERIODS,
                "graduation_target_lift": GRADUATION_MIN_LIFT,
                "ready_to_graduate": False,
            },
        }

    by_period: Dict[int, List[Dict[str, Any]]] = defaultdict(list)
    for r in rows:
        by_period[r["period"]].append(r)

    period_summaries: List[Dict[str, Any]] = []
    clean_rf_total = clean_rf_hits = 0
    clean_blk_total = clean_blk_hits = 0
    clean_periods = 0

    for p in sorted(by_period.keys()):
        items = by_period[p]
        draw_set = draws.get(p)
        is_drawn = draw_set is not None and len(draw_set) == 20
        source = items[0]["source"]

        has_red_bg_draw = any(it["mark_bg"] == "开奖红底" for it in items)
        is_clean_pre_draw = is_drawn and not has_red_bg_draw

        rf_nums: List[int] = []
        rf_hits: List[int] = []
        blk_nums: List[int] = []
        blk_hits: List[int] = []
        pt_nums: List[int] = []
        max_nums: Set[int] = set()
        min_nums: Set[int] = set()
        all_nums: Set[int] = set()
        overflow_rows: List[Dict[str, Any]] = []

        by_board_out: Dict[Tuple[str, int], List[Dict[str, Any]]] = defaultdict(list)
        for it in items:
            num = it["num"]
            all_nums.add(num)
            if "最大" in it["board_type"]:
                max_nums.add(num)
            elif "最小" in it["board_type"]:
                min_nums.add(num)
            if it["mark_bg"] == "点位":
                pt_nums.append(num)
            if it["is_red_font"]:
                rf_nums.append(num)
                if is_drawn and num in draw_set:
                    rf_hits.append(num)
            elif it["mark_bg"] != "开奖红底":
                blk_nums.append(num)
                if is_drawn and num in draw_set:
                    blk_hits.append(num)
            by_board_out[(it["board_type"], it["out_val"])].append(it)

        for (bt, ov), grp in sorted(by_board_out.items()):
            if len(grp) > 3:
                overflow_rows.append({
                    "board_type": bt,
                    "out_val": ov,
                    "numbers": [g["num"] for g in grp],
                    "count": len(grp),
                })

        cross_overlap = sorted(max_nums & min_nums)
        pt_unique = sorted(set(pt_nums))
        rf_unique = sorted(set(rf_nums))
        double_resonance = sorted((set(rf_unique) | set(cross_overlap)) & set(pt_unique))
        all_hits = sorted(n for n in all_nums if is_drawn and n in draw_set)

        if is_clean_pre_draw and rf_nums:
            clean_periods += 1
            clean_rf_total += len(rf_nums)
            clean_rf_hits += len(rf_hits)
            clean_blk_total += len(blk_nums)
            clean_blk_hits += len(blk_hits)

        rf_rate = round(len(rf_hits) / len(rf_nums), 4) if (is_drawn and rf_nums) else None
        blk_rate = round(len(blk_hits) / len(blk_nums), 4) if (is_drawn and blk_nums) else None
        rf_lift = round(rf_rate / BASELINE_PROB, 2) if rf_rate is not None else None

        # 自动计算双口径同数值（填补 App 截屏未标红字或历史被红底遮盖的空缺）
        comp = compute_table10_for_period(p, history_path=history_path, points_path=points_path)
        c3_rf = comp.get("chart3", {}).get("rf_numbers", []) if comp.get("status") == "success" else []
        c10_rf = comp.get("chart10", {}).get("rf_numbers", []) if comp.get("status") == "success" else []

        period_summaries.append({
            "period": p,
            "source": source,
            "status": "已开奖" if is_drawn else "待开奖",
            "is_clean_pre_draw": is_clean_pre_draw,
            "has_red_bg_mask": has_red_bg_draw,
            "total_items": len(items),
            "unique_count": len(all_nums),
            "rf_count": len(rf_nums),
            "rf_numbers": rf_unique,
            "rf_hits": len(rf_hits) if is_drawn else None,
            "rf_hit_numbers": sorted(set(rf_hits)) if is_drawn else [],
            "rf_hit_rate": rf_rate,
            "rf_lift": rf_lift,
            "blk_count": len(blk_nums),
            "blk_hits": len(blk_hits) if is_drawn else None,
            "blk_hit_rate": blk_rate,
            "cross_overlap": cross_overlap,
            "point_matches": pt_unique,
            "double_resonance": double_resonance,
            "overflow_rows": overflow_rows,
            "all_hits_count": len(all_hits) if is_drawn else None,
            "all_hits": all_hits,
            "draw_numbers": sorted(draw_set) if is_drawn else [],
            "computed_chart3_rf": c3_rf,
            "computed_chart10_rf": c10_rf,
        })

    clean_rf_rate = round(clean_rf_hits / clean_rf_total, 4) if clean_rf_total else 0.0
    clean_rf_lift = round(clean_rf_rate / BASELINE_PROB, 2) if clean_rf_total else 0.0
    clean_blk_rate = round(clean_blk_hits / clean_blk_total, 4) if clean_blk_total else 0.0
    ready = (
        clean_periods >= GRADUATION_MIN_CLEAN_PERIODS
        and clean_rf_lift >= GRADUATION_MIN_LIFT
    )

    latest = period_summaries[-1] if period_summaries else None
    return {
        "status": "success",
        "module_status": "observation",
        "rule_note": "只记账不投票：在纯净对照期达标前，严禁参与主系统打分或推荐权重。",
        "ledger_path": LEDGER_REL_PATH,
        "latest": latest,
        "computed_target": computed_target,
        "oos_audit": oos_audit,
        "periods": list(reversed(period_summaries)),
        "metrics": {
            "total_periods": len(period_summaries),
            "clean_periods": clean_periods,
            "clean_rf_total": clean_rf_total,
            "clean_rf_hits": clean_rf_hits,
            "clean_rf_hit_rate": clean_rf_rate,
            "clean_rf_lift": clean_rf_lift,
            "clean_blk_total": clean_blk_total,
            "clean_blk_hits": clean_blk_hits,
            "clean_blk_hit_rate": clean_blk_rate,
            "graduation_target_periods": GRADUATION_MIN_CLEAN_PERIODS,
            "graduation_target_lift": GRADUATION_MIN_LIFT,
            "ready_to_graduate": ready,
        },
    }


def get_period_detail(
    period: int,
    excel_path: Optional[str] = None,
    history_path: Optional[str] = None,
    points_path: Optional[str] = None,
) -> Dict[str, Any]:
    """获取指定期号的遗漏分层对照矩阵明细（并附带自动计算的图表3与图表10同数值标记）。"""
    rows = [r for r in _load_ledger_rows(excel_path) if r["period"] == period]
    chron = _load_chronological_draws(history_path)
    latest_full = chron[-1][0] if chron else 0
    latest_year = latest_full // 1000 if latest_full else 2026
    known_fulls = {issue for issue, _ in chron}
    if latest_full:
        known_fulls.add(latest_full + 1)
    full_p = _normalize_period(period, latest_year)
    is_valid_period = (full_p in known_fulls)

    computed = (
        compute_table10_for_period(period, history_path=history_path, points_path=points_path)
        if (rows or is_valid_period)
        else {"status": "not_found"}
    )
    if not rows:
        if is_valid_period and computed.get("status") == "success":
            return {
                "status": "success",
                "period": period,
                "is_drawn": computed["is_drawn"],
                "draw_numbers": computed["draw_numbers"],
                "source": "纯历史自动计算",
                "matrix": [],
                "computed": computed,
            }
        return {"status": "not_found", "period": period, "rows": []}

    draws = _load_draws_map(history_path)
    draw_set = draws.get(period, set())
    is_drawn = len(draw_set) == 20

    c10_rf_set = set(computed.get("chart10", {}).get("rf_numbers", [])) if computed.get("status") == "success" else set()
    c3_rf_set = set(computed.get("chart3", {}).get("rf_numbers", [])) if computed.get("status") == "success" else set()

    out_levels: Dict[int, Dict[str, List[Dict[str, Any]]]] = defaultdict(
        lambda: {"max": [], "min": []}
    )
    for r in rows:
        bucket = "max" if "最大" in r["board_type"] else "min"
        out_levels[r["out_val"]][bucket].append({
            "num": r["num"],
            "raw_text": r["raw_text"],
            "has_star": r["has_star"],
            "is_red_font": r["is_red_font"],
            "is_computed_c10_tie": r["num"] in c10_rf_set,
            "is_computed_c3_tie": r["num"] in c3_rf_set,
            "mark_bg": r["mark_bg"],
            "is_hit": (r["num"] in draw_set) if is_drawn else None,
        })

    matrix = [
        {
            "out_val": ov,
            "max": out_levels[ov]["max"],
            "min": out_levels[ov]["min"],
        }
        for ov in sorted(out_levels.keys())
    ]

    return {
        "status": "success",
        "period": period,
        "is_drawn": is_drawn,
        "draw_numbers": sorted(draw_set) if is_drawn else [],
        "source": rows[0]["source"],
        "matrix": matrix,
        "computed": computed,
    }
