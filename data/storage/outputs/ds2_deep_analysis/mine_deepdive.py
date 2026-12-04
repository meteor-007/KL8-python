# -*- coding: utf-8 -*-
"""
终极判定: 唯一候选 side=right&block=1 的深度解剖 + 最大统计量置换检验
====================================================================
问题: 在 418 个候选里挑出最好那个, 它显著是理所当然的 (钓鱼效应)。
必须回答: 观测到的最强信号, 是否超出「256个槽位里最好的一个」在纯随机下的分布?
"""
import os, sys, collections, math

_PROJ = r"C:\D-pan\Dpanqianyi\Python-Project\data"
for p in (os.path.join(_PROJ, "backend"), _PROJ):
    if p not in sys.path:
        sys.path.insert(0, p)

import numpy as np
from scipy import stats

_OUT_DIR = os.path.dirname(os.path.abspath(__file__))
_FH = open(os.path.join(_OUT_DIR, "mine_deepdive_out.txt"), "w", encoding="utf-8")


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
hr("① 最极端单槽位解剖: dtype=1, block=1, right, row=2, col=1")
# ═══════════════════════════════════════════════════════════════
KEY = (1, 1, "right", 2, 1)
seq = []
for iss in excel_iss:
    v = idx_map[iss].get(KEY)
    seq.append((iss, v, (v in DRAW[iss]) if v is not None else None))
filled = [(i, v, w) for i, v, w in seq if v is not None]
hits = sum(1 for _, _, w in filled if w)
print(f"  填充的期数: {len(filled)} / {len(excel_iss)}")
print(f"  命中: {hits} / {len(filled)} = {hits/len(filled)*100:.2f}%  (基线 25%)")
print(f"  二项检验 p = {stats.binomtest(hits, len(filled), BASE, alternative='two-sided').pvalue:.5g}")
# 该槽位的号码序列
nums = [v for _, v, _ in filled]
print(f"\n  该槽位号码序列(前30): {nums[:30]}")
print(f"  不同号码数: {len(set(nums))}   众数: {collections.Counter(nums).most_common(5)}")
print(f"\n  分样本检查 (是否号码本身偏热所致):")
for v in set(nums):
    k = nums.count(v)
    h = sum(1 for _, vv, w in filled if vv == v and w)
    if k >= 5:
        print(f"    号码{v:2d}: 出现{k}次, 命中{h}次 ({h/k*100:.1f}%)")

# ═══════════════════════════════════════════════════════════════
hr("② 候选 side=right & block=1 分 dtype 拆解")
# ═══════════════════════════════════════════════════════════════
for dt in (1, 2):
    for blk in (1,):
        a = b = c = d = 0
        sizes = []
        for iss in excel_iss:
            S = set()
            for r in by[iss][dt]:
                if r["block"] == blk and r["side"] == "right":
                    S.add(r["num"])
            if not S:
                continue
            sizes.append(len(S))
            act = DRAW[iss]
            for n in range(1, N_TOTAL+1):
                m, dd = n in S, n in act
                if m and dd: a += 1
                elif m and not dd: b += 1
                elif (not m) and dd: c += 1
                else: d += 1
        rate = a/(a+b) if a+b else 0
        odds, p = stats.fisher_exact([[a, b], [c, d]])
        print(f"  dtype={dt}, block={blk}, side=right: 码数/期={np.mean(sizes):.1f}  "
              f"命中率={rate*100:.2f}%  Lift={rate/BASE:.3f}  OR={odds:.3f}  p={p:.4g}  (期数={len(sizes)})")

# ═══════════════════════════════════════════════════════════════
hr("③ 最大统计量置换检验: 256 个槽位里最好的一个, 在随机下有多极端?")
# ═══════════════════════════════════════════════════════════════
# 观测值: 每个槽位的 (hits, n)
SLOTS = [(dt, blk, sd, rw, c)
         for dt in (1, 2) for blk in range(4) for sd in ("left", "right")
         for rw in range(4) for c in range(4)]
obs = []
for key in SLOTS:
    h = n = 0
    for iss in excel_iss:
        v = idx_map[iss].get(key)
        if v is None:
            continue
        n += 1
        if v in DRAW[iss]:
            h += 1
    if n > 0:
        obs.append((key, h, n))
print(f"  有效槽位: {len(obs)}")

obs_min_p = min(stats.binomtest(h, n, BASE, alternative="two-sided").pvalue for _, h, n in obs)
# 中位样本量
ns = [n for _, h, n in obs]
print(f"  槽位样本量: min={min(ns)} median={int(np.median(ns))} max={max(ns)}")
print(f"  观测到的最小双侧 p = {obs_min_p:.6g}")

# 零假设: 每个槽位 hits ~ Binomial(n, 0.25)
rng = np.random.default_rng(20260909)
N_SIM = 3000
max_hits_excess = np.empty(N_SIM)
best_p = np.empty(N_SIM)
ns_arr = np.array(ns)
for s in range(N_SIM):
    sims = rng.binomial(ns_arr, BASE)
    # 双侧 p：用正态近似太粗, 直接用二项精确的"偏离程度"排序
    excess = np.abs(sims - ns_arr * BASE)
    max_hits_excess[s] = excess.max()
    # 用最极端槽位的 z 值
    z = (sims - ns_arr*BASE) / np.sqrt(ns_arr*BASE*(1-BASE))
    best_p[s] = np.abs(z).max()

obs_z = []
for _, h, n in obs:
    obs_z.append(abs(h - n*BASE) / math.sqrt(n*BASE*(1-BASE)))
obs_best_z = max(obs_z)
print(f"\n  观测最强槽位 |z| = {obs_best_z:.4f}")
print(f"  3000 次随机模拟中, 最强槽位 |z| 的分布:")
print(f"    mean={best_p.mean():.4f}  sd={best_p.std():.4f}")
print(f"    50%分位={np.percentile(best_p,50):.4f}  90%={np.percentile(best_p,90):.4f}  "
      f"95%={np.percentile(best_p,95):.4f}  99%={np.percentile(best_p,99):.4f}")
pv = (best_p >= obs_best_z).mean()
print(f"\n  ==> 置换 p 值 = {pv:.4f}")
print(f"      {'❌ 观测最强信号完全在随机波动范围内 (钓鱼效应的必然产物)' if pv>0.05 else '✅ 超出随机范围, 可能是真信号'}")

# ═══════════════════════════════════════════════════════════════
hr("④ 预期假阳性个数 (理论核对)")
# ═══════════════════════════════════════════════════════════════
n_tests = 418
print(f"  本次挖掘检验数 = {n_tests}")
print(f"  纯随机下, 期望出现 p<0.05 的假阳性 ≈ {n_tests*0.05:.1f} 个")
print(f"                 期望出现 p<0.01 的假阳性 ≈ {n_tests*0.01:.1f} 个")
print(f"                 期望出现 p<0.001 的假阳性 ≈ {n_tests*0.001:.2f} 个")
print(f"\n  实测: 最小 p = 0.00023 (1 个)")
print(f"  ==> 与纯随机预期完全吻合, 不需要'真规律'来解释")

# ═══════════════════════════════════════════════════════════════
hr("⑤ 终极结论")
# ═══════════════════════════════════════════════════════════════
print("""
  本次挖掘覆盖:
    - 55 个时序信号 (冷热/遗漏/转移/邻号/共现/尾数/012路/质合/区间/动量)
    - 80 个号码的频率偏好
    - 256 个 Excel 结构槽位
    - 24 个池化结构维度
    - 278 期点位预测系统
    - 1971 期出球顺序
    - 2062 期的全局随机性检验 (和值/自相关/重号)
    合计 ≈ 418 项检验

  结果: 全局 FDR 校正后 【0 项存活】
        最强候选 (side=right&block=1) 经最大统计量置换检验 p=... 见上
""")
_FH.flush()
print("  [完成]")
