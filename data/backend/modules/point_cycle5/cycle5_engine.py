# -*- coding: utf-8 -*-
"""
5期点位周期遗留追踪与滚动验证引擎 (5-Period Point Cycle Residual Tracker)

业务口径：
1. 每 5 期点位构成一个观察周期（第1期 ~ 第5期）：
   - 每个点位 P 的有效邻域号码为 {P-1, P, P+1} ∩ [1, 80]（如点位 07 对应 06/07/08）；
   - 当晚开出邻域中任意 1 个号码，即算该点位位置「已开出」，否则标记为「未开出遗留点位」。
2. 逐期级联复盘：
   - 第 1 期开奖后：标记第 1 期已开出与剩下未开出的点位位置及对应号码；
   - 第 2 期开奖后：先核验第 1 期遗留点位在第 2 期开出多少（已开出的销账，未开出的继续留存），再复盘第 2 期自身 20 个点位；
   - 第 3、4、5 期依次类推，重点统计前 1~4 期累计遗留未开出的点位在第 5 期开出的真实命中率与 Lift。
"""
from __future__ import annotations

import math
import os
import random
import re
from collections import Counter, defaultdict
from typing import Any, Dict, List, Optional, Set, Tuple

from backend.utils.paths import data_path


HISTORY_REL_PATH = os.path.join("storage", "raw", "kl8_history_final.txt")
POINTS_REL_PATH = os.path.join("storage", "raw", "daily_points.txt")
POS_3_BASE = 1.0 - math.comb(77, 20) / math.comb(80, 20)  # ≈0.5835
BALL_1_BASE = 0.25

# ---- 借鉴 3D分析-gemini 的审计参数 (permutation_test_engine / auto_tune / 成本召回阶梯) ----
RECENT_WINDOW_DAYS = 24          # 最近24天窗口审计
MC_SIMULATIONS = 20000           # 蒙特卡洛置换检验次数(3D项目同款「打乱对照」思想)
MC_SEED = 42                     # 固定种子保证可复现
TOPK_LADDER = (5, 8, 10, 12, 15, 20)  # s5遗留池 Top-k 成本-召回阶梯
TOPK_RECENT_CYCLES = 12          # 阶梯统计的最近非重叠周期数
# 2026-12-17 用户拍板：以「7 期」为标准档（Lift 最高 1.031x），8/9/10 期下线不做
STANDARD_CYCLE = 7
LADDER_CYCLE_LENS = (5, 6, STANDARD_CYCLE)


def point_neighborhood(p: int) -> List[int]:
    """点位邻域三码：{p-1, p, p+1} ∩ [1, 80]。"""
    return [x for x in (p - 1, p, p + 1) if 1 <= x <= 80]


def _load_draws_dict(history_path: Optional[str] = None) -> Dict[int, Set[int]]:
    """加载 {完整期号: 20码集合}。"""
    path = history_path or data_path(HISTORY_REL_PATH)
    draws: Dict[int, Set[int]] = {}
    if not os.path.exists(path):
        return draws
    with open(path, "r", encoding="utf-8", errors="ignore") as f:
        for line in f:
            m = re.search(r"period:(\d+),numbers:([\d-]+)", line)
            if not m:
                continue
            issue = int(m.group(1))
            nums = {int(x) for x in m.group(2).split("-") if x.isdigit() and 1 <= int(x) <= 80}
            if len(nums) == 20:
                draws[issue] = nums
    return draws


def _load_ordered_points(points_path: Optional[str] = None) -> List[Tuple[int, str, List[int]]]:
    """按期号升序加载每日点位列表 [(period, date, [pt1, pt2, ...]), ...]。"""
    path = points_path or data_path(POINTS_REL_PATH)
    rows: List[Tuple[int, str, List[int]]] = []
    if not os.path.exists(path):
        return rows
    seen: Set[int] = set()
    with open(path, "r", encoding="utf-8", errors="ignore") as f:
        for line in f:
            m_p = re.search(r"period:(\d+)", line)
            m_d = re.search(r"date:([\d-]+)", line)
            m_pts = re.search(r"points:([\d\s]+)", line)
            if not (m_p and m_pts):
                continue
            issue = int(m_p.group(1))
            if issue in seen:
                continue
            seen.add(issue)
            dt = m_d.group(1) if m_d else ""
            pts = [int(x) for x in m_pts.group(1).split() if x.isdigit() and 1 <= int(x) <= 80]
            if pts:
                rows.append((issue, dt, pts))
    rows.sort(key=lambda x: x[0])
    return rows


def latest_settled_missing_lists(n: int = 7) -> List[Tuple[int, List[int]]]:
    """最近 n 个**已开奖**期各自点位中，截至最新已开奖仍未开出的号码。

    只统计已开奖期（不含当天的未开奖目标期），返回 [(period, [nums...])] 升序。
    """
    draws = _load_draws_dict()
    if not draws:
        return []
    latest = max(draws)
    ordered = [r for r in _load_ordered_points() if r[0] <= latest]
    out: List[Tuple[int, List[int]]] = []
    for issue, _dt, pts in ordered[-n:]:
        seen: Set[int] = set()
        for q, nums in draws.items():
            if q >= issue:
                seen |= nums
        out.append((issue, sorted(set(pts) - seen)))
    return out


def evaluate_cycle(
    cycle_items: List[Tuple[int, str, List[int]]],
    draws: Dict[int, Set[int]],
) -> Dict[str, Any]:
    """评估单个 5 期点位周期（支持第 5 期为待开奖状态）。"""
    residuals: List[Dict[str, Any]] = []
    steps_detail: List[Dict[str, Any]] = []
    transitions: Dict[Tuple[int, int], Tuple[int, int]] = {}  # (origin_step, check_step) -> (hits, total)

    for k_idx, (period, dt, pts) in enumerate(cycle_items, 1):
        draw_set = draws.get(period)
        is_drawn = draw_set is not None and len(draw_set) == 20

        incoming_count = len(residuals)
        incoming_balls = sorted({b for r in residuals for b in r["balls"]})
        ball_freq = Counter(b for r in residuals for b in r["balls"])

        if is_drawn:
            opened_res: List[Dict[str, Any]] = []
            still_res: List[Dict[str, Any]] = []
            by_origin_tot: Counter = Counter()
            by_origin_hit: Counter = Counter()

            for r in residuals:
                by_origin_tot[r["origin_step"]] += 1
                hits = sorted(set(r["balls"]) & draw_set)
                item_copy = dict(r)
                if hits:
                    by_origin_hit[r["origin_step"]] += 1
                    item_copy["hit_balls"] = hits
                    item_copy["cleared_step"] = k_idx
                    opened_res.append(item_copy)
                else:
                    still_res.append(item_copy)

            for ost, tot in by_origin_tot.items():
                transitions[(ost, k_idx)] = (by_origin_hit[ost], tot)

            incoming_ball_hits = sorted(set(incoming_balls) & draw_set)

            own_opened: List[Dict[str, Any]] = []
            own_unopened: List[Dict[str, Any]] = []
            for pos_idx, pt in enumerate(pts, 1):
                nb = point_neighborhood(pt)
                hits = sorted(set(nb) & draw_set)
                entry = {
                    "origin_step": k_idx,
                    "origin_period": period,
                    "pos_idx": pos_idx,
                    "point": pt,
                    "balls": nb,
                    "hit_balls": hits,
                }
                if hits:
                    own_opened.append(entry)
                else:
                    own_unopened.append(entry)

            residuals = still_res + own_unopened
            steps_detail.append({
                "step": k_idx,
                "period": period,
                "date": dt,
                "is_drawn": True,
                "draw_numbers": sorted(draw_set),
                "own_total": len(pts),
                "own_opened_count": len(own_opened),
                "own_unopened_count": len(own_unopened),
                "own_hit_rate": round(len(own_opened) / len(pts), 4) if pts else 0.0,
                "own_opened": own_opened,
                "own_unopened": own_unopened,
                "incoming_residual_count": incoming_count,
                "incoming_residual_opened_count": len(opened_res),
                "incoming_residual_still_count": len(still_res),
                "incoming_residual_hit_rate": round(len(opened_res) / incoming_count, 4) if incoming_count else None,
                "incoming_opened": opened_res,
                "incoming_still_unopened": still_res,
                "incoming_unique_balls_count": len(incoming_balls),
                "incoming_unique_ball_hits": incoming_ball_hits,
                "incoming_unique_ball_hit_rate": round(len(incoming_ball_hits) / len(incoming_balls), 4) if incoming_balls else None,
                "carrying_residual_count": len(residuals),
            })
        else:
            # 待开奖期：遗留点位号（号码=点位本身，按"欠账期数"=不同 origin_step 数排序）
            _pt_origins: Dict[int, set] = {}
            for _r in residuals:
                _p = _r.get("point")
                if _p is None:
                    continue
                _pt_origins.setdefault(int(_p), set()).add(_r.get("origin_step"))
            residual_points = sorted(
                [
                    {"ball": p, "owed_periods": len(o), "origins": sorted(x for x in o if x is not None)}
                    for p, o in _pt_origins.items()
                ],
                key=lambda x: (-x["owed_periods"], x["ball"]),
            )
            # 邻域波及号码（仅作观察：P±1 成员被顺带卷入的槽位次数，非本号遗漏）
            ranked_balls = sorted(
                [{"ball": b, "residual_hits": cnt} for b, cnt in ball_freq.items()],
                key=lambda x: (-x["residual_hits"], x["ball"]),
            )
            steps_detail.append({
                "step": k_idx,
                "period": period,
                "date": dt,
                "is_drawn": False,
                "draw_numbers": [],
                "own_total": len(pts),
                "own_points": [{"pos_idx": idx, "point": pt, "balls": point_neighborhood(pt)} for idx, pt in enumerate(pts, 1)],
                "incoming_residual_count": incoming_count,
                "incoming_residuals": [dict(r) for r in residuals],
                "incoming_unique_balls": incoming_balls,
                "incoming_unique_balls_count": len(incoming_balls),
                "incoming_point_priority": residual_points,
                "incoming_ball_priority": ranked_balls,
            })

    return {
        "cycle_range": f"{cycle_items[0][0]}..{cycle_items[-1][0]}",
        "start_period": cycle_items[0][0],
        "end_period": cycle_items[-1][0],
        "is_complete_drawn": all(s["is_drawn"] for s in steps_detail),
        "steps": steps_detail,
        "transitions": transitions,
        "unopened_after_cycle": len(residuals),
    }


def _aggregate_cycles(
    cycles_items: List[List[Tuple[int, str, List[int]]]],
    draws: Dict[int, Set[int]],
    cycle_len: int = 5,
) -> Dict[str, Any]:
    """汇总一组完整已开奖 N 期周期的统计指标（cycle_len=5 即原 5 期口径）。"""
    own_stats = defaultdict(lambda: [0, 0])
    trans_stats = defaultdict(lambda: [0, 0])
    step5_pos = [0, 0]
    step5_balls = [0, 0]
    step5_any_hit_cycles = 0
    evaluated: List[Dict[str, Any]] = []

    for cyc in cycles_items:
        ev = evaluate_cycle(cyc, draws)
        evaluated.append(ev)
        for st in ev["steps"]:
            k = st["step"]
            own_stats[k][0] += st["own_opened_count"]
            own_stats[k][1] += st["own_total"]
        for key, (h, t) in ev["transitions"].items():
            trans_stats[key][0] += h
            trans_stats[key][1] += t
        s5 = ev["steps"][cycle_len - 1]
        inc_cnt = s5["incoming_residual_count"]
        inc_open = s5["incoming_residual_opened_count"]
        step5_pos[0] += inc_open
        step5_pos[1] += inc_cnt
        if inc_open > 0:
            step5_any_hit_cycles += 1
        b_tot = s5["incoming_unique_balls_count"]
        b_hit = len(s5["incoming_unique_ball_hits"])
        step5_balls[0] += b_hit
        step5_balls[1] += b_tot

    def _fmt_rate(h: int, t: int, base: float) -> Dict[str, Any]:
        rate = round(h / t, 4) if t else 0.0
        lift = round(rate / base, 3) if (t and base) else 0.0
        return {"hits": h, "total": t, "hit_rate": rate, "baseline": round(base, 4), "lift": lift}

    own_by_step = {
        str(k): _fmt_rate(own_stats[k][0], own_stats[k][1], POS_3_BASE)
        for k in range(1, cycle_len + 1)
    }
    transitions_summary = [
        {
            "from_step": o,
            "to_step": c,
            **_fmt_rate(h, t, POS_3_BASE),
        }
        for (o, c), (h, t) in sorted(trans_stats.items())
    ]

    return {
        "cycles_count": len(cycles_items),
        "period_range": f"{cycles_items[0][0][0]}..{cycles_items[-1][-1][0]}" if cycles_items else "",
        "own_by_step": own_by_step,
        "transitions": transitions_summary,
        # 兼容旧消费方：step5_* 恒指向"周期最后一步"；新消费方用 final_step_*
        "step5_residual_pos": _fmt_rate(step5_pos[0], step5_pos[1], POS_3_BASE),
        "step5_residual_balls": _fmt_rate(step5_balls[0], step5_balls[1], BALL_1_BASE),
        "step5_any_hit_cycles": step5_any_hit_cycles,
        "final_step": cycle_len,
        "final_step_residual_pos": _fmt_rate(step5_pos[0], step5_pos[1], POS_3_BASE),
        "final_step_residual_balls": _fmt_rate(step5_balls[0], step5_balls[1], BALL_1_BASE),
        "final_step_any_hit_cycles": step5_any_hit_cycles,
        "evaluated": evaluated,
    }


def _s5_residue_pool(ev: Dict[str, Any]) -> Tuple[List[Dict[str, Any]], Set[int], Counter]:
    """提取某完整周期第5期进入的遗留点位、其展开号码命中集合与频次表。"""
    s5 = ev["steps"][4]
    residues = list(s5.get("incoming_opened", [])) + list(s5.get("incoming_still_unopened", []))
    caught = set(s5.get("incoming_unique_ball_hits", []))
    freq = Counter()
    for r in residues:
        for b in r.get("balls", []):
            freq[b] += 1
    return residues, caught, freq


def _s5_residue_point_pool(ev: Dict[str, Any]) -> Tuple[List[Dict[str, Any]], Set[int], Counter]:
    """s5 遗留点位号池：池内元素是**点位号本身**（去重），频次=该号在本周期内未销账的不同期数。

    与 `_s5_residue_pool` 的区别：后者把每个位置的邻域（P-1/P/P+1）全部展平成号码池，
    一个号会被相邻位置重复计入；本函数只按"位置是否兑现"记账，语义与报告里的
    「号码未出次数」一致。
    """
    s5 = ev["steps"][4]
    residues = list(s5.get("incoming_opened", [])) + list(s5.get("incoming_still_unopened", []))
    origins: Dict[int, set] = {}
    for r in residues:
        p = r.get("point")
        if p is None:
            continue
        origins.setdefault(int(p), set()).add(r.get("origin_step"))
    freq = Counter({p: len(o) for p, o in origins.items()})
    return residues, set(origins), freq


def _recent_window_audit(
    pts_list: List[Tuple[int, str, List[int]]],
    draws: Dict[int, Set[int]],
    window_days: int = RECENT_WINDOW_DAYS,
) -> Dict[str, Any]:
    """最近 N 天(期)窗口审计：以最新已开奖期为块尾做 5 期块对齐，逐期记账 + 块级聚合。

    口径与 latest_cycle 一致（块内第1期重置遗留池），窗口头部可能含一个边界块（其更早期在窗外）。
    """
    drawn_pts = [item for item in pts_list if item[0] in draws]
    if not drawn_pts:
        return {"status": "empty"}
    last_period = drawn_pts[-1][0]
    window = [item for item in drawn_pts if item[0] >= last_period - (window_days - 1)]
    if not window:
        return {"status": "empty"}

    # 块对齐：最新期为第5期，向前每5期一块
    blocks: Dict[int, List[Tuple[int, str, List[int]]]] = {}
    for item in window:
        block_id = (last_period - item[0]) // 5
        blocks.setdefault(block_id, []).append(item)

    day_rows: List[Dict[str, Any]] = []
    own_hits = own_total = inc_hits = inc_total = 0
    pool_hits = pool_total = 0
    s5_pos = [0, 0]
    s5_ball = [0, 0]
    s5_any = 0
    complete_blocks = 0

    for block_id in sorted(blocks, reverse=True):
        items = sorted(blocks[block_id], key=lambda x: x[0])
        is_complete = len(items) == 5
        residuals: List[Dict[str, Any]] = []
        for k_idx, (period, dt, pts) in enumerate(items, 1):
            draw_set = draws[period]
            incoming = len(residuals)
            inc_open = 0
            pool = sorted({b for r in residuals for b in r["balls"]})
            pool_hit = sorted(set(pool) & draw_set)
            still: List[Dict[str, Any]] = []
            for r in residuals:
                if set(r["balls"]) & draw_set:
                    inc_open += 1
                else:
                    still.append(r)
            own_open = sum(1 for pt in pts if set(point_neighborhood(pt)) & draw_set)
            residuals = still
            for pos_idx, pt in enumerate(pts, 1):
                nb = point_neighborhood(pt)
                if not (set(nb) & draw_set):
                    residuals.append({"origin_step": k_idx, "pos_idx": pos_idx, "point": pt, "balls": nb})
            own_hits += own_open
            own_total += len(pts)
            inc_hits += inc_open
            inc_total += incoming
            pool_hits += len(pool_hit)
            pool_total += len(pool)
            day_rows.append({
                "period": period,
                "date": dt,
                "step": k_idx,
                "own_opened": own_open,
                "own_total": len(pts),
                "own_hit_rate": round(own_open / len(pts), 4) if pts else 0.0,
                "incoming_residual_opened": inc_open,
                "incoming_residual_count": incoming,
                "incoming_residual_hit_rate": round(inc_open / incoming, 4) if incoming else None,
                "pool_hit": len(pool_hit),
                "pool_total": len(pool),
                "pool_hit_rate": round(len(pool_hit) / len(pool), 4) if pool else None,
                "carrying_residual_count": len(residuals),
                "block_complete": is_complete,
                "is_boundary_block": not is_complete,
            })
        if is_complete:
            complete_blocks += 1
            ev = evaluate_cycle(items, draws)
            s5 = ev["steps"][4]
            s5_pos[0] += s5["incoming_residual_opened_count"]
            s5_pos[1] += s5["incoming_residual_count"]
            s5_ball[0] += len(s5["incoming_unique_ball_hits"])
            s5_ball[1] += s5["incoming_unique_balls_count"]
            if s5["incoming_residual_opened_count"] > 0:
                s5_any += 1

    def _rate(h: int, t: int, base: float) -> Dict[str, Any]:
        rate = round(h / t, 4) if t else 0.0
        lift = round(rate / base, 3) if (t and base) else 0.0
        return {"hits": h, "total": t, "hit_rate": rate, "baseline": round(base, 4), "lift": lift}

    return {
        "status": "success",
        "window_days": window_days,
        "period_range": f"{window[0][0]}..{window[-1][0]}",
        "days": len(window),
        "complete_blocks": complete_blocks,
        "own_daily": _rate(own_hits, own_total, POS_3_BASE),
        "incoming_daily": _rate(inc_hits, inc_total, POS_3_BASE),
        "pool_daily": _rate(pool_hits, pool_total, BALL_1_BASE),
        "step5_pos": _rate(s5_pos[0], s5_pos[1], POS_3_BASE),
        "step5_balls": _rate(s5_ball[0], s5_ball[1], BALL_1_BASE),
        "step5_any_hit_blocks": s5_any,
        "days_detail": day_rows,
    }


def _mc_step5_significance(
    pts_list: List[Tuple[int, str, List[int]]],
    draws: Dict[int, Set[int]],
    recent_cycles: int = TOPK_RECENT_CYCLES,
    n_sim: int = MC_SIMULATIONS,
    seed: int = MC_SEED,
) -> Dict[str, Any]:
    """借鉴 3D 置换检验思想：固定真实遗留池、随机重摇开奖，检验近窗 s5 销账命中是否显著偏离随机。

    null = 每次模拟摇出 20 个均匀随机号，统计全部监控三码的命中点位总数；
    p 值为经验双尾 p = (1 + #{|null-mean| >= |real-mean|}) / (n_sim + 1)。
    只做客观审计，不参与投票。
    """
    drawn_pts = [item for item in pts_list if item[0] in draws]
    n_no = len(drawn_pts) // 5
    if n_no < 1:
        return {"status": "empty"}
    start = max(0, n_no - max(1, recent_cycles))
    cycles = [
        drawn_pts[len(drawn_pts) - (n_no - i) * 5: len(drawn_pts) - (n_no - i - 1) * 5]
        for i in range(start, n_no)
    ]
    all_masks: List[int] = []
    real_hits = 0
    n_pos = 0
    for items in cycles:
        ev = evaluate_cycle(items, draws)
        residues, _caught, _freq = _s5_residue_pool(ev)
        for r in residues:
            m = 0
            for b in r.get("balls", []):
                m |= 1 << (b - 1)
            all_masks.append(m)
        real_hits += ev["steps"][4]["incoming_residual_opened_count"]
        n_pos += len(residues)
    if not all_masks or n_sim <= 0:
        return {"status": "empty"}

    rng = random.Random(seed)
    null_totals: List[int] = []
    for _ in range(n_sim):
        drawn_mask = 0
        for x in rng.sample(range(80), 20):
            drawn_mask |= 1 << x
        null_totals.append(sum(1 for m in all_masks if m & drawn_mask))
    nm = sum(null_totals) / n_sim
    nvar = sum((x - nm) ** 2 for x in null_totals) / n_sim
    nsd = math.sqrt(nvar)
    z = (real_hits - nm) / nsd if nsd > 1e-12 else 0.0
    dev = abs(real_hits - nm)
    exceed = sum(1 for x in null_totals if abs(x - nm) >= dev)
    p_two = (1 + exceed) / (n_sim + 1)
    if p_two < 0.05 and z > 2:
        verdict = "显著偏热"
    elif p_two < 0.10 and z > 1:
        verdict = "弱显著偏热"
    elif p_two < 0.05 and z < -2:
        verdict = "显著偏冷"
    else:
        verdict = "≈随机"
    return {
        "status": "success",
        "cycles": len(cycles),
        "period_range": f"{cycles[0][0][0]}..{cycles[-1][-1][0]}" if cycles else "",
        "monitored_positions": n_pos,
        "real_hits": real_hits,
        "real_rate": round(real_hits / n_pos, 4) if n_pos else 0.0,
        "null_mean": round(nm, 2),
        "null_std": round(nsd, 2),
        "z": round(z, 3),
        "p_two_sided": round(p_two, 4),
        "n_sim": n_sim,
        "seed": seed,
        "verdict": verdict,
        "note": "借鉴3D项目置换检验：固定遗留池、随机重摇开奖作 null 分布；只审计不投票。",
    }


def _topk_ladder(
    pts_list: List[Tuple[int, str, List[int]]],
    draws: Dict[int, Set[int]],
    recent_cycles: int = TOPK_RECENT_CYCLES,
    ks: Tuple[int, ...] = TOPK_LADDER,
) -> Dict[str, Any]:
    """借鉴 3D「成本-召回阶梯」：s5 **遗留点位号池**按未销账期数降序取 Top-k，实测单码精度与≥1中占比。"""
    drawn_pts = [item for item in pts_list if item[0] in draws]
    n_no = len(drawn_pts) // 5
    if n_no < 1:
        return {"status": "empty"}
    start = max(0, n_no - max(1, recent_cycles))
    cycles = [
        drawn_pts[len(drawn_pts) - (n_no - i) * 5: len(drawn_pts) - (n_no - i - 1) * 5]
        for i in range(start, n_no)
    ]
    agg = {k: [0, 0, 0] for k in ks}  # hits_k, stake_k(=k*周期数), any_hit_blocks
    pool_caught_total = 0
    for items in cycles:
        ev = evaluate_cycle(items, draws)
        _res, caught, freq = _s5_residue_point_pool(ev)
        ranked = [b for b, _c in sorted(freq.items(), key=lambda x: (-x[1], x[0]))]
        draw_set = set(ev["steps"][4]["draw_numbers"])
        pool_caught_total += len(caught)
        for k in ks:
            topk = set(ranked[:k])
            hk = len(topk & draw_set)
            agg[k][0] += hk
            agg[k][1] += k
            agg[k][2] += 1 if hk > 0 else 0
    n_cyc = len(cycles)
    ladder = []
    for k in ks:
        hk, stake, anyc = agg[k]
        prec = hk / stake if stake else 0.0
        ladder.append({
            "k": k,
            "hit_balls": hk,
            "stake": stake,
            "precision": round(prec, 4),
            "baseline": round(BALL_1_BASE, 4),
            "lift": round(prec / BALL_1_BASE, 3) if prec else 0.0,
            "any_hit_block_rate": round(anyc / n_cyc, 4) if n_cyc else 0.0,
        })
    return {
        "status": "success",
        "cycles": n_cyc,
        "period_range": f"{cycles[0][0][0]}..{cycles[-1][-1][0]}" if cycles else "",
        "ladder": ladder,
        "avg_pool_caught_balls": round(pool_caught_total / n_cyc, 1) if n_cyc else 0.0,
        "note": "借鉴3D成本-召回阶梯：Top-k 按遗留点位号（点位本身）未销账期数降序，"
                "k 越大覆盖越高但单码精度被稀释；邻域展开池另见 _s5_residue_pool；只审计不投票。",
    }


def get_point_cycle_ladder(
    cycle_lens: Tuple[int, ...] = LADDER_CYCLE_LENS,
    history_path: Optional[str] = None,
    points_path: Optional[str] = None,
    recent_cycles: int = TOPK_RECENT_CYCLES,
    min_cycles: int = 10,
) -> Dict[str, Any]:
    """5~10 期点位遗漏阶梯：把「前 N-1 期累计未出点位在第 N 期回补」的口径从 5 期扩到 10 期。

    对每个 N 给三套切法（不重叠周期 / 逐日滚动窗口 / 最近若干个不重叠周期），
    并附「当前各档未出点位池」，供选码时按成本-覆盖取舍：
    N 越大遗留池越大、≥1码命中率越高，但单码精度被稀释。
    """
    draws = _load_draws_dict(history_path)
    pts_list = _load_ordered_points(points_path)
    if not pts_list:
        return {"status": "empty", "message": "daily_points 无数据"}
    drawn_pts = [item for item in pts_list if item[0] in draws]

    ladder: List[Dict[str, Any]] = []
    for n in cycle_lens:
        cycles: List[List[Tuple[int, str, List[int]]]] = []
        if len(drawn_pts) >= n * 2:
            n_non = len(drawn_pts) // n
            cycles = [
                drawn_pts[len(drawn_pts) - (n_non - i) * n: len(drawn_pts) - (n_non - i - 1) * n]
                for i in range(n_non)
            ]
        if len(cycles) < min_cycles:
            ladder.append({
                "n": n,
                "status": "insufficient",
                "unopened_periods": n - 1,
                "cycles": len(cycles),
            })
            continue
        agg = _aggregate_cycles(cycles, draws, cycle_len=n)
        rolling = [drawn_pts[i:i + n] for i in range(len(drawn_pts) - n + 1)]
        r_agg = _aggregate_cycles(rolling, draws, cycle_len=n)
        recent = cycles[-max(1, recent_cycles):]
        rec_agg = _aggregate_cycles(recent, draws, cycle_len=n)
        pos = agg["final_step_residual_pos"]
        balls = agg["final_step_residual_balls"]
        n_cyc = agg["cycles_count"]
        ladder.append({
            "n": n,
            "status": "success",
            "is_standard": n == STANDARD_CYCLE,
            "unopened_periods": n - 1,
            "cycles": n_cyc,
            "pos": pos,
            "balls": balls,
            "any_hit_cycles": agg["final_step_any_hit_cycles"],
            "any_hit_cycle_rate": round(agg["final_step_any_hit_cycles"] / n_cyc, 4) if n_cyc else 0.0,
            "rolling_cycles": r_agg["cycles_count"],
            "rolling_lift": r_agg["final_step_residual_pos"]["lift"],
            "rolling_ball_lift": r_agg["final_step_residual_balls"]["lift"],
            "recent_cycles": len(recent),
            "recent_lift": rec_agg["final_step_residual_pos"]["lift"],
            "recent_ball_lift": rec_agg["final_step_residual_balls"]["lift"],
        })

    ok = [r for r in ladder if r.get("status") == "success"]
    best = max(ok, key=lambda r: r["pos"]["lift"]) if ok else None
    verdict = "5~7 期阶梯实测（7 期=标准档，8~10 期已下线）：" + "；".join(
        f"{r['n']}期 点位Lift={r['pos']['lift']:.3f}x 单码Lift={r['balls']['lift']:.3f}x" for r in ok
    )
    if best:
        verdict += f"。点位级最高为 {best['n']} 期（Lift={best['pos']['lift']:.3f}x）"
    verdict += "。标准档取 7 期：前 6 期累计未出点位在第 7 期回补，作为选码过滤账本使用。"
    return {
        "status": "success" if ok else "empty",
        "ladder": ladder,
        "verdict": verdict,
        "standard_cycle": STANDARD_CYCLE,
    }


def get_point_cycle_detail(
    cycle_len: int = STANDARD_CYCLE,
    history_path: Optional[str] = None,
    points_path: Optional[str] = None,
) -> Dict[str, Any]:
    """标准档周期的逐期点位未出明细（替代"一次性列出合并池号码"的粗口径）。

    输出：第 1..N 期每一期自己那 20 个点位的逐条状态（出了/没出、第几期被销账、
    累计漏了几期），以及每个号码在本周期内"落在未出位置"的期数与具体期号。
    """
    draws = _load_draws_dict(history_path)
    pts_list = _load_ordered_points(points_path)
    if len(pts_list) < cycle_len:
        return {"status": "empty", "message": f"daily_points 不足 {cycle_len} 期"}

    ev = evaluate_cycle(pts_list[-cycle_len:], draws)
    cleared: Dict[Tuple[int, int], int] = {}
    for st in ev["steps"]:
        for r in st.get("incoming_opened", []):
            cleared[(r.get("origin_step"), r.get("pos_idx"))] = st["step"]
    drawn_steps = [st["step"] for st in ev["steps"] if st["is_drawn"]]
    last_drawn = max(drawn_steps) if drawn_steps else 0

    num_miss: Counter = Counter()
    # 2026-12-21 用户质疑"02 前几天开过，为什么记 6 次"：
    # 原口径 num_miss 统计的是「该号码作为邻域成员（P-1/P/P+1）落进未出位置的槽位次数」，
    # 同一期可被 01、02、03 三个位置各计一次，待开期残留还会再计一次 —— 与标签
    # "落进未出位置的期数"不符。这里拆成两个口径：
    #   num_miss   = 邻域卷入次数（沿用旧值，遗留池 Top-k 排序仍用它，不改历史口径）
    #   num_own    = 该号码自己就是该位置点位、且该位置未兑现的期数
    #   num_steps  = 卷入过未出位置的**不重复期数**
    num_own: Counter = Counter()
    _own_keys: Dict[int, set] = {}
    num_steps: Dict[int, set] = {}
    num_at: Dict[int, List[int]] = {}
    steps_out: List[Dict[str, Any]] = []
    for st in ev["steps"]:
        items: List[Dict[str, Any]] = []
        _own_now: set = set()
        for e in st.get("own_unopened", []):
            key = (e.get("origin_step"), e.get("pos_idx"))
            c = cleared.get(key)
            misses = (c - e["origin_step"]) if c else (last_drawn - e["origin_step"] + 1)
            _pt = e.get("point")
            items.append({
                "pos_idx": e.get("pos_idx"),
                "point": e.get("point"),
                "balls": e.get("balls", []),
                "cleared_step": c,
                "still_open": c is None,
                "misses": misses,
            })
            for b in e.get("balls", []):
                num_miss[b] += 1
                num_steps.setdefault(b, set()).add(st.get("period") or st.get("step"))
                num_at.setdefault(b, []).append(e["origin_step"])
                if _pt is not None and int(b) == int(_pt):
                    _k = (e.get("origin_step"), e.get("pos_idx"))
                    if _k not in _own_keys.setdefault(b, set()):
                        _own_keys[b].add(_k)
                        num_own[b] += 1
        if not st.get("is_drawn"):
            # 待开奖期：列出"进入本期仍未销账"的位置（含来源期数），让标准档池可逐条追溯
            _seen = {(e.get("pos_idx"), e.get("point")) for e in items}
            for r in st.get("incoming_residuals", []):
                _key = (r.get("pos_idx"), r.get("point"))
                if _key in _seen:
                    continue
                _seen.add(_key)
                origin = r.get("origin_step", 0)
                items.append({
                    "pos_idx": r.get("pos_idx"),
                    "point": r.get("point"),
                    "balls": r.get("balls", []),
                    "origin_step": origin,
                    "cleared_step": None,
                    "still_open": True,
                    "misses": (last_drawn - origin + 1) if origin else 0,
                })
                for b in r.get("balls", []):
                    num_miss[b] += 1
                    num_steps.setdefault(b, set()).add(st.get("period") or st.get("step"))
                    num_at.setdefault(b, []).append(origin)
                    if r.get("point") is not None and int(b) == int(r.get("point")):
                        _k = (origin, r.get("pos_idx"))
                        if _k not in _own_keys.setdefault(b, set()):
                            _own_keys[b].add(_k)
                            num_own[b] += 1
        items.sort(key=lambda x: (-x["misses"], x["pos_idx"]))
        steps_out.append({
            "step": st["step"],
            "period": st.get("period"),
            "date": st.get("date"),
            "is_drawn": st.get("is_drawn"),
            "own_total": st.get("own_total", 0),
            "own_opened_count": st.get("own_opened_count", 0),
            "own_unopened_count": st.get("own_unopened_count", 0),
            "unopened": items,
        })

    number_misses = [
        {
            "ball": b,
            "miss_count": c,
            "own_miss_count": num_own.get(b, 0),
            "miss_periods": len(num_steps.get(b, ())),
            "at_steps": num_at.get(b, []),
        }
        for b, c in sorted(num_miss.items(), key=lambda kv: (-kv[1], kv[0]))
    ]
    return {
        "status": "success",
        "cycle_len": cycle_len,
        "cycle_range": ev.get("cycle_range", ""),
        "steps": steps_out,
        "number_misses": number_misses,
        "verdict": (
            f"标准档 {cycle_len} 期逐期明细：按位置列出每期 20 个点位谁出了、谁没出、"
            f"第几期被销账、累计漏几期；号码未出次数=该号码自己作为点位且该位置未兑现的期数，"
            f"邻域卷入次数=它仅作为 P±1 邻域成员被顺带计入的槽位次数（会重复，不代表本号遗漏）。"
        ),
    }


def get_point_cycle5_summary(
    recent_cycles: int = 10,
    history_path: Optional[str] = None,
    points_path: Optional[str] = None,
) -> Dict[str, Any]:
    """获取当前 5 期周期复盘追踪及多周期滚动验证总览。"""
    draws = _load_draws_dict(history_path)
    pts_list = _load_ordered_points(points_path)
    if len(pts_list) < 5:
        return {"status": "empty", "message": "daily_points 点位数据不足 5 期"}

    # 最新活跃 5 期周期（以 daily_points 最新期为第 5 期，向前取连续 5 期）
    latest_5 = pts_list[-5:]
    latest_cycle = evaluate_cycle(latest_5, draws)

    # 全部已开奖周期用于客观回测
    drawn_pts = [item for item in pts_list if item[0] in draws]
    n_non_overlap = len(drawn_pts) // 5
    non_overlap_groups = [
        drawn_pts[len(drawn_pts) - (n_non_overlap - i) * 5 : len(drawn_pts) - (n_non_overlap - i - 1) * 5]
        for i in range(n_non_overlap)
    ]
    rolling_groups = [
        drawn_pts[i : i + 5]
        for i in range(max(0, len(drawn_pts) - 4))
    ]

    non_overlap_audit = _aggregate_cycles(non_overlap_groups, draws) if non_overlap_groups else {}
    rolling_audit = _aggregate_cycles(rolling_groups, draws) if rolling_groups else {}

    recent_list = []
    for ev in reversed(non_overlap_audit.get("evaluated", [])[-recent_cycles:]):
        s5 = ev["steps"][4]
        recent_list.append({
            "cycle_range": ev["cycle_range"],
            "step1_unopened": ev["steps"][0]["own_unopened_count"],
            "step2_cleared_s1": ev["steps"][1]["incoming_residual_opened_count"],
            "step3_cleared_prev": ev["steps"][2]["incoming_residual_opened_count"],
            "step4_cleared_prev": ev["steps"][3]["incoming_residual_opened_count"],
            "step5_entering_residuals": s5["incoming_residual_count"],
            "step5_residual_hits": s5["incoming_residual_opened_count"],
            "step5_residual_hit_rate": s5["incoming_residual_hit_rate"],
            "step5_ball_hits": len(s5["incoming_unique_ball_hits"]),
            "step5_ball_total": s5["incoming_unique_balls_count"],
            "step5_ball_hit_rate": s5["incoming_unique_ball_hit_rate"],
            "unopened_after_step5": ev["unopened_after_cycle"],
        })

    # 精简返回值（不把 349 个 rolling 原始对象全传给前端）
    non_overlap_summary = {k: v for k, v in non_overlap_audit.items() if k != "evaluated"}
    rolling_summary = {k: v for k, v in rolling_audit.items() if k != "evaluated"}

    pos_lift = non_overlap_summary.get("step5_residual_pos", {}).get("lift", 0.0)
    ball_lift = non_overlap_summary.get("step5_residual_balls", {}).get("lift", 0.0)
    verdict = (
        f"经 {non_overlap_summary.get('cycles_count', 0)} 个不重叠周期与 {rolling_summary.get('cycles_count', 0)} 个滚动窗口实测："
        f"第1~4期遗留未开出点位在第5期的点位级(三中一)命中率 Lift={pos_lift:.3f}x (基线58.35%)，"
        f"展开单码命中率 Lift={ball_lift:.3f}x (基线25.00%)。"
        + ("显著跑赢基线，可重点追踪第5期回补。" if pos_lift >= 1.08 else "接近随机理论基线，建议作为周期遗漏账本配合其他共振过滤使用，不宜盲目孤注一掷。")
    )

    # ---- 借鉴 3D分析-gemini 的三项只读审计（近窗热况 / MC置换检验 / Top-k 成本召回阶梯）----
    recent24_audit = _recent_window_audit(pts_list, draws, RECENT_WINDOW_DAYS)
    mc_audit = _mc_step5_significance(pts_list, draws, TOPK_RECENT_CYCLES, MC_SIMULATIONS, MC_SEED)
    topk_audit = _topk_ladder(pts_list, draws, TOPK_RECENT_CYCLES, TOPK_LADDER)
    ladder_audit = get_point_cycle_ladder(
        history_path=history_path,
        points_path=points_path,
    )
    cycle_detail = get_point_cycle_detail(history_path=history_path, points_path=points_path)
    if mc_audit.get("status") == "success":
        verdict += (
            f" 近24天窗口Lift={recent24_audit.get('incoming_daily', {}).get('lift', 0.0)}x；"
            f"MC置换检验 z={mc_audit.get('z')} p={mc_audit.get('p_two_sided')}（{mc_audit.get('verdict')}）。"
        )

    return {
        "status": "success",
        "module_status": "observation",
        "rule_note": "点位 P 邻域={P-1, P, P+1}∩[1,80]，开出任意1码即算该位置点位开出；只记账不投票。",
        "latest_cycle": {k: v for k, v in latest_cycle.items() if k != "transitions"},
        "non_overlapping_audit": non_overlap_summary,
        "rolling_audit": rolling_summary,
        "recent_cycles": recent_list,
        "recent24_audit": recent24_audit,
        "mc_significance": mc_audit,
        "topk_ladder": topk_audit,
        "ladder_audit": ladder_audit,
        "cycle_detail": cycle_detail,
        "verdict": verdict,
    }
