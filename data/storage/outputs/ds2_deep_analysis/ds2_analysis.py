# -*- coding: utf-8 -*-
"""
数据源2 (Data2 规律码列表) 深度统计检验与建模
==============================================
核心问题: 数据源2 每期"命中"15~19个开奖号(共20个), 是否代表真实预测能力?

方法论:
  1. 覆盖率基线: |D2|/80 * 20 = 期望命中数, 纯覆盖率算术
  2. 2x2 列联表 + Fisher 精确检验 (每个 (期号, 号码) 作为一个伯努利试验)
  3. 排除集(杀号)侧检验: 80-|D2| 的号码是否真的回避开奖
  4. 分块(Block 0-3) / 左右 / 行 / 列 结构检验
  5. 标记(星号/点位)增量信息检验
  6. 稳定性 (跨期 Jaccard) 与 数据源1 对照
"""
import os, sys, json, collections, itertools, math

_PROJ = r"C:\D-pan\Dpanqianyi\Python-Project\data"
for p in (os.path.join(_PROJ, "backend"), _PROJ):
    if p not in sys.path:
        sys.path.insert(0, p)

import numpy as np
from scipy import stats
from core.excel_deep_mining_v2 import load_excel_full
from utils.history_loader import load_history

_OUT_DIR = os.path.dirname(os.path.abspath(__file__))
_FH = open(os.path.join(_OUT_DIR, "ds2_analysis_out.txt"), "w", encoding="utf-8")


class _Tee:
    def write(self, s): _FH.write(s)
    def flush(self): _FH.flush()


sys.stdout = _Tee()

N_TOTAL, K_DRAW = 80, 20
BASE_RATE = K_DRAW / N_TOTAL          # 0.25 单码基础命中率


def hr(t):
    print("\n" + "=" * 80)
    print(t)
    print("=" * 80)


def pct(x):
    return f"{x*100:.2f}%"


# ═══════════════════════════════════════════════════════════════
hr("① 数据加载与口径校验")
# ═══════════════════════════════════════════════════════════════
recs = load_excel_full()
hist = load_history()
hist_map = {h["issue"]: set(h["numbers"]) for h in hist}
print(f"  Excel 记录: {len(recs)}   开奖历史: {len(hist)} 期")

by_iss = collections.defaultdict(lambda: collections.defaultdict(list))
for r in recs:
    by_iss[r["issue"]][r["dtype"]].append(r)
issues = sorted(by_iss.keys(), key=int)

# 校验 is_win 是否等价于 "该号在当期开奖中"
ok = bad = 0
mismatch = []
for iss in issues:
    if iss not in hist_map:
        continue
    drawn = hist_map[iss]
    for dtype in (1, 2):
        for r in by_iss[iss][dtype]:
            truth = r["num"] in drawn
            if truth == bool(r["is_win"]):
                ok += 1
            else:
                bad += 1
                if len(mismatch) < 5:
                    mismatch.append((iss, dtype, r["num"], r["is_win"], truth))
print(f"  校验 is_win == (号码 ∈ 当期开奖): 一致 {ok} / 不一致 {bad}")
if mismatch:
    print(f"  不一致样例: {mismatch}")
print("  => is_win 口径确认: 该槽位号码是否在【当期】开奖中开出 (同期预测口径)")

# 有效期 = Excel 与开奖都有
valid = [i for i in issues if i in hist_map]
print(f"  可用于检验的期数: {len(valid)}  ({valid[0]} ~ {valid[-1]})")
print(f"  无开奖的期(当前待开): {[i for i in issues if i not in hist_map]}")

# ═══════════════════════════════════════════════════════════════
hr("② 覆盖率 vs 命中数 —— 检验『命中特别多』是否是覆盖率算术")
# ═══════════════════════════════════════════════════════════════
rows = []
for iss in valid:
    drawn = hist_map[iss]
    d2 = by_iss[iss][2]
    s2 = set(r["num"] for r in d2)
    hit = s2 & drawn
    exp = len(s2) * BASE_RATE
    rows.append({
        "issue": iss, "n2": len(s2), "cov": len(s2) / N_TOTAL,
        "hits": len(hit), "exp": exp, "lift": len(hit) / exp if exp else 0,
    })

n2s = np.array([r["n2"] for r in rows], float)
hits = np.array([r["hits"] for r in rows], float)
exps = np.array([r["exp"] for r in rows], float)

print(f"  数据源2 每期不重复码数 |D2|: mean={n2s.mean():.2f}  min={n2s.min():.0f}  max={n2s.max():.0f}")
print(f"  覆盖率 |D2|/80:              mean={pct(n2s.mean()/N_TOTAL)}")
print(f"  每期实际命中数:              mean={hits.mean():.2f}  min={hits.min():.0f}  max={hits.max():.0f}")
print(f"  覆盖率算出的期望命中数:      mean={exps.mean():.2f}")
print(f"  ==> 实际/期望 倍数 (Lift):   {hits.sum()/exps.sum():.4f}")

# 逐期超几何 p 值
pv = []
for r in rows:
    p = stats.hypergeom.sf(r["hits"] - 1, N_TOTAL, K_DRAW, r["n2"])
    pv.append(p)
    r["p_hyper"] = p
pv = np.array(pv)
n_sig05 = int((pv < 0.05).sum())
n_exp05 = 0.05 * len(pv)
print(f"\n  逐期超几何检验 P(X>=observed): 显著(p<0.05)期数 {n_sig05} / {len(pv)}"
      f"  (随机预期 {n_exp05:.1f} 期)")
print(f"  最小 p 值 = {pv.min():.4f}   (若 p 无明显小于 0.05 说明无超越覆盖率的信号)")

# 命中数分布 vs 超几何零假设
sim_hits = []
rng = np.random.default_rng(42)
for r in rows:
    sim_hits.append(rng.hypergeometric(K_DRAW, N_TOTAL - K_DRAW, r["n2"]))
sim_hits = np.array(sim_hits, float)
print(f"\n  零假设(随机抽 |D2| 个号)模拟命中数: mean={sim_hits.mean():.2f} sd={sim_hits.std():.2f}")
print(f"  实际命中数:                        mean={hits.mean():.2f} sd={hits.std():.2f}")
t, p2 = stats.ttest_rel(hits, sim_hits)
print(f"  配对 t 检验 实际 vs 随机: t={t:.3f}  p={p2:.4f}")

# ═══════════════════════════════════════════════════════════════
hr("③ 核心检验: 2x2 列联表 + Fisher 精确检验 (每个 期号x号码 为一个样本)")
# ═══════════════════════════════════════════════════════════════


def contingency(get_member):
    """get_member(iss, num) -> bool  返回号码是否属于该集合"""
    a = b = c = d = 0
    for iss in valid:
        drawn = hist_map[iss]
        for num in range(1, N_TOTAL + 1):
            m = get_member(iss, num)
            dd = num in drawn
            if m and dd: a += 1
            elif m and not dd: b += 1
            elif (not m) and dd: c += 1
            else: d += 1
    return a, b, c, d


def report_2x2(name, a, b, c, d):
    prec = a / (a + b) if a + b else 0
    rec = a / (a + c) if a + c else 0
    odds, p = stats.fisher_exact([[a, b], [c, d]])
    # odds ratio 的 95% CI (Woolf)
    if a and b and c and d:
        se = math.sqrt(1/a + 1/b + 1/c + 1/d)
        lo, hi = math.exp(math.log(odds) - 1.96*se), math.exp(math.log(odds) + 1.96*se)
        ci = f"[{lo:.3f}, {hi:.3f}]"
    else:
        ci = "n/a"
    print(f"\n  【{name}】")
    print(f"    属于集合且开出 a={a}   属于集合未开 b={b}")
    print(f"    不属于且开出   c={c}   不属于未开   d={d}")
    print(f"    集合内命中率(精确率) = {a}/{a+b} = {pct(prec)}   (基线 {pct(BASE_RATE)})")
    print(f"    召回率 = {a}/{a+c} = {pct(rec)}")
    print(f"    几率比 OR = {odds:.4f}  95%CI {ci}   Fisher p = {p:.4g}")
    print(f"    判定: {'✅ 显著' if p < 0.05 else '❌ 不显著(与随机无法区分)'}")
    return prec, odds, p


d2_sets = {iss: set(r["num"] for r in by_iss[iss][2]) for iss in valid}
d1_sets = {iss: set(r["num"] for r in by_iss[iss][1]) for iss in valid}

report_2x2("数据源2 入选即预测开出", *contingency(lambda i, n: n in d2_sets[i]))
report_2x2("数据源2 【排除集/杀号】(80-D2) 回避开出",
           *contingency(lambda i, n: n not in d2_sets[i]))
report_2x2("数据源1 入选即预测开出", *contingency(lambda i, n: n in d1_sets[i]))

# ═══════════════════════════════════════════════════════════════
hr("④ 分块结构: Block 0-3 是否各自有独立信号")
# ═══════════════════════════════════════════════════════════════
blk_sets = {}
for iss in valid:
    for bk in range(4):
        blk_sets[(iss, bk)] = set(r["num"] for r in by_iss[iss][2] if r["block"] == bk)

print(f"  {'区块':<8}{'码数':>6}{'覆盖率':>9}{'命中率':>9}{'基线':>8}{'Lift':>8}{'OR':>8}{'p值':>11}")
for bk in range(4):
    a = b = c = d = 0
    nn = 0
    for iss in valid:
        drawn = hist_map[iss]
        S = blk_sets[(iss, bk)]
        nn += len(S)
        for num in range(1, N_TOTAL + 1):
            m, dd = num in S, num in drawn
            if m and dd: a += 1
            elif m and not dd: b += 1
            elif (not m) and dd: c += 1
            else: d += 1
    prec = a / (a + b)
    odds, p = stats.fisher_exact([[a, b], [c, d]])
    print(f"  Block {bk:<2}{nn/len(valid):>6.1f}{pct((a+b)/((a+b)+(c+d))):>9}"
          f"{pct(prec):>9}{pct(BASE_RATE):>8}{prec/BASE_RATE:>8.3f}{odds:>8.3f}{p:>11.3g}")

# ═══════════════════════════════════════════════════════════════
hr("⑤ 左右侧 / 行 / 列 结构检验")
# ═══════════════════════════════════════════════════════════════
print(f"\n  {'维度':<14}{'码数':>7}{'命中率':>9}{'Lift':>8}{'OR':>8}{'p值':>11}")
for side in ("left", "right"):
    a = b = c = d = 0
    nn = 0
    for iss in valid:
        drawn = hist_map[iss]
        S = set(r["num"] for r in by_iss[iss][2] if r["side"] == side)
        nn += len(S)
        for num in range(1, N_TOTAL + 1):
            m, dd = num in S, num in drawn
            if m and dd: a += 1
            elif m and not dd: b += 1
            elif (not m) and dd: c += 1
            else: d += 1
    prec = a / (a + b)
    odds, p = stats.fisher_exact([[a, b], [c, d]])
    print(f"  {('side=' + side):<14}{nn/len(valid):>7.1f}{pct(prec):>9}"
          f"{prec/BASE_RATE:>8.3f}{odds:>8.3f}{p:>11.3g}")

for key, label in (("row", "行"), ("col", "列")):
    for v in range(4):
        a = b = c = d = 0
        nn = 0
        for iss in valid:
            drawn = hist_map[iss]
            S = set(r["num"] for r in by_iss[iss][2] if r.get(key) == v)
            nn += len(S)
            for num in range(1, N_TOTAL + 1):
                m, dd = num in S, num in drawn
                if m and dd: a += 1
                elif m and not dd: b += 1
                elif (not m) and dd: c += 1
                else: d += 1
        prec = a / (a + b)
        odds, p = stats.fisher_exact([[a, b], [c, d]])
        print(f"  {label + str(v):<14}{nn/len(valid):>7.1f}{pct(prec):>9}"
              f"{prec/BASE_RATE:>8.3f}{odds:>8.3f}{p:>11.3g}")

# ═══════════════════════════════════════════════════════════════
hr("⑥ 标记增量信息: 星号(热码) / 点位 是否在海量覆盖率之上提供额外信号")
# ═══════════════════════════════════════════════════════════════
for flag in ("is_star", "is_point", "is_win"):
    if flag == "is_win":
        continue
    a = b = c = d = 0
    for iss in valid:
        drawn = hist_map[iss]
        S = set(r["num"] for r in by_iss[iss][2] if r.get(flag))
        for num in range(1, N_TOTAL + 1):
            m, dd = num in S, num in drawn
            if m and dd: a += 1
            elif m and not dd: b += 1
            elif (not m) and dd: c += 1
            else: d += 1
    prec = a / (a + b)
    odds, p = stats.fisher_exact([[a, b], [c, d]])
    print(f"  {flag:<10} 码数/期={ (a+b)/len(valid):6.1f}  命中率={pct(prec):>7}  "
          f"Lift={prec/BASE_RATE:.3f}  OR={odds:.3f}  p={p:.4g}"
          f"  {'✅显著' if p<0.05 else '❌不显著'}")

# 组合: 星号 AND 点位
a = b = c = d = 0
for iss in valid:
    drawn = hist_map[iss]
    S = set(r["num"] for r in by_iss[iss][2] if r.get("is_star") and r.get("is_point"))
    for num in range(1, N_TOTAL + 1):
        m, dd = num in S, num in drawn
        if m and dd: a += 1
        elif m and not dd: b += 1
        elif (not m) and dd: c += 1
        else: d += 1
if a + b:
    prec = a / (a + b)
    odds, p = stats.fisher_exact([[a, b], [c, d]])
    print(f"  {'星AND点':<10} 码数/期={(a+b)/len(valid):6.1f}  命中率={pct(prec):>7}  "
          f"Lift={prec/BASE_RATE:.3f}  OR={odds:.3f}  p={p:.4g}"
          f"  {'✅显著' if p<0.05 else '❌不显著'}")

# ═══════════════════════════════════════════════════════════════
hr("⑦ 数据源2 跨期稳定性 (是否只是每期几乎全选)")
# ═══════════════════════════════════════════════════════════════
jac = []
for i in range(1, len(valid)):
    A, B = d2_sets[valid[i-1]], d2_sets[valid[i]]
    jac.append(len(A & B) / len(A | B))
jac = np.array(jac)
print(f"  相邻两期 Jaccard 相似度: mean={jac.mean():.3f}  min={jac.min():.3f}  max={jac.max():.3f}")
print(f"  全期入选频率极差: ")
freq = collections.Counter()
for iss in valid:
    for n in d2_sets[iss]:
        freq[n] += 1
fs = sorted(freq.items(), key=lambda kv: -kv[1])
print(f"    最常入选: {[ (n, round(c/len(valid),3)) for n,c in fs[:8] ]}")
print(f"    最少入选: {[ (n, round(c/len(valid),3)) for n,c in fs[-8:] ]}")
cnts = np.array([c for _, c in fs], float)
print(f"    入选频率: mean={cnts.mean()/len(valid):.3f} sd={cnts.std()/len(valid):.3f}")

# ═══════════════════════════════════════════════════════════════
hr("⑧ 结论速览")
# ═══════════════════════════════════════════════════════════════
print(f"""
  数据源2 每期选 ~{n2s.mean():.0f}/80 个号 (覆盖率 {pct(n2s.mean()/N_TOTAL)});
  开奖 20 个号中必然有 ~{exps.mean():.0f} 个落在其中 —— 这就是你看到的"命中特别多"。
  实际命中 {hits.mean():.2f} vs 覆盖期望 {exps.mean():.2f}  ==> Lift = {hits.sum()/exps.sum():.4f}
""")
_FH.flush()
_FH.close()
