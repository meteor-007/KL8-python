# -*- coding: utf-8 -*-
"""最近24天(2026295~2026318) 5期点位周期遗留追踪命中情况只读分析。"""
import sys
import json
from collections import defaultdict

sys.path.insert(0, r"D:\project\Python-Project\data")
from backend.modules.point_cycle5.cycle5_engine import (  # noqa: E402
    _load_draws_dict,
    _load_ordered_points,
    evaluate_cycle,
    point_neighborhood,
    POS_3_BASE,
    BALL_1_BASE,
)

draws = _load_draws_dict()
pts_list = _load_ordered_points()
pts_list.sort(key=lambda x: x[0])

# 最近24个点位期
window = pts_list[-24:]
print("window periods:", window[0][0], "..", window[-1][0], "days:", len(window))
missing = [p for p, _, _ in window if p not in draws]
print("missing draws:", missing)

# ---- 逐日统计 ----
# 复现引擎的级联销账语义：遗留 = 之前各期未开出且未被后续开奖销账的点位
residuals = []  # 每个元素: dict(origin_period, pos_idx, point, balls)
day_rows = []
global_block_start = (len([x for x in pts_list if x[0] in draws]) // 5) * 5
drawn_idx = 0
for period, dt, pts in pts_list:
    if period not in draws:
        continue
    d = drawn_idx
    drawn_idx += 1
    draw_set = draws[period]
    in_window = period >= window[0][0]
    step_in_block = d % 5 + 1  # 全局块相位(尾部对齐): 1..5
    incoming = len(residuals)
    hits = [r for r in residuals if set(r["balls"]) & draw_set]
    still = [r for r in residuals if not (set(r["balls"]) & draw_set)]
    own_opened = sum(1 for pt in pts if set(point_neighborhood(pt)) & draw_set)
    # 展开号码池
    pool = sorted({b for r in residuals for b in r["balls"]})
    pool_hits = sorted(set(pool) & draw_set)
    if in_window:
        day_rows.append({
            "period": period, "date": dt, "step": step_in_block,
            "own": f"{own_opened}/{len(pts)}",
            "own_rate": round(own_opened / len(pts), 4),
            "inc": f"{len(hits)}/{incoming}",
            "inc_rate": round(len(hits) / incoming, 4) if incoming else None,
            "pool": f"{len(pool_hits)}/{len(pool)}",
            "pool_rate": round(len(pool_hits) / len(pool), 4) if pool else None,
            "carry": len(still),
        })
    residuals = still
    for i, pt in enumerate(pts, 1):
        nb = point_neighborhood(pt)
        if not (set(nb) & draw_set):
            residuals.append({"origin_period": period, "pos_idx": i, "point": pt, "balls": nb})

print()
print("=== 逐日明细(最近24天) ===")
hdr = ["期号", "日期", "块相位", "当日点位", "点位率", "遗留销账", "销账率", "号码池命中", "池率", "结转"]
print(" | ".join(hdr))
for r in day_rows:
    print(f"{r['period']} | {r['date']} | s{r['step']} | {r['own']} | {r['own_rate']:.3f} | "
          f"{r['inc']} | {('%.3f' % r['inc_rate']) if r['inc_rate'] is not None else '-'} | "
          f"{r['pool']} | {('%.3f' % r['pool_rate']) if r['pool_rate'] is not None else '-'} | {r['carry']}")

# ---- 窗口内完整周期(块对齐) ----
blocks = []
cur = []
for period, dt, pts in window:
    if period in draws:
        cur.append((period, dt, pts))
        if len(cur) == 5:
            blocks.append(cur)
            cur = []
complete = [b for b in blocks if len(b) == 5]
print()
print("=== 窗口内完整5期周期 ===")
agg_step5_pos = [0, 0]
agg_step5_ball = [0, 0]
agg_own = defaultdict(lambda: [0, 0])
for b in complete:
    ev = evaluate_cycle(b, draws)
    s5 = ev["steps"][4]
    agg_step5_pos[0] += s5["incoming_residual_opened_count"]
    agg_step5_pos[1] += s5["incoming_residual_count"]
    agg_step5_ball[0] += len(s5["incoming_unique_ball_hits"])
    agg_step5_ball[1] += s5["incoming_unique_balls_count"]
    for st in ev["steps"]:
        agg_own[st["step"]][0] += st["own_opened_count"]
        agg_own[st["step"]][1] += st["own_total"]
    inc_hist = [(st["step"], st["incoming_residual_opened_count"], st["incoming_residual_count"])
                for st in ev["steps"] if st["is_drawn"]]
    print(f"{ev['cycle_range']}: s1遗留{ev['steps'][0]['own_unopened_count']} "
          f"销账轨迹={inc_hist} s5进遗留{s5['incoming_residual_count']}销{s5['incoming_residual_opened_count']}"
          f"({s5['incoming_residual_hit_rate']}) 池{s5['incoming_unique_balls_count']}中{len(s5['incoming_unique_ball_hits'])}"
          f"({s5['incoming_unique_ball_hit_rate']}) 周期末未开{ev['unopened_after_cycle']}")

print()
print("=== 窗口聚合 ===")
n_blocks = len(complete)
print(f"完整周期数: {n_blocks} (另含窗口头部 {len([r for r in day_rows if r['step'] and r['period'] < complete[0][0][0]])} 天属于窗外起始的边界周期)")
h, t = agg_step5_pos
rate = h / t if t else 0
print(f"第5期遗留点位销账: {h}/{t} = {rate:.4f}  基线{POS_3_BASE:.4f}  Lift={rate/POS_3_BASE:.3f}x")
h2, t2 = agg_step5_ball
rate2 = h2 / t2 if t2 else 0
print(f"第5期遗留号码池单码: {h2}/{t2} = {rate2:.4f}  基线{BALL_1_BASE:.4f}  Lift={rate2/BALL_1_BASE:.3f}x")
for k in sorted(agg_own):
    oh, ot = agg_own[k]
    r3 = oh / ot if ot else 0
    print(f"第{k}期当日点位命中: {oh}/{ot} = {r3:.4f}  Lift={r3/POS_3_BASE:.3f}x")

# 全窗口逐日聚合(含边界天)
own_all = [int(r["own"].split("/")[0]) for r in day_rows]
own_tot = [int(r["own"].split("/")[1]) for r in day_rows]
inc_h = [int(r["inc"].split("/")[0]) for r in day_rows]
inc_t = [int(r["inc"].split("/")[1]) for r in day_rows]
print()
print(f"全24天当日点位总命中: {sum(own_all)}/{sum(own_tot)} = {sum(own_all)/sum(own_tot):.4f}  Lift={sum(own_all)/sum(own_tot)/POS_3_BASE:.3f}x")
print(f"全24天遗留销账合计: {sum(inc_h)}/{sum(inc_t)} = {sum(inc_h)/sum(inc_t):.4f}  Lift={sum(inc_h)/sum(inc_t)/POS_3_BASE:.3f}x")

# 边界周期 2026294..2026298(部分在窗外) 的收官情况
b0 = pts_list[-29:-24]
if len(b0) == 5:
    ev0 = evaluate_cycle(b0, draws)
    s50 = ev0["steps"][4]
    print()
    print(f"边界周期 {ev0['cycle_range']} (仅2026295-98在窗口内): s5遗留 {s50['incoming_residual_opened_count']}/{s50['incoming_residual_count']}"
          f" ({s50['incoming_residual_hit_rate']}) 池 {len(s50['incoming_unique_ball_hits'])}/{s50['incoming_unique_balls_count']}"
          f" ({s50['incoming_unique_ball_hit_rate']})")
