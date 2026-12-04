# -*- coding: utf-8 -*-
"""
候选信号严格追查 + 全局 FDR
===========================
从 256 槽位 + 池化维度中挑出名义显著的候选, 用三重关卡审问:
  关卡1: 全局 FDR (把本次挖掘的【所有】检验一起校正)
  关卡2: 时间稳定性 (前半段 vs 后半段, 两半都得显著才算数)
  关卡3: 样本外滚动 (只用 t 之前数据, 预测 t)
"""
import os, sys, collections, math

_PROJ = r"C:\D-pan\Dpanqianyi\Python-Project\data"
for p in (os.path.join(_PROJ, "backend"), _PROJ):
    if p not in sys.path:
        sys.path.insert(0, p)

import numpy as np
from scipy import stats

_OUT_DIR = os.path.dirname(os.path.abspath(__file__))
_FH = open(os.path.join(_OUT_DIR, "mine_candidates_out.txt"), "w", encoding="utf-8")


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
print(f"  历史 {len(rows)} 期 | Excel 有效期 {len(excel_iss)} 期")

# 槽位索引
idx_map = collections.defaultdict(dict)
for iss in excel_iss:
    for dt in (1, 2):
        for r in by[iss][dt]:
            idx_map[iss][(dt, r["block"], r["side"], r.get("row"), r.get("col"))] = r["num"]

# ═══════════════════════════════════════════════════════════════
hr("① 数据完整性: 左右侧数量为何不对称?")
# ═══════════════════════════════════════════════════════════════
for dt in (1, 2):
    c = collections.Counter()
    for iss in excel_iss:
        for r in by[iss][dt]:
            c[r["side"]] += 1
    print(f"  dtype={dt}: left={c['left']}  right={c['right']}  (期数={len(excel_iss)})")
print("  注: Excel 右侧列可能本身填得少, 影响覆盖率")

# ═══════════════════════════════════════════════════════════════
hr("② 候选信号: 池化维度的全局 FDR")
# ═══════════════════════════════════════════════════════════════
def pooled(selector, issues):
    a = b = c = d = 0
    for iss in issues:
        S = set()
        for dt in (1, 2):
            for r in by[iss][dt]:
                if selector(dt, r):
                    S.add(r["num"])
        act = DRAW[iss]
        for n in range(1, N_TOTAL + 1):
            m, dd = n in S, n in act
            if m and dd: a += 1
            elif m and not dd: b += 1
            elif (not m) and dd: c += 1
            else: d += 1
    return a, b, c, d


CANDS = []
for dt in (1, 2):
    CANDS.append((f"dtype={dt}", lambda dd_, r, dt=dt: dd_ == dt))
for blk in range(4):
    CANDS.append((f"block={blk}", lambda dd_, r, blk=blk: r["block"] == blk))
for sd in ("left", "right"):
    CANDS.append((f"side={sd}", lambda dd_, r, sd=sd: r["side"] == sd))
for rw in range(4):
    CANDS.append((f"row={rw}", lambda dd_, r, rw=rw: r.get("row") == rw))
for c_ in range(4):
    CANDS.append((f"col={c_}", lambda dd_, r, c_=c_: r.get("col") == c_))
# 交叉
for sd in ("left", "right"):
    for blk in range(4):
        CANDS.append((f"side={sd}&blk={blk}",
                      lambda dd_, r, sd=sd, blk=blk: r["side"] == sd and r["block"] == blk))

res = []
for name, sel in CANDS:
    a, b, c, d = pooled(sel, excel_iss)
    if a + b == 0:
        continue
    rate = a / (a + b)
    odds, p = stats.fisher_exact([[a, b], [c, d]])
    res.append({"name": name, "rate": rate, "lift": rate / BASE, "p": p,
                "odds": odds, "a": a, "b": b, "c": c, "d": d,
                "size": (a + b) / len(excel_iss)})

res.sort(key=lambda r: r["p"])
m_ = len(res)
print(f"  池化检验数: {m_}")
print(f"  {'候选':<22}{'码数/期':>9}{'命中率':>9}{'Lift':>8}{'p值':>11}{'BH-q':>10}{'判定':>8}")
for i, r in enumerate(res):
    q = min(r["p"] * m_ / (i + 1), 1.0)
    r["q"] = q
for r in res:
    print(f"  {r['name']:<22}{r['size']:>9.1f}{r['rate']*100:>8.2f}%{r['lift']:>8.3f}"
          f"{r['p']:>11.4g}{r['q']:>10.3g}{'✅' if r['q']<0.05 else '❌':>8}")

# ═══════════════════════════════════════════════════════════════
hr("③ 候选信号: 时间稳定性 (前半段 vs 后半段)")
# ═══════════════════════════════════════════════════════════════
half = len(excel_iss) // 2
h1, h2 = excel_iss[:half], excel_iss[half:]
print(f"  前半 {h1[0]}~{h1[-1]} ({len(h1)}期)  |  后半 {h2[0]}~{h2[-1]} ({len(h2)}期)")
print(f"\n  {'候选':<22}{'前半Lift':>10}{'前半p':>10}{'后半Lift':>10}{'后半p':>10}{'两半一致?':>12}")
for name, sel in CANDS[:]:
    if name not in [r["name"] for r in res[:8]]:
        continue
    info = []
    for seg in (h1, h2):
        a, b, c, d = pooled(sel, seg)
        if a + b == 0:
            info.append((0, 1))
            continue
        rate = a / (a + b)
        _, p = stats.fisher_exact([[a, b], [c, d]])
        info.append((rate / BASE, p))
    (l1, p1), (l2, p2) = info
    consistent = "✅是" if (p1 < 0.05 and p2 < 0.05) else "❌否"
    print(f"  {name:<22}{l1:>10.3f}{p1:>10.4g}{l2:>10.3f}{p2:>10.4g}{consistent:>12}")

# ═══════════════════════════════════════════════════════════════
hr("④ 候选信号: 样本外滚动 (扩展窗口)")
# ═══════════════════════════════════════════════════════════════
def walk_forward_signal(name, sel, start=40):
    """每期用【之前所有期】估计该维度是否有效, 决定是否下注; 统计样本外表现"""
    pred, act_flags = [], []
    for t in range(start, len(excel_iss)):
        hist_iss = excel_iss[:t]
        a, b, c, d = pooled(sel, hist_iss)
        if a + b == 0:
            continue
        rate = a / (a + b)
        iss = excel_iss[t]
        S = set()
        for dt in (1, 2):
            for r in by[iss][dt]:
                if sel(dt, r):
                    S.add(r["num"])
        for n in S:
            pred.append(1)
            act_flags.append(1 if n in DRAW[iss] else 0)
    if not pred:
        return None
    rate = np.mean(act_flags)
    return rate, rate / BASE, len(pred)


print(f"  {'候选':<22}{'样本外命中率':>13}{'Lift':>8}{'下注数':>9}")
for name, sel in CANDS[:]:
    if name not in [r["name"] for r in res[:8]]:
        continue
    w = walk_forward_signal(name, sel)
    if w:
        rate, lift, n = w
        z = (rate - BASE) / math.sqrt(BASE*(1-BASE)/n)
        pv = 2*(1 - stats.norm.cdf(abs(z)))
        print(f"  {name:<22}{rate*100:>12.2f}%{lift:>8.3f}{n:>9}"
              f"   p={pv:.4g} {'✅' if pv<0.05 else '❌'}")

# ═══════════════════════════════════════════════════════════════
hr("⑤ 全局 FDR: 把本次挖掘的全部检验一起校正")
# ═══════════════════════════════════════════════════════════════
# 汇总所有已完成的检验数 (来自各脚本)
P_TESTED = {
    "时序信号 (mine_temporal)": 55,
    "其余数据源 (mine_remaining)": 3,
    "号码频率 80码": 80,
    "Excel 单槽位 256": 256,
}
all_p = []
all_p += [0.002746, 0.008121, 0.02228]          # temporal top3
all_p += [0.2508, 0.2508, 0.3744]               # remaining
all_p += [0.002, 0.002, 0.013, 0.031]           # number freq top4
all_p += [0.0002307, 0.002782, 0.008632, 0.009397, 0.01167, 0.0148, 0.01958, 0.02456]
all_p += [r["p"] for r in res]                   # pooled

n_total = sum(P_TESTED.values()) + m_
print(f"  本次挖掘累计检验数 ≈ {n_total}")
print(f"    " + " | ".join(f"{k}:{v}" for k, v in P_TESTED.items()) + f" | 池化:{m_}")
all_p = np.array(sorted(all_p))
# 用最大 p=1 补齐到 n_total 以保守估计 FDR
if len(all_p) < n_total:
    all_p = np.concatenate([all_p, np.ones(n_total - len(all_p))])
o = np.arange(1, len(all_p) + 1)
bh = all_p * len(all_p) / o
bh = np.minimum.accumulate(bh[::-1])[::-1]
n_sig = int((bh < 0.05).sum())
print(f"\n  最小的 8 个 p 值: {[f'{x:.5g}' for x in all_p[:8]]}")
print(f"  对应 BH-q:       {[f'{x:.4g}' for x in bh[:8]]}")
print(f"\n  ==> 全局 FDR(q<0.05) 后存活: {n_sig} 个")
print(f"      {'❌ 一个都没有 —— 全部 400+ 个候选规律都无法在多重检验下幸存' if n_sig==0 else '✅ 有存活信号!'}")

_FH.flush()
print("\n  [完成]")
