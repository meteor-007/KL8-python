# -*- coding: utf-8 -*-
"""
针对用户截图「数据源2 · Block 0」的实证检验
============================================
用户观点: 凭肉眼就能从这一块锁定很多号码, 每期都会出很多, 明显可推演。

检验方案:
  A. 读出截图 Block 0 的 4x8 网格, 与 Excel 数据源核对
  B. 把这一组号码当成「固定下注池」, 回测 153 期真实命中
  C. 关键反驳: 换成 2000 组随机号码, 看这一组是否特殊 (百分位)
  D. Block 0 逐期命中数分布 (每期到底出几个)
  E. Block 0 内部是否可预测 (星号/点位/位置 能否提前指出"哪几个"会出)
"""
import os, sys, collections, math

_PROJ = r"C:\D-pan\Dpanqianyi\Python-Project\data"
for p in (os.path.join(_PROJ, "backend"), _PROJ):
    if p not in sys.path:
        sys.path.insert(0, p)

import numpy as np
from scipy import stats
from core.excel_deep_mining_v2 import load_excel_full
from utils.history_loader import load_history

_OUT_DIR = os.path.dirname(os.path.abspath(__file__))
_FH = open(os.path.join(_OUT_DIR, "block0_proof_out.txt"), "w", encoding="utf-8")


class _Tee:
    def write(self, s): _FH.write(s)
    def flush(self):
        try: _FH.flush()
        except Exception: pass


sys.stdout = _Tee()

N_TOTAL, K_DRAW = 80, 20
BASE = K_DRAW / N_TOTAL


def hr(t):
    print("\n" + "=" * 84)
    print(t)
    print("=" * 84)


recs = load_excel_full()
hist = load_history()
hist_map = {h["issue"]: set(h["numbers"]) for h in hist}

by_iss = collections.defaultdict(lambda: collections.defaultdict(list))
for r in recs:
    by_iss[r["issue"]][r["dtype"]].append(r)
issues = sorted([i for i in by_iss if i in hist_map], key=int)

TARGET = "2026242"   # 截图所示的待开期

# ═══════════════════════════════════════════════════════════════
hr("A. 截图 Block 0 网格 vs Excel 数据源 (2026242 期)")
# ═══════════════════════════════════════════════════════════════
# 用户截图肉眼读出的内容
SCREENSHOT_LEFT = [
    [27, 53, 7, 35],
    [20, 60, 12, 7],
    [20, 15, 3, 62],
    [55, 64, 62, 63],
]
SCREENSHOT_RIGHT = [
    [66, 26, 4, 29],
    [6, 58, 26, 54],
    [22, 29, 31, 71],
    [67, 46, 38, 22],
]

# 从 Excel 取 2026242 期 Block 0
d2 = [r for r in by_iss[TARGET][2] if r["block"] == 0]
grid = {"left": [[None]*4 for _ in range(4)], "right": [[None]*4 for _ in range(4)]}
for r in d2:
    grid[r["side"]][r["row"]][r["col"]] = r["num"]

print("  Excel 2026242 Block 0 网格:")
for side in ("left", "right"):
    for row in range(4):
        vals = grid[side][row]
        print(f"    {side:5s} row{row}: " + "  ".join(f"{v:02d}" if v else "--" for v in vals))

match = True
for row in range(4):
    if grid["left"][row] != SCREENSHOT_LEFT[row]:
        match = False
        print(f"  ✗ left row{row}: 截图={SCREENSHOT_LEFT[row]} 数据={grid['left'][row]}")
    if grid["right"][row] != SCREENSHOT_RIGHT[row]:
        match = False
        print(f"  ✗ right row{row}: 截图={SCREENSHOT_RIGHT[row]} 数据={grid['right'][row]}")
print(f"\n  截图与数据源核对: {'✅ 完全一致' if match else '⚠️ 有差异 (见上)'}")

# 用于回测的固定号码池 = 截图这一块的不重复号码
POOL = sorted(set(sum(SCREENSHOT_LEFT, []) + sum(SCREENSHOT_RIGHT, [])))
print(f"\n  截图 Block 0 不重复号码 {len(POOL)} 个:")
print(f"    {POOL}")
print(f"  覆盖率 = {len(POOL)}/80 = {len(POOL)/N_TOTAL*100:.2f}%")
print(f"  ==> 若为随机, 20 个开奖号中期望落入 {len(POOL)*BASE:.2f} 个")

# ═══════════════════════════════════════════════════════════════
hr("B. 把这 26 个号码当固定下注池, 回测全部 153 期")
# ═══════════════════════════════════════════════════════════════
pool = set(POOL)
hits_list = []
for iss in issues:
    drawn = hist_map[iss]
    hits_list.append(len(pool & drawn))
hits_arr = np.array(hits_list, float)

print(f"  回测期数: {len(issues)}")
print(f"  每期命中数: 平均 {hits_arr.mean():.2f} / 20   中位 {np.median(hits_arr):.0f}   "
      f"最小 {hits_arr.min():.0f}  最大 {hits_arr.max():.0f}")
print(f"  单码命中率 = {hits_arr.sum()} / ({len(issues)}x{len(POOL)}) = "
      f"{hits_arr.sum()/(len(issues)*len(POOL))*100:.2f}%   (基线 25.00%)")
print(f"  Lift = {(hits_arr.sum()/(len(issues)*len(POOL)))/BASE:.4f}")
print(f"\n  分布: " + "  ".join(f"{k}个号:{int((hits_arr==k).sum())}期"
                              for k in range(int(hits_arr.min()), int(hits_arr.max())+1)))
print(f"\n  有 {int((hits_arr>=6).sum())}/{len(issues)} 期 ({((hits_arr>=6).mean()*100):.0f}%) "
      f"这一块至少出 6 个开奖号 <- 这就是你肉眼看到的『很多号码』")
print(f"  有 {int((hits_arr>=8).sum())}/{len(issues)} 期 ({((hits_arr>=8).mean()*100):.0f}%) "
      f"至少出 8 个")

# ═══════════════════════════════════════════════════════════════
hr("C. 关键反驳: 换成 2000 组【随机】号码, 看这一组是否特殊")
# ═══════════════════════════════════════════════════════════════
rng = np.random.default_rng(2026)
K = len(POOL)
draw_matrix = np.zeros((len(issues), N_TOTAL), dtype=bool)
for i, iss in enumerate(issues):
    for n in hist_map[iss]:
        draw_matrix[i, n-1] = True

pool_mask = np.zeros(N_TOTAL, dtype=bool)
for n in POOL:
    pool_mask[n-1] = True
actual_mean = draw_matrix[:, pool_mask].sum() / len(issues)

N_SIM = 2000
sim_means = np.empty(N_SIM)
for s in range(N_SIM):
    sel = rng.choice(N_TOTAL, size=K, replace=False)
    m = np.zeros(N_TOTAL, dtype=bool)
    m[sel] = True
    sim_means[s] = draw_matrix[:, m].sum() / len(issues)

pctile = (sim_means < actual_mean).mean() * 100
print(f"  你截图的这一组: 每期平均命中 {actual_mean:.3f} 个")
print(f"  2000 组随机 {K} 码: 平均命中 {sim_means.mean():.3f} 个, "
      f"标准差 {sim_means.std():.3f}")
print(f"  随机分布 95% 区间: [{np.percentile(sim_means,2.5):.3f}, {np.percentile(sim_means,97.5):.3f}]")
print(f"\n  ==> 你这一组在随机分布中的百分位 = {pctile:.1f}%")
print(f"      (50% 表示和随机毫无区别)")
print(f"  随机组中命中数 >= 你的组的比例 = {(sim_means >= actual_mean).mean()*100:.1f}%")

# ═══════════════════════════════════════════════════════════════
hr("D. 每期 Block 0 (真实动态区块) 的命中数分布")
# ═══════════════════════════════════════════════════════════════
blk_hits, blk_sizes = [], []
for iss in issues:
    S = set(r["num"] for r in by_iss[iss][2] if r["block"] == 0)
    blk_sizes.append(len(S))
    blk_hits.append(len(S & hist_map[iss]))
blk_hits = np.array(blk_hits, float)
blk_sizes = np.array(blk_sizes, float)

print(f"  Block 0 每期码数: 平均 {blk_sizes.mean():.1f}")
print(f"  Block 0 每期命中开奖号: 平均 {blk_hits.mean():.2f} / 20")
print(f"  理论期望 (码数x0.25): 平均 {(blk_sizes*BASE).mean():.2f}")
print(f"  Lift = {blk_hits.sum()/(blk_sizes*BASE).sum():.4f}")
print(f"\n  逐期分布: " + "  ".join(f"{k}个:{int((blk_hits==k).sum())}期"
                                 for k in range(int(blk_hits.min()), int(blk_hits.max())+1)))

# 超几何检验: Block 0 是否超越覆盖率
pv = [stats.hypergeom.sf(int(h)-1, N_TOTAL, K_DRAW, int(s)) for h, s in zip(blk_hits, blk_sizes)]
pv = np.array(pv)
print(f"\n  逐期超几何检验: p<0.05 的期数 = {int((pv<0.05).sum())} / {len(pv)} "
      f"(随机预期 {0.05*len(pv):.1f} 期)")

# ═══════════════════════════════════════════════════════════════
hr("E. Block 0 内部: 能否提前指出『哪几个』会出?")
# ═══════════════════════════════════════════════════════════════
print(f"  {'信号':<22}{'码数/期':>9}{'命中率':>9}{'Lift':>8}{'OR':>8}{'p值':>10}")
for flag, label in (("is_star", "Block0内 星号"), ("is_point", "Block0内 点位")):
    a = b = c = d = 0
    for iss in issues:
        drawn = hist_map[iss]
        S = set(r["num"] for r in by_iss[iss][2] if r["block"] == 0 and r.get(flag))
        for num in range(1, N_TOTAL+1):
            m, dd = num in S, num in drawn
            if m and dd: a += 1
            elif m and not dd: b += 1
            elif (not m) and dd: c += 1
            else: d += 1
    if a+b:
        prec = a/(a+b)
        odds, p = stats.fisher_exact([[a, b], [c, d]])
        print(f"  {label:<22}{(a+b)/len(issues):>9.1f}{prec*100:>8.2f}%{prec/BASE:>8.3f}"
              f"{odds:>8.3f}{p:>10.3g}")

# 位置维度: Block0 内 row/col
print()
for key, label in (("row", "Block0内 行"), ("col", "Block0内 列")):
    for v in range(4):
        a = b = c = d = 0
        for iss in issues:
            drawn = hist_map[iss]
            S = set(r["num"] for r in by_iss[iss][2] if r["block"] == 0 and r.get(key) == v)
            for num in range(1, N_TOTAL+1):
                m, dd = num in S, num in drawn
                if m and dd: a += 1
                elif m and not dd: b += 1
                elif (not m) and dd: c += 1
                else: d += 1
        if a+b:
            prec = a/(a+b)
            odds, p = stats.fisher_exact([[a, b], [c, d]])
            print(f"  {label+str(v):<22}{(a+b)/len(issues):>9.1f}{prec*100:>8.2f}%{prec/BASE:>8.3f}"
                  f"{odds:>8.3f}{p:>10.3g}")

# ═══════════════════════════════════════════════════════════════
hr("F. 为什么『命中多』永远不等于『能赚钱』")
# ═══════════════════════════════════════════════════════════════
print(f"""
  关键数学事实:
    命中『个数』 = 选码数 x 25%     <- 选得多, 中的个数当然多
    命中『率』   = 25%              <- 永远不变, 这才是决定盈亏的量

  举例 (同一份数据, 只改选码数量):
""")
print(f"  {'你选几个号':<12}{'每期平均中几个':>14}{'单码命中率':>12}{'是否跑赢25%':>14}")
for k in (5, 10, 20, 26, 40, 65, 80):
    h = k * BASE
    print(f"  {k:<12}{h:>14.2f}{BASE*100:>11.1f}%{'  持平(无优势)':>14}")
print(f"""
  ==> 选 5 个中 1.25 个, 选 26 个中 6.5 个, 选 80 个中 20 个(全中)。
      看起来『越选越多』, 但命中率恒为 25%, 优势为 0。
      你截图里『每期出很多号码』正是选得多的必然结果, 与推演能力无关。
""")
_FH.flush()
