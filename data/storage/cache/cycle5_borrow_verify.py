# -*- coding: utf-8 -*-
"""验证脚本：模块口径(块重置)的24天窗口 + MC显著性 + Top-k成本召回阶梯。"""
import sys
import random
from collections import Counter

sys.path.insert(0, r"D:\project\Python-Project\data")
from backend.modules.point_cycle5.cycle5_engine import (  # noqa: E402
    _load_draws_dict, _load_ordered_points, evaluate_cycle, point_neighborhood,
    POS_3_BASE, BALL_1_BASE,
)

draws = _load_draws_dict()
pts_list = sorted(_load_ordered_points(), key=lambda x: x[0])
drawn_pts = [x for x in pts_list if x[0] in draws]

# ---- 模块规范块对齐: 以最后5期 314..318 为当前块,向前推 ----
last_period = drawn_pts[-1][0]
block_id_of = lambda p: (last_period - p) // 5          # 0=当前块
step_of = lambda p: 5 - (last_period - p) % 5           # 1..5

window = [x for x in drawn_pts if x[0] >= last_period - 23]  # 24期
print("window:", window[0][0], "..", window[-1][0], "n=", len(window))

# 逐日(块重置语义)
blocks = {}
for item in window:
    b = block_id_of(item[0])
    blocks.setdefault(b, []).append(item)
print()
print("=== 逐日明细(模块块口径) ===")
print("期号 | 日期 | 块相位 | 当日点位 | 遗留销账 | 号码池命中 | 结转")
all_rows = []
for b in sorted(blocks, reverse=True):
    items = sorted(blocks[b], key=lambda x: x[0])
    ev = evaluate_cycle(items, draws) if len(items) == 5 else None
    residuals = []
    for k_idx, (period, dt, pts) in enumerate(items, 1):
        d = draws[period]
        incoming = len(residuals)
        hits = sum(1 for r in residuals if set(r["balls"]) & d)
        pool = sorted({x for r in residuals for x in r["balls"]})
        pool_hits = len(set(pool) & d)
        own = sum(1 for pt in pts if set(point_neighborhood(pt)) & d)
        residuals = [r for r in residuals if not (set(r["balls"]) & d)]
        for i, pt in enumerate(pts, 1):
            if not (set(point_neighborhood(pt)) & d):
                residuals.append({"balls": point_neighborhood(pt)})
        all_rows.append((period, dt, k_idx, own, len(pts), hits, incoming, pool_hits, len(pool), len(residuals)))
        print(f"{period} | {dt} | s{k_idx} | {own}/{len(pts)} | {hits}/{incoming} | {pool_hits}/{len(pool)} | {len(residuals)}"
              + ("  <-- 块收官" if k_idx == 5 else "") + ("  (边界块,第1期2026294在窗外)" if b == 1 else ""))

# 聚合
full_blocks = {b: items for b, items in blocks.items() if len(items) == 5}
print()
print(f"窗口内完整块数: {sorted(full_blocks, reverse=True)} (块1=294..298为边界块)")
own_h = sum(r[3] for r in all_rows); own_t = sum(r[4] for r in all_rows)
inc_h = sum(r[5] for r in all_rows); inc_t = sum(r[6] for r in all_rows)
print(f"24天当日点位合计: {own_h}/{own_t} = {own_h/own_t:.4f} Lift={own_h/own_t/POS_3_BASE:.3f}x")
print(f"24天遗留销账合计: {inc_h}/{inc_t} = {inc_h/inc_t:.4f} Lift={inc_h/inc_t/POS_3_BASE:.3f}x")

# ---- MC 显著性: 固定实际遗留池, 随机开奖 null ----
def step5_pools(items5):
    ev = evaluate_cycle(items5, draws)
    s5 = ev["steps"][4]
    res = s5["incoming_opened"] + s5["incoming_still_unopened"]
    masks = []
    for r in res:
        m = 0
        for x in r["balls"]:
            m |= 1 << (x - 1)
        masks.append(m)
    return masks, s5["incoming_residual_opened_count"], len(res), len(s5["incoming_unique_ball_hits"]), s5["incoming_unique_balls_count"]

full_sorted = [sorted(v, key=lambda x: x[0]) for v in full_blocks.values()]
pools = []
actual_total = 0
for items5 in full_sorted:
    masks, hits, npos, bh, bt = step5_pools(items5)
    pools.append(masks)
    actual_total += hits
    print(f"块 {items5[0][0]}..{items5[-1][0]}: s5实际 {hits}/{npos}, 池{bt}中{bh}")

N_SIM = 20000
rng = random.Random(42)
all_masks = [m for p in pools for m in p]
null_totals = []
for _ in range(N_SIM):
    drawn_mask = 0
    for x in rng.sample(range(80), 20):
        drawn_mask |= 1 << x
    t = sum(1 for m in all_masks if m & drawn_mask)
    null_totals.append(t)
nm = sum(null_totals) / N_SIM
nvar = sum((x - nm) ** 2 for x in null_totals) / N_SIM
nsd = nvar ** 0.5
z = (actual_total - nm) / nsd if nsd > 1e-9 else 0.0
dev = abs(actual_total - nm)
exceed = sum(1 for x in null_totals if abs(x - nm) >= dev)
p_two = (1 + exceed) / (N_SIM + 1)
print()
print(f"=== MC 置换检验(固定遗留池,随机开奖 {N_SIM} 次) ===")
print(f"4个完整块 s5 合计实际命中 {actual_total}/{len(all_masks)} = {actual_total/len(all_masks):.4f}")
print(f"null均值 {nm:.2f} ± {nsd:.2f}  |  z={z:.3f}  双尾p={p_two:.4f}")
verdict = "显著偏热" if (p_two < 0.05 and z > 2) else ("弱显著偏热" if p_two < 0.10 and z > 1 else "≈随机")
print("判定:", verdict)

# ---- Top-k 成本召回阶梯 (最近12个非重叠块的 s5 池) ----
print()
print("=== Top-k 成本-召回阶梯 (最近12块 s5 遗留池, 按遗留频次排序) ===")
recent12 = [sorted(v, key=lambda x: x[0]) for v in blocks.items() if False]  # placeholder
nonoverlap = []
dp = drawn_pts
n_no = len(dp) // 5
for i in range(max(0, n_no - 12), n_no):
    nonoverlap.append(dp[len(dp) - (n_no - i) * 5: len(dp) - (n_no - i - 1) * 5])
ks = (5, 8, 10, 12, 15, 20)
agg = {k: [0, 0, 0, 0] for k in ks}  # hits_k, k_total, any_hit_cycles, recall_den
pool_hit_balls_total = 0
for items5 in nonoverlap:
    ev = evaluate_cycle(items5, draws)
    s5 = ev["steps"][4]
    res = s5["incoming_opened"] + s5["incoming_still_unopened"]
    freq = Counter()
    for r in res:
        for x in r["balls"]:
            freq[x] += 1
    dset = set(s5["draw_numbers"])
    ranked = [b for b, _ in sorted(freq.items(), key=lambda x: (-x[1], x[0]))]
    caught = set(s5["incoming_unique_ball_hits"])
    pool_hit_balls_total += len(caught)
    for k in ks:
        topk = set(ranked[:k])
        hk = len(topk & dset)
        agg[k][0] += hk
        agg[k][1] += k
        agg[k][2] += 1 if hk > 0 else 0
        agg[k][3] += len(caught)
n_cyc = len(nonoverlap)
print(f"{'k':>4} | {'命中球/投入':>10} | {'单码精度':>8} | {'Lift':>6} | {'≥1中块占比':>10}")
for k in ks:
    hk, kt, anyc, _ = agg[k]
    prec = hk / kt
    print(f"{k:>4} | {hk}/{kt:>6} | {prec:.4f} | {prec/BALL_1_BASE:.3f}x | {anyc/n_cyc*100:.1f}%")
print(f"参考: 全池去重号码平均 {pool_hit_balls_total/n_cyc:.1f} 码/块 被命中")
