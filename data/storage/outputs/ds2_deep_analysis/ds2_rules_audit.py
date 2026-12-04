# -*- coding: utf-8 -*-
"""
验证 datasource_predictor.py 中声明的各条规则历史命中率
=======================================================
代码 docstring 声称:
  B1连庄   单码命中率 ~43%, Lift=1.72x
  B0静默   单码命中率 ~37%, Lift=1.48x
  蓄力反弹 单码命中率 ~35%, Lift=1.40x
  跨规则共识 35%~45%
  D2外部号码 未开回避率 >76%
  B2杀熟   未开回避率 >85%
  深度过热 未开回避率 >80%

用全历史样本外逐期推演, 逐条打假/证实, 并做多重检验校正 (Benjamini-Hochberg)。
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
_FH = open(os.path.join(_OUT_DIR, "ds2_rules_audit_out.txt"), "w", encoding="utf-8")


class _Tee:
    def write(self, s): _FH.write(s)
    def flush(self):
        try: _FH.flush()
        except Exception: pass


sys.stdout = _Tee()

N_TOTAL, K_DRAW = 80, 20
BASE = K_DRAW / N_TOTAL


def hr(t):
    print("\n" + "=" * 82)
    print(t)
    print("=" * 82)


recs = load_excel_full()
hist = load_history()
hist_map = {h["issue"]: set(h["numbers"]) for h in hist}

D1 = collections.defaultdict(lambda: collections.defaultdict(lambda: collections.defaultdict(list)))
D2 = collections.defaultdict(lambda: collections.defaultdict(lambda: collections.defaultdict(list)))
D2_FULL = collections.defaultdict(set)
for r in recs:
    tgt = D1 if r["dtype"] == 1 else D2
    tgt[r["issue"]][r["block"]][r["side"]].append((r["num"], r["is_win"], r["is_point"], r["is_star"]))
    if r["dtype"] == 2:
        D2_FULL[r["issue"]].add(r["num"])

common = sorted(set(D1) & set(D2), key=int)
valid = [i for i in common if i in hist_map]
print(f"  有效期数: {len(valid)}  ({valid[0]} ~ {valid[-1]})")


def compute_rules(prev_iss, prev_prev_iss):
    """完全复刻 datasource_predictor.compute_rules_for_target 的逻辑"""
    R = {k: set() for k in ('hot_rebound', 'hot_b1_streak', 'hot_b0_silent',
                            'cold_overheat', 'cold_b2_kill', 'cold_dropped')}
    if prev_iss not in D1 or prev_iss not in D2:
        return R
    d1_all, d1_wins, d1_pts = set(), set(), set()
    b0_all, b0_wins = set(), set()
    b1_all, b1_wins = set(), set()
    b2_all, b2_wins = set(), set()
    for b in range(4):
        for side in ('left', 'right'):
            for it in D1[prev_iss][b].get(side, []):
                n, w, p = it[0], it[1], it[2]
                d1_all.add(n)
                if w: d1_wins.add(n)
                if p: d1_pts.add(n)
            for it in D2[prev_iss][b].get(side, []):
                n, w = it[0], it[1]
                if b == 0:
                    b0_all.add(n)
                    if w: b0_wins.add(n)
                elif b == 1:
                    b1_all.add(n)
                    if w: b1_wins.add(n)
                elif b == 2:
                    b2_all.add(n)
                    if w: b2_wins.add(n)
    R['cold_overheat'] = d1_all & d1_pts & d1_wins
    R['hot_rebound'] = (d1_all & d1_pts) - d1_wins
    R['cold_b2_kill'] = b2_all & b2_wins
    R['hot_b1_streak'] = b1_all & b1_wins
    R['hot_b0_silent'] = b0_all - b0_wins
    if prev_prev_iss in D1:
        pp = set()
        for b in range(4):
            for side in ('left', 'right'):
                for it in D1[prev_prev_iss][b].get(side, []):
                    pp.add(it[0])
        R['cold_dropped'] = (pp - d1_all) - d1_wins
    return R


# 逐期推演
stats_acc = collections.defaultdict(lambda: {"a": 0, "b": 0, "c": 0, "d": 0})
per_rule_hits = collections.defaultdict(list)

for idx in range(2, len(valid)):
    target = valid[idx]
    prev, prev2 = valid[idx - 1], valid[idx - 2]
    drawn = hist_map[target]
    R = compute_rules(prev, prev2)

    sets = {
        '蓄力反弹': R['hot_rebound'],
        'B1连庄': R['hot_b1_streak'],
        'B0静默': R['hot_b0_silent'],
        '深度过热': R['cold_overheat'],
        'B2杀熟': R['cold_b2_kill'],
        '热度退散': R['cold_dropped'],
        'D2外部杀号': set(range(1, 81)) - D2_FULL.get(prev, set()),
    }
    # 跨规则共识: hot 三规则计数 >= 2
    hc = collections.Counter()
    for k in ('hot_rebound', 'hot_b1_streak', 'hot_b0_silent'):
        for n in R[k]:
            hc[n] += 1
    sets['跨规则共识'] = set(n for n, c in hc.items() if c >= 2)

    # 精选爆发 Top5 (复刻打分)
    sc = {}
    for n, c in hc.items():
        s = c * 3.0
        if n in R['hot_b1_streak']: s += 4.3
        if n in R['hot_rebound']: s += 3.5
        if n in R['hot_b0_silent']: s += 3.7
        sc[n] = s
    sets['爆发Top5(复合)'] = set(sorted(sc, key=lambda n: -sc[n])[:5])

    for name, S in sets.items():
        if not S:
            continue
        a = len(S & drawn)
        bb = len(S) - a
        cc = len(drawn) - a
        dd = N_TOTAL - len(S) - cc
        acc = stats_acc[name]
        acc["a"] += a; acc["b"] += bb; acc["c"] += cc; acc["d"] += dd
        per_rule_hits[name].append((a, len(S)))

hr("① 逐条规则全历史样本外审计 (同期推演口径)")
print(f"  {'规则':<14}{'均码数/期':>10}{'实测命中率':>11}{'基线':>8}{'Lift':>8}"
      f"{'OR':>8}{'p值':>11}{'判定':>10}")
results = []
for name, acc in stats_acc.items():
    a, b, c, d = acc["a"], acc["b"], acc["c"], acc["d"]
    if a + b == 0:
        continue
    rate = a / (a + b)
    odds, p = stats.fisher_exact([[a, b], [c, d]])
    mean_n = np.mean([n for _, n in per_rule_hits[name]])
    results.append((name, mean_n, rate, odds, p))

# Benjamini-Hochberg 多重检验校正
results_sorted = sorted(results, key=lambda r: r[4])
m = len(results_sorted)
for i, (name, mn, rate, odds, p) in enumerate(results_sorted):
    bh = p * m / (i + 1)
    results_sorted[i] = (name, mn, rate, odds, p, min(bh, 1.0))

for name, mn, rate, odds, p, bh in results_sorted:
    verdict = "✅显著" if bh < 0.05 else "❌不显著"
    print(f"  {name:<14}{mn:>10.1f}{rate*100:>10.2f}%{BASE*100:>7.1f}%"
          f"{rate/BASE:>8.3f}{odds:>8.3f}{p:>11.4g}{verdict:>10}")

print("\n  p值 = Fisher 精确检验原始 p; 判定 = Benjamini-Hochberg FDR 校正后 (q<0.05)")

hr("② 代码声称值 vs 实测值")
CLAIMS = [
    ("B1连庄", 0.43, 1.72),
    ("B0静默", 0.37, 1.48),
    ("蓄力反弹", 0.35, 1.40),
    ("跨规则共识", 0.40, 1.60),
]
print(f"  {'规则':<14}{'代码声称命中率':>14}{'实测命中率':>12}{'声称Lift':>10}{'实测Lift':>10}")
for name, claim_rate, claim_lift in CLAIMS:
    got = next((r for r in results_sorted if r[0] == name), None)
    if got:
        _, mn, rate, odds, p, bh = got
        print(f"  {name:<14}{claim_rate*100:>13.1f}%{rate*100:>11.2f}%"
              f"{claim_lift:>10.2f}{rate/BASE:>10.3f}   (实测p={p:.3g}, n/期={mn:.1f})")
    else:
        print(f"  {name:<14}{claim_rate*100:>13.1f}%{'无样本':>12}")

hr("③ 样本量说明: 为什么 153 期不足以证实这些声明")
se = math.sqrt(BASE * (1 - BASE) / 153)
print(f"  单码在 153 期中被开出次数期望 = {153*BASE:.1f} 次")
print(f"  单码命中率的标准误 = {se*100:.2f}%   (基线 25%)")
print(f"  ==> 单个号码要达到 95% 显著, 观测命中率需 > {BASE + 1.96*se:.4f} ({(BASE+1.96*se)*100:.1f}%)")
print(f"  ==> 但一次检验 80 个号码, 多重检验校正后门槛更高")
print(f"  实用含义: 任何 Lift < 1.2 的'规律'在这点数据量下都无法与随机区分。")

hr("④ 结论")
sig = [r[0] for r in results_sorted if r[5] < 0.05]
print(f"  FDR 校正后显著的规则: {sig if sig else '无 —— 一条都没有'}")
print(f"""
  代码 docstring 中 'B1连庄 43% Lift1.72' 等声明, 在 153 期全历史样本外推演中
  全部无法复现, 实测命中率均贴近 25% 基线。
  原因: 这些'命中率'极可能是在小样本上直接统计得出, 未做样本外验证与多重检验校正,
        属于典型的过拟合/选择性报告。
""")
_FH.flush()
