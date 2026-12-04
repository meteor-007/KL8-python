# -*- coding: utf-8 -*-
"""
时序规律穷举挖掘 (全历史 2062 期)
==================================
框架: 每个信号 f(i) -> 第 i 期预测会开出的号码集合 (只用 i 之前的数据, 无泄露)
评价: 命中率 vs 25% 基线, Fisher 精确检验, 最后统一 FDR (Benjamini-Hochberg) 校正
"""
import os, sys, collections, math, json

_PROJ = r"C:\D-pan\Dpanqianyi\Python-Project\data"
for p in (os.path.join(_PROJ, "backend"), _PROJ):
    if p not in sys.path:
        sys.path.insert(0, p)

import numpy as np
from scipy import stats

_OUT_DIR = os.path.dirname(os.path.abspath(__file__))
_FH = open(os.path.join(_OUT_DIR, "mine_temporal_out.txt"), "w", encoding="utf-8")


class _Tee:
    def write(self, s): _FH.write(s)
    def flush(self):
        try: _FH.flush()
        except Exception: pass


sys.stdout = _Tee()

N_TOTAL, K_DRAW = 80, 20
BASE = K_DRAW / N_TOTAL


def hr(t):
    print("\n" + "=" * 86)
    print(t)
    print("=" * 86)


# ═══════════════════════════════════════════════════════════════
# 加载历史 (升序)
# ═══════════════════════════════════════════════════════════════
hist_path = os.path.join(_PROJ, "kl8_history_final.txt")
rows = []
with open(hist_path, encoding="utf-8") as f:
    for line in f:
        line = line.strip()
        if not line:
            continue
        d = {}
        for part in line.split(","):
            if ":" not in part:
                continue
            k, v = part.split(":", 1)
            d[k.strip()] = v.strip()
        if "period" in d and "numbers" in d:
            nums = [int(x) for x in d["numbers"].split("-") if x.strip()]
            if len(nums) == K_DRAW:
                rows.append((int(d["period"]), d.get("date", ""), nums))

rows.sort(key=lambda r: r[0])
ISSUES = np.array([r[0] for r in rows])
N = len(rows)
M = np.zeros((N, N_TOTAL), dtype=bool)
for i, (_, _, nums) in enumerate(rows):
    for n in nums:
        M[i, n-1] = True

print(f"  期数 N = {N}   区间 {ISSUES[0]} ~ {ISSUES[-1]}")
print(f"  每期开奖 {K_DRAW} 个, 总开奖 {M.sum()} 次, 单号出现率 = {M.mean():.4f}")

WARMUP = 60
print(f"  预热期 {WARMUP} 期, 可评估期数 = {N - WARMUP}")

# ═══════════════════════════════════════════════════════════════
# 通用评价器
# ═══════════════════════════════════════════════════════════════
RESULTS = []


def evaluate(name, signal_fn, note=""):
    a = b = c = d = 0
    n_used = 0
    set_sizes = []
    for i in range(WARMUP, N):
        S = signal_fn(i)
        if not S:
            continue
        n_used += 1
        set_sizes.append(len(S))
        for n in range(1, N_TOTAL + 1):
            m = n in S
            dd = M[i, n-1]
            if m and dd: a += 1
            elif m and not dd: b += 1
            elif (not m) and dd: c += 1
            else: d += 1
    if a + b == 0 or n_used == 0:
        return None
    rate = a / (a + b)
    odds, p = stats.fisher_exact([[a, b], [c, d]])
    rec = {"name": name, "a": a, "b": b, "c": c, "d": d,
           "rate": rate, "lift": rate / BASE, "odds": odds, "p": p,
           "mean_size": float(np.mean(set_sizes)), "n_periods": n_used, "note": note}
    RESULTS.append(rec)
    return rec


# ── 工具函数 ──
def window_counts(i, w):
    """第 i 期之前 w 期的号码出现次数"""
    lo = max(0, i - w)
    return M[lo:i].sum(axis=0)


def topk_by(vec, k, largest=True):
    order = np.argsort(-vec if largest else vec, kind="stable")
    return set(int(x) + 1 for x in order[:k])


def last_draw(i):
    return set(int(x) + 1 for x in np.where(M[i-1])[0])


def neighbors(nums, delta):
    s = set()
    for n in nums:
        v = n + delta
        if 1 <= v <= N_TOTAL:
            s.add(v)
    return s


# ═══════════════════════════════════════════════════════════════
hr("① 单号频率检验: 80 个号码自身是否有偏 (全历史)")
# ═══════════════════════════════════════════════════════════════
freq = M.sum(axis=0)
exp = N * BASE
# 二项检验
pv_num = np.array([stats.binomtest(int(f), N, BASE, alternative="two-sided").pvalue for f in freq])
order = np.argsort(pv_num)
print(f"  期望每号出现 {exp:.1f} 次; 实际 min={freq.min()} max={freq.max()} "
      f"mean={freq.mean():.1f} sd={freq.std():.1f}")
print(f"  理论 sd = {math.sqrt(N*BASE*(1-BASE)):.1f}")
print(f"\n  出现最多 Top5: " + ", ".join(f"{o+1}号({freq[o]}次,p={pv_num[o]:.3f})" for o in order[:5]))
print(f"  出现最少 Top5: " + ", ".join(f"{o+1}号({freq[o]}次,p={pv_num[o]:.3f})" for o in order[-5:]))
# BH-FDR
m_ = len(pv_num)
sorted_p = pv_num[order]
bh = sorted_p * m_ / np.arange(1, m_ + 1)
bh = np.minimum.accumulate(bh[::-1])[::-1]
n_sig = int((bh < 0.05).sum())
print(f"\n  FDR(q<0.05) 后显著的号码数: {n_sig} / 80")
print(f"  判定: {'存在号码偏好' if n_sig>0 else '❌ 80个号码完全均匀, 无任何号码偏热/偏冷'}")

# ═══════════════════════════════════════════════════════════════
hr("② 穷举时序信号 (每个信号独立样本外检验)")
# ═══════════════════════════════════════════════════════════════

# ---- A. 重号 / 邻号 / 同尾 ----
evaluate("A1 上期开奖号(重号)", lambda i: last_draw(i))
evaluate("A2 上期未开号(反重号)", lambda i: set(range(1, N_TOTAL+1)) - last_draw(i))
evaluate("A3 上期号码邻号±1", lambda i: neighbors(last_draw(i), 1))
evaluate("A4 上期号码邻号±2", lambda i: neighbors(last_draw(i), 2))
evaluate("A5 上期号码隔期号(前2期)", lambda i: last_draw(i-1) if i >= 1 else set())


def same_tail(i):
    tails = set(n % 10 for n in last_draw(i))
    return set(n for n in range(1, N_TOTAL+1) if n % 10 in tails)


evaluate("A6 上期同尾数号码", same_tail)

# ---- B. 冷热 (多窗口) ----
for w in (5, 10, 20, 30, 50, 100, 200):
    evaluate(f"B{w} 近{w}期热号Top20", lambda i, w=w: topk_by(window_counts(i, w), 20, True))
for w in (10, 30, 50, 100):
    evaluate(f"B{w}c 近{w}期冷号Top20", lambda i, w=w: topk_by(window_counts(i, w), 20, False))
for w in (10, 30, 50, 100):
    evaluate(f"B{w}t 近{w}期热号Top40", lambda i, w=w: topk_by(window_counts(i, w), 40, True))

# ---- C. 遗漏值 ----
def omission(i):
    om = np.zeros(N_TOTAL, dtype=int)
    for n in range(N_TOTAL):
        k = 0
        j = i - 1
        while j >= 0 and not M[j, n]:
            k += 1
            j -= 1
        om[n] = k
    return om


def max_omission_topk(i, k):
    om = omission(i)
    return set(int(x)+1 for x in np.argsort(-om, kind="stable")[:k])


def min_omission_topk(i, k):
    om = omission(i)
    return set(int(x)+1 for x in np.argsort(om, kind="stable")[:k])


for k in (10, 20, 30):
    evaluate(f"C{k} 遗漏最大Top{k}", lambda i, k=k: max_omission_topk(i, k))
for k in (10, 20):
    evaluate(f"C{k}i 遗漏最小Top{k}(刚开的)", lambda i, k=k: min_omission_topk(i, k))
for g in (3, 5, 8, 10, 15, 20):
    evaluate(f"Cg{g} 遗漏恰好{g}期", lambda i, g=g: set(
        int(x)+1 for x in np.where(omission(i) == g)[0]))

# ---- D. 尾数 (个位) ----
def tail_counts(i, w):
    c = np.zeros(10)
    lo = max(0, i - w)
    for t in range(10):
        idx = [n for n in range(1, N_TOTAL+1) if n % 10 == t]
        c[t] = M[lo:i][:, [x-1 for x in idx]].sum()
    return c


def hot_tails(i, w, k):
    c = tail_counts(i, w)
    ts = np.argsort(-c)[:k]
    return set(n for n in range(1, N_TOTAL+1) if n % 10 in set(int(x) for x in ts))


def cold_tails(i, w, k):
    c = tail_counts(i, w)
    ts = np.argsort(c)[:k]
    return set(n for n in range(1, N_TOTAL+1) if n % 10 in set(int(x) for x in ts))


for w in (10, 30, 50):
    evaluate(f"D{w} 近{w}期热尾数Top2(16码)", lambda i, w=w: hot_tails(i, w, 2))
    evaluate(f"D{w}c 近{w}期冷尾数Top2(16码)", lambda i, w=w: cold_tails(i, w, 2))

# ---- E. 012路 (mod 3) ----
def road_sets(i, w, hot=True):
    c = np.zeros(3)
    lo = max(0, i - w)
    for r in range(3):
        idx = [n for n in range(1, N_TOTAL+1) if n % 3 == r]
        c[r] = M[lo:i][:, [x-1 for x in idx]].sum()
    r = int(np.argmax(c) if hot else np.argmin(c))
    return set(n for n in range(1, N_TOTAL+1) if n % 3 == r)


for w in (10, 30, 50):
    evaluate(f"E{w} 近{w}期最热路(mod3)", lambda i, w=w: road_sets(i, w, True))
    evaluate(f"E{w}c 近{w}期最冷路(mod3)", lambda i, w=w: road_sets(i, w, False))

# ---- F. 质合 ----
PRIMES = {2,3,5,7,11,13,17,19,23,29,31,37,41,43,47,53,59,61,67,71,73,79}
COMPOS = set(n for n in range(2, N_TOTAL+1) if n not in PRIMES) | {1}
evaluate("F1 质数集(23码)", lambda i: set(PRIMES))
evaluate("F2 合数集(57码)", lambda i: set(COMPOS))


def hot_pc(i, w):
    c = np.zeros(2)
    lo = max(0, i - w)
    c[0] = M[lo:i][:, [x-1 for x in PRIMES]].sum()
    c[1] = M[lo:i][:, [x-1 for x in COMPOS]].sum()
    return set(PRIMES) if c[0] > c[1] else set(COMPOS)


for w in (10, 30):
    evaluate(f"F{w} 近{w}期热质合类", lambda i, w=w: hot_pc(i, w))

# ---- G. 8 区间 ----
def zone_hot(i, w, nzone=8):
    size = N_TOTAL // nzone
    c = np.zeros(nzone)
    lo = max(0, i - w)
    for z in range(nzone):
        idx = [n for n in range(z*size+1, min((z+1)*size, N_TOTAL)+1)]
        c[z] = M[lo:i][:, [x-1 for x in idx]].sum()
    z = int(np.argmax(c))
    return set(range(z*size+1, min((z+1)*size, N_TOTAL)+1))


for w in (10, 30):
    evaluate(f"G{w} 近{w}期最热区间(8区)", lambda i, w=w: zone_hot(i, w))

# ---- H. 共现跟随 (基于历史共现强度) ----
def cooccur_follow(i, topk=20, w=500):
    lo = max(0, i - w)
    sub = M[lo:i]
    if sub.sum() == 0:
        return set()
    last = last_draw(i)
    last_idx = [n-1 for n in last]
    # 与上期每个号的历史共现次数
    score = np.zeros(N_TOTAL)
    for li in last_idx:
        co = (sub & sub[:, li:li+1]).sum(axis=0)  # 与 li 同期的次数
        score += co
    score[list(last_idx)] = -1  # 排除自身
    return topk_by(score, topk, True)


for w in (200, 500, 1000):
    evaluate(f"H{w} 共现跟随Top20(窗口{w})", lambda i, w=w: cooccur_follow(i, 20, w))

# ---- I. 和值 / 形态 ----
def sum_band(i):
    """上期和值所处区间 -> 历史上该和值区间最常见的一批号"""
    return set()   # 占位, 下面单独处理


def momentum(i, w=20):
    """近期动量: 出现频率的环比变化最大"""
    if i < 2*w:
        return set()
    a = M[i-w:i].sum(axis=0)
    b = M[i-2*w:i-w].sum(axis=0)
    return topk_by(a - b, 20, True)


evaluate("I20 动量Top20(20期环比)", lambda i: momentum(i, 20))
evaluate("I50 动量Top20(50期环比)", lambda i: momentum(i, 50))

# ═══════════════════════════════════════════════════════════════
hr("③ 全部信号 FDR 校正后排行")
# ═══════════════════════════════════════════════════════════════
RESULTS.sort(key=lambda r: r["p"])
m_ = len(RESULTS)
print(f"  共检验 {m_} 个信号")
print(f"\n  {'信号':<28}{'码数/期':>9}{'命中率':>9}{'Lift':>8}{'OR':>8}{'p值':>11}{'BH-q':>10}{'判定':>9}")
prev_q = 1.0
for i, r in enumerate(RESULTS):
    q = min(r["p"] * m_ / (i + 1), 1.0)
    r["q"] = q
for i, r in enumerate(RESULTS):
    q = min(r["p"] * m_ / (i + 1), 1.0)
    verdict = "✅显著" if q < 0.05 else "❌"
    print(f"  {r['name']:<28}{r['mean_size']:>9.1f}{r['rate']*100:>8.2f}%"
          f"{r['lift']:>8.3f}{r['odds']:>8.3f}{r['p']:>11.4g}{q:>10.3g}{verdict:>9}")

sig = [r for r in RESULTS if r["q"] < 0.05]
print(f"\n  ==> FDR(q<0.05) 存活的信号: {len(sig)} 个")
if sig:
    for r in sig:
        print(f"      ✅ {r['name']}  Lift={r['lift']:.3f}  q={r['q']:.4g}")
else:
    print("      ❌ 一个都没有 —— 所有候选规律都与随机无法区分")

hr("④ 全局随机性检验")
# ═══════════════════════════════════════════════════════════════
# 每期和值
sums = M.sum(axis=1)  # 恒为20
sum_vals = np.array([sum(int(x)+1 for x in np.where(M[i])[0]) for i in range(N)])
print(f"  和值: mean={sum_vals.mean():.2f}  理论mean={K_DRAW*(N_TOTAL+1)/2:.2f}")
print(f"         sd={sum_vals.std():.2f}   理论sd(超几何)="
      f"{math.sqrt(K_DRAW*(N_TOTAL-K_DRAW)/(N_TOTAL-1)*(N_TOTAL**2-1)/12):.2f}")
# 卡方拟合优度: 每期和值是否正态
z = (sum_vals - K_DRAW*(N_TOTAL+1)/2) / math.sqrt(K_DRAW*(N_TOTAL-K_DRAW)/(N_TOTAL-1)*(N_TOTAL**2-1)/12)
ks = stats.kstest(z, "norm")
print(f"  和值标准化后 KS 检验 vs 正态: D={ks.statistic:.4f} p={ks.pvalue:.4f} "
      f"{'✅符合随机' if ks.pvalue>0.05 else '⚠️偏离'}")

# 自相关: 每个号码的 0-1 序列 lag-1 自相关
lags = []
for n in range(N_TOTAL):
    s = M[:, n].astype(float)
    if s.std() > 0:
        lags.append(np.corrcoef(s[:-1], s[1:])[0, 1])
lags = np.array(lags)
t_lag, p_lag = stats.ttest_1samp(lags, 0)
print(f"  号码 lag-1 自相关: mean={lags.mean():.4f} (理论0)  t={t_lag:.3f} p={p_lag:.4f} "
      f"{'✅无自相关' if p_lag>0.05 else '⚠️存在自相关'}")

# 重号个数分布
rep = np.array([len(set(int(x)+1 for x in np.where(M[i])[0]) &
                    set(int(x)+1 for x in np.where(M[i-1])[0])) for i in range(1, N)])
print(f"  相邻两期重号个数: mean={rep.mean():.2f}  理论mean={K_DRAW*K_DRAW/N_TOTAL:.2f}  sd={rep.std():.2f}")
try:
    _, p_rep = stats.kstest(rep, "hypergeom", args=(N_TOTAL, K_DRAW, K_DRAW))
    print(f"  重号分布 KS 检验 vs 超几何: p={p_rep:.4f} "
          f"{'✅符合随机' if p_rep > 0.05 else '⚠️偏离'}")
except Exception as e:
    print(f"  重号分布 KS 检验: 跳过 ({e})")
    # 改用卡方拟合优度
    from scipy.stats import hypergeom
    ks = np.arange(0, K_DRAW + 1)
    expc = hypergeom.pmf(ks, N_TOTAL, K_DRAW, K_DRAW) * len(rep)
    obs = np.array([(rep == k).sum() for k in ks], float)
    keep = expc >= 5
    chi2 = (((obs[keep] - expc[keep])**2) / expc[keep]).sum()
    dof = keep.sum() - 1
    print(f"  卡方拟合优度(期望>=5分组): chi2={chi2:.2f} dof={dof} "
          f"p={1-stats.chi2.cdf(chi2, dof):.4f}")

_FH.flush()
print(f"\n  [完成] 结果已存 mine_temporal_out.txt")
