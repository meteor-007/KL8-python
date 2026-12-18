# -*- coding: utf-8 -*-
"""临时体检脚本：前瞻账逐模块命中率 / 趋势 / 显著性粗算（只读，不改任何数据）"""
import json, collections, math, sys, os

BASE = os.path.dirname(os.path.abspath(__file__))
LEDGER = os.path.join(BASE, "storage", "cache", "paper_trading_modules.jsonl")

rows = []
with open(LEDGER, encoding="utf-8") as f:
    for line in f:
        line = line.strip()
        if not line:
            continue
        try:
            rows.append(json.loads(line))
        except Exception:
            pass

# 只保留已结算（actual 非空 & hits 非空）
settled = [r for r in rows if r.get("actual") and r.get("hits") is not None]
periods = sorted({r["period"] for r in settled})
print(f"# 已结算期数: {len(periods)}  范围: {periods[0]} → {periods[-1]}" if periods else "# 无已结算数据")

by_mod = collections.defaultdict(dict)
for r in settled:
    by_mod[r["module"]][r["period"]] = r

# 基线：每码 25%
def binom_p(k, n, p=0.25):
    """单侧二项检验 P(X>=k)"""
    if n == 0:
        return 1.0
    return sum(math.comb(n, i) * p**i * (1-p)**(n-i) for i in range(k, n+1))

all_periods = periods[-30:]
lines = []
lines.append("| 模块 | 期数 | 试验数 | 命中 | 命中率 | Lift | 近10期 | 走势(前/后) | p(单侧) |")
lines.append("| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |")

summary = []
for mod, d in by_mod.items():
    ps = [p for p in all_periods if p in d]
    if not ps:
        continue
    picks = sum(len(d[p]["picks"]) for p in ps)
    hits = sum(int(d[p]["hits"]) for p in ps)
    n = len(ps)
    rate = hits / picks if picks else 0
    lift = rate / 0.25
    last10 = [p for p in ps[-10:]]
    p10 = sum(len(d[p]["picks"]) for p in last10)
    h10 = sum(int(d[p]["hits"]) for p in last10)
    r10 = h10 / p10 if p10 else 0
    half = len(ps) // 2
    f_ = ps[:half]
    b_ = ps[half:]
    def rt(sub):
        pp = sum(len(d[p]["picks"]) for p in sub)
        hh = sum(int(d[p]["hits"]) for p in sub)
        return hh / pp if pp else 0
    pv = binom_p(hits, picks)
    summary.append((mod, n, picks, hits, rate, lift, r10, rt(f_), rt(b_), pv))
    lines.append(
        f"| {mod} | {n} | {picks} | {hits} | {rate*100:.1f}% | {lift:.2f} | {r10*100:.1f}% | "
        f"{rt(f_)*100:.0f}%/{rt(b_)*100:.0f}% | {pv:.3f} |"
    )

print("\n".join(lines))

# 汇总口径
tot_p = sum(s[2] for s in summary)
tot_h = sum(s[3] for s in summary)
print(f"\n合计：{len(summary)} 模块 · {tot_p} 次试验 · {tot_h} 命中 · 池化命中率 {tot_h/tot_p*100:.2f}% · Lift {tot_h/tot_p/0.25:.3f}")

# 30 码 / 20 码等固定池口径：看 aggregation 主推
print("\n## 近 10 期主推模块趋势")
for s in sorted(summary, key=lambda x: -x[5])[:6]:
    print(f"  {s[0]}: lifetotal={s[5]:.2f} 近10期={s[6]*100:.1f}% 前段={s[7]*100:.0f}% 后段={s[8]*100:.0f}%")
