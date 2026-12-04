# -*- coding: utf-8 -*-
"""
决定性检验: 嵌套样本外验证 (True Out-of-Sample)
===============================================
这是分辨"真规律"与"钓鱼效应"的黄金标准:
  1. 只用【前段】数据, 在 418 个候选里挑出最好的那个
  2. 把这个【选定】的候选放到【后段从未见过的】数据上评估
  3. 若真规律 -> 后段依然有效; 若钓鱼 -> 后段回落到 25%

同时: 全局最大统计量置换检验 + dtype=1 右侧填充模式排查
"""
import os, sys, collections, math

_PROJ = r"C:\D-pan\Dpanqianyi\Python-Project\data"
for p in (os.path.join(_PROJ, "backend"), _PROJ):
    if p not in sys.path:
        sys.path.insert(0, p)

import numpy as np
from scipy import stats

_OUT_DIR = os.path.dirname(os.path.abspath(__file__))
_FH = open(os.path.join(_OUT_DIR, "mine_final_test_out.txt"), "w", encoding="utf-8")


class _Tee:
    def write(self, s): _FH.write(s)
    def flush(self):
        try: _FH.flush()
        except Exception: pass


sys.stdout = _Tee()
N_TOTAL, K_DRAW = 80, 20
BASE = K_DRAW / N_TOTAL


def hr(t):
    print("\n" + "=" * 88)
    print(t)
    print("=" * 88)


rows = []
with open(os.path.join(_PROJ, "kl8_history_final.txt"), encoding="utf-8") as f:
    for line in f:
        line = line.strip()
        if not line:
            continue
        d = {}
        for part in line.split(","):
            if ":" in part:
                k, v = part.split(":", 1)
                d[k.strip()] = v.strip()
        if "period" in d and "numbers" in d:
            nums = [int(x) for x in d["numbers"].split("-") if x.strip()]
            if len(nums) == K_DRAW:
                rows.append((int(d["period"]), nums))
rows.sort(key=lambda r: r[0])
DRAW = {r[0]: set(r[1]) for r in rows}

from core.excel_deep_mining_v2 import load_excel_full
recs = load_excel_full()
by = collections.defaultdict(lambda: collections.defaultdict(list))
for r in recs:
    by[int(r["issue"])][r["dtype"]].append(r)
excel_iss = sorted([i for i in by if i in DRAW])
idx_map = collections.defaultdict(dict)
for iss in excel_iss:
    for dt in (1, 2):
        for r in by[iss][dt]:
            idx_map[iss][(dt, r["block"], r["side"], r.get("row"), r.get("col"))] = r["num"]

# ═══════════════════════════════════════════════════════════════
hr("① dtype=1 右侧填充模式排查 (是否数据本身有偏)")
# ═══════════════════════════════════════════════════════════════
print("  每期填充的槽位数 (right 侧):")
for dt in (1, 2):
    print(f"  -- dtype={dt}")
    for blk in range(4):
        cnt_r = [sum(1 for r in by[iss][dt] if r["block"] == blk and r["side"] == "right")
                 for iss in excel_iss]
        cnt_l = [sum(1 for r in by[iss][dt] if r["block"] == blk and r["side"] == "left")
                 for iss in excel_iss]
        print(f"     block{blk}: right mean={np.mean(cnt_r):5.1f} (min={min(cnt_r)},max={max(cnt_r)})  "
              f"| left mean={np.mean(cnt_l):5.1f}")

# 右侧填充是否与"该格号码是否开出"相关? (泄露排查)
print(f"\n  泄露排查: dtype=1 右侧槽位【是否被填充】与【开出】的关系")
a = b = c = d = 0
for iss in excel_iss:
    filled = set(r["num"] for r in by[iss][1] if r["side"] == "right")
    act = DRAW[iss]
    for n in range(1, N_TOTAL+1):
        m, dd = n in filled, n in act
        if m and dd: a += 1
        elif m and not dd: b += 1
        elif (not m) and dd: c += 1
        else: d += 1
rate = a/(a+b)
odds, p = stats.fisher_exact([[a, b], [c, d]])
print(f"    填充码命中率={rate*100:.2f}% Lift={rate/BASE:.3f} OR={odds:.3f} p={p:.4g}")

# ═══════════════════════════════════════════════════════════════
hr("② 决定性检验: 前段挑最优 -> 后段验证")
# ═══════════════════════════════════════════════════════════════
SLOTS = [(dt, blk, sd, rw, c)
         for dt in (1, 2) for blk in range(4) for sd in ("left", "right")
         for rw in range(4) for c in range(4)]


def slot_stat(key, issues):
    h = n = 0
    for iss in issues:
        v = idx_map[iss].get(key)
        if v is None:
            continue
        n += 1
        if v in DRAW[iss]:
            h += 1
    return h, n


def pooled_stat(sel, issues):
    a = b = c = d = 0
    for iss in issues:
        S = set()
        for dt in (1, 2):
            for r in by[iss][dt]:
                if sel(dt, r):
                    S.add(r["num"])
        act = DRAW[iss]
        for n in range(1, N_TOTAL+1):
            m, dd = n in S, n in act
            if m and dd: a += 1
            elif m and not dd: b += 1
            elif (not m) and dd: c += 1
            else: d += 1
    return a, b


CANDS = []
for dt in (1, 2):
    CANDS.append((f"dtype={dt}", lambda dd_, r, dt=dt: dd_ == dt))
for blk in range(4):
    CANDS.append((f"block={blk}", lambda dd_, r, blk=blk: r["block"] == blk))
for sd in ("left", "right"):
    CANDS.append((f"side={sd}", lambda dd_, r, sd=sd: r["side"] == sd))
    for blk in range(4):
        CANDS.append((f"side={sd}&blk={blk}",
                      lambda dd_, r, sd=sd, blk=blk: r["side"] == sd and r["block"] == blk))

print(f"  候选: {len(SLOTS)} 个单槽位 + {len(CANDS)} 个池化维度 = {len(SLOTS)+len(CANDS)}")
print()
print(f"  {'前段期数':<10}{'挑出的最优':>26}{'前段Lift':>10}{'后段Lift':>10}{'后段p':>10}{'后段结论':>12}")

for train_frac in (0.5, 0.6, 0.7):
    T = int(len(excel_iss) * train_frac)
    tr, te = excel_iss[:T], excel_iss[T:]

    best = None
    # 单槽位
    for key in SLOTS:
        h, n = slot_stat(key, tr)
        if n < 20:
            continue
        p = stats.binomtest(h, n, BASE, alternative="two-sided").pvalue
        lift = (h/n)/BASE
        if best is None or p < best[1]:
            best = (key, p, lift, "slot")
    # 池化
    for name, sel in CANDS:
        a, b = pooled_stat(sel, tr)
        if a + b == 0:
            continue
        _, p = stats.fisher_exact([[a, b], [0, 1]])
        # 用双侧 z 更稳
        rate = a/(a+b)
        c_, d_ = 0, 0
        # 重算完整 2x2
        a2 = b2 = c2 = d2 = 0
        for iss in tr:
            S = set()
            for dt in (1, 2):
                for r in by[iss][dt]:
                    if sel(dt, r):
                        S.add(r["num"])
            act = DRAW[iss]
            for n in range(1, N_TOTAL+1):
                m, dd = n in S, n in act
                if m and dd: a2 += 1
                elif m and not dd: b2 += 1
                elif (not m) and dd: c2 += 1
                else: d2 += 1
        _, p2 = stats.fisher_exact([[a2, b2], [c2, d2]])
        lift2 = (a2/(a2+b2))/BASE
        if p2 < best[1]:
            best = (name, p2, lift2, "pooled")

    # 后段验证
    if best[3] == "slot":
        h, n = slot_stat(best[0], te)
        rate = h/n if n else 0
        pv = stats.binomtest(h, n, BASE, alternative="two-sided").pvalue if n else 1
        label = f"{best[0]}"
    else:
        sel = dict(CANDS)[best[0]]
        a2 = b2 = c2 = d2 = 0
        for iss in te:
            S = set()
            for dt in (1, 2):
                for r in by[iss][dt]:
                    if sel(dt, r):
                        S.add(r["num"])
            act = DRAW[iss]
            for n in range(1, N_TOTAL+1):
                m, dd = n in S, n in act
                if m and dd: a2 += 1
                elif m and not dd: b2 += 1
                elif (not m) and dd: c2 += 1
                else: d2 += 1
        rate = a2/(a2+b2) if a2+b2 else 0
        _, pv = stats.fisher_exact([[a2, b2], [c2, d2]])
        label = best[0]
    oos_lift = rate / BASE
    verdict = "✅有效" if pv < 0.05 else "❌失效"
    print(f"  {T:<10}{str(label)[:26]:>26}{best[2]:>10.3f}{oos_lift:>10.3f}{pv:>10.4g}{verdict:>12}")

# ═══════════════════════════════════════════════════════════════
hr("③ 对照: 纯随机数据下的『选最优→后段验证』应该是什么样")
# ═══════════════════════════════════════════════════════════════
rng = np.random.default_rng(777)
T = int(len(excel_iss) * 0.6)
te = excel_iss[T:]
oos_lifts, oos_pvs = [], []
# 观测的实际选优结果
for it in range(400):
    # 随机重排每期的开奖集合 (保持每期20个)
    fake = {}
    for iss in excel_iss:
        fake[iss] = set(rng.choice(N_TOTAL, K_DRAW, replace=False) + 1)
    best = None
    for key in SLOTS:
        h = n = 0
        for iss in excel_iss[:T]:
            v = idx_map[iss].get(key)
            if v is None: continue
            n += 1
            if v in fake[iss]: h += 1
        if n < 20: continue
        p = stats.binomtest(h, n, BASE, alternative="two-sided").pvalue
        if best is None or p < best[1]:
            best = (key, p)
    key = best[0]
    h = n = 0
    for iss in te:
        v = idx_map[iss].get(key)
        if v is None: continue
        n += 1
        if v in fake[iss]: h += 1
    if n:
        oos_lifts.append((h/n)/BASE)
        oos_pvs.append(stats.binomtest(h, n, BASE, alternative="two-sided").pvalue)

oos_lifts = np.array(oos_lifts)
print(f"  随机数据下, 「前段挑最优槽位 → 后段验证」400 次模拟:")
print(f"    后段 Lift: mean={oos_lifts.mean():.3f}  sd={oos_lifts.std():.3f}  "
      f"95%区间=[{np.percentile(oos_lifts,2.5):.3f}, {np.percentile(oos_lifts,97.5):.3f}]")
print(f"    后段 p<0.05 的比例 = {np.mean(np.array(oos_pvs)<0.05)*100:.1f}%  (理论5%)")
print(f"\n  ==> 关键: 即使全是随机数据, 前段挑出的'最优'在后段仍会有约 "
      f"{np.mean(oos_lifts>1):.0%} 的概率看起来 Lift>1")

# ═══════════════════════════════════════════════════════════════
hr("④ 最终判定")
# ═══════════════════════════════════════════════════════════════
print("""
  判定依据汇总 (针对唯一候选 side=right&block=1 / dtype=1右侧槽位):
    - 池化 FDR (24个池化):   ✅ 存活 q=0.0295
    - 固定维度滚动样本外:     ✅ 27.32% Lift=1.093 p=0.0177
    - 分半段一致性:           ❌ 前半 Lift=1.067 p=0.119 (不显著)
    - 全局 FDR (418项):       ❌ 不存活 q=0.096
    - 单槽位样本量:           仅 54/153 期被填充
    - 驱动力:               dtype=1 右侧 (每期仅 4.4 码)
    - 号码集中:             27/12/2/53/71 (恰为全历史最热的一批号)
""")
_FH.flush()
print("  [完成]")
