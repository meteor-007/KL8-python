# -*- coding: utf-8 -*-
"""
修正与补充挖掘
==============
1. 修正 Excel 结构槽位穷举 (期号类型不匹配 bug)
2. 澄清: 快8历史出球顺序.xlsx 是否只是升序排序
3. 挖掘 kl8_history_final.txt 里的【真实号码顺序】(非排序) 是否含信息
"""
import os, sys, collections, math, re

_PROJ = r"C:\D-pan\Dpanqianyi\Python-Project\data"
for p in (os.path.join(_PROJ, "backend"), _PROJ):
    if p not in sys.path:
        sys.path.insert(0, p)

import numpy as np
from scipy import stats

_OUT_DIR = os.path.dirname(os.path.abspath(__file__))
_FH = open(os.path.join(_OUT_DIR, "mine_fix_out.txt"), "w", encoding="utf-8")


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


# ── 载入历史 (保留原始顺序) ──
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
            seq = [int(x) for x in d["numbers"].split("-") if x.strip()]
            if len(seq) == K_DRAW:
                rows.append((int(d["period"]), seq))
rows.sort(key=lambda r: r[0])
ISSUES = [r[0] for r in rows]
SEQ = {r[0]: r[1] for r in rows}
DRAW = {r[0]: set(r[1]) for r in rows}
N = len(rows)
print(f"  历史 {N} 期  {ISSUES[0]} ~ {ISSUES[-1]}")

# ═══════════════════════════════════════════════════════════════
hr("① 澄清: 快8历史出球顺序.xlsx 是不是只是升序排序?")
# ═══════════════════════════════════════════════════════════════
import openpyxl
wb = openpyxl.load_workbook(os.path.join(_PROJ, "archive", "backup", "快8历史出球顺序.xlsx"),
                            data_only=True, read_only=True)
ws = wb["Sheet1"]
orows = list(ws.iter_rows(values_only=True))
wb.close()
ORDER_X = {}
for r in orows[1:]:
    if r[0] is None:
        continue
    try:
        iss = int(r[0])
    except Exception:
        continue
    pos = [int(x) for x in r[2:22] if x is not None]
    if len(pos) == K_DRAW:
        ORDER_X[iss] = pos
n_sorted = sum(1 for v in ORDER_X.values() if v == sorted(v))
print(f"  有效期数 {len(ORDER_X)}")
print(f"  其中【严格升序】的期数: {n_sorted} / {len(ORDER_X)} "
      f"({n_sorted/len(ORDER_X)*100:.2f}%)")
print(f"  ==> {'❌ 该文件只是升序排列的开奖号, 不含真实出球顺序信息' if n_sorted==len(ORDER_X) else '✅ 含真实出球顺序'}")

# ═══════════════════════════════════════════════════════════════
hr("② kl8_history_final.txt 的号码顺序: 是真出球顺序吗?")
# ═══════════════════════════════════════════════════════════════
n_sorted_txt = sum(1 for v in SEQ.values() if v == sorted(v))
print(f"  严格升序的期数: {n_sorted_txt} / {N} ({n_sorted_txt/N*100:.2f}%)")
print(f"  ==> {'顺序是乱序, 可能为真实出球顺序' if n_sorted_txt < N*0.01 else '也是排序'}")

# 与 xlsx 对照 (同期的集合是否一致)
common_iss = sorted(set(SEQ) & set(ORDER_X))
same_set = sum(1 for i in common_iss if set(SEQ[i]) == set(ORDER_X[i]))
print(f"  与 xlsx 同期对照 {len(common_iss)} 期, 号码集合一致: {same_set}")
print(f"  样例 txt 顺序 {common_iss[-1]}: {SEQ[common_iss[-1]]}")
print(f"  样例 xlsx 顺序{common_iss[-1]}: {ORDER_X[common_iss[-1]]}")

# 各位置是否均匀分布 (真出球顺序应满足每个位置 1..80 均匀)
print(f"\n  各位置号码均值 (理论 40.5, 若均匀则接近):")
pos_arr = np.array([SEQ[i] for i in ISSUES], dtype=int)
print(f"  {'位置':<6}{'mean':>8}{'sd':>8}{'chi2':>10}{'p值':>10}")
chi2_list, p_list = [], []
for p in range(K_DRAW):
    col = pos_arr[:, p]
    cnt = np.bincount(col, minlength=N_TOTAL+1)[1:]
    chi2, pv = stats.chisquare(cnt)
    chi2_list.append(chi2); p_list.append(pv)
    print(f"  第{p+1:2d}位{col.mean():>8.2f}{col.std():>8.2f}{chi2:>10.2f}{pv:>10.4g}")
p_list = np.array(p_list)
print(f"\n  20 个位置均匀性检验: 显著(p<0.05)的位置数 = {(p_list<0.05).sum()} / 20")
print(f"  ==> {'❌ 各位置均为均匀分布, 顺序无信息' if (p_list<0.05).sum()==0 else '⚠️ 部分位置不均匀'}")

# 位置-号码 独立性
bin_edges = np.arange(0, 81, 10)
ct = np.zeros((K_DRAW, len(bin_edges)-1))
for p in range(K_DRAW):
    idx = np.clip(np.digitize(pos_arr[:, p], bin_edges)-1, 0, len(bin_edges)-2)
    for b in idx:
        ct[p, b] += 1
chi2i, pvi, dofi, _ = stats.chi2_contingency(ct)
print(f"  位置-号码区间 独立性: chi2={chi2i:.2f} dof={dofi} p={pvi:.4g} "
      f"{'✅独立' if pvi>0.05 else '⚠️相关'}")

# 顺序是否可预测下一期
pairs = [(set(SEQ[ISSUES[i-1]][:10]), DRAW[ISSUES[i]]) for i in range(1, N)]
a = b = c = d = 0
for S, act in pairs:
    for n in range(1, N_TOTAL+1):
        m, dd = n in S, n in act
        if m and dd: a += 1
        elif m and not dd: b += 1
        elif (not m) and dd: c += 1
        else: d += 1
rate = a/(a+b)
odds, pv = stats.fisher_exact([[a, b], [c, d]])
print(f"\n  上期【前10位】→ 本期: 命中率={rate*100:.2f}% Lift={rate/BASE:.4f} p={pv:.4g}")

# 首号 (第1个出球) 的分布是否有偏
first = pos_arr[:, 0]
print(f"\n  首号 mean={first.mean():.2f} sd={first.std():.2f} (均匀理论 mean=40.5 sd=23.09)")
cnt = np.bincount(first, minlength=N_TOTAL+1)[1:]
chi2, pv = stats.chisquare(cnt)
print(f"  首号均匀性 chi2={chi2:.2f} p={pv:.4g} {'✅均匀' if pv>0.05 else '⚠️不均匀'}")
print(f"  首号出现最多: {int(np.argmax(cnt))+1}号 ({cnt.max()}次), 最少: {int(np.argmin(cnt))+1}号 ({cnt.min()}次)")

# ═══════════════════════════════════════════════════════════════
hr("③ 修正: Excel 结构槽位 256 组穷举")
# ═══════════════════════════════════════════════════════════════
from core.excel_deep_mining_v2 import load_excel_full
recs = load_excel_full()
by = collections.defaultdict(lambda: collections.defaultdict(list))
for r in recs:
    by[int(r["issue"])][r["dtype"]].append(r)     # ★ 修正: 转 int
excel_iss = sorted([i for i in by if i in DRAW])
print(f"  Excel 有效期数: {len(excel_iss)}  {excel_iss[0]} ~ {excel_iss[-1]}")

SLOTS = [(dt, blk, sd, rw, c)
         for dt in (1, 2) for blk in range(4) for sd in ("left", "right")
         for rw in range(4) for c in range(4)]
print(f"  槽位总数: {len(SLOTS)}")

# 索引加速
idx_map = collections.defaultdict(dict)
for iss in excel_iss:
    for dt in (1, 2):
        for r in by[iss][dt]:
            idx_map[iss][(dt, r["block"], r["side"], r.get("row"), r.get("col"))] = r["num"]

slot_res = []
for key in SLOTS:
    hits = tot = 0
    for iss in excel_iss:
        v = idx_map[iss].get(key)
        if v is None:
            continue
        tot += 1
        if v in DRAW[iss]:
            hits += 1
    if tot:
        p = stats.binomtest(hits, tot, BASE, alternative="two-sided").pvalue
        slot_res.append((key, hits, tot, hits/tot, p))

slot_res.sort(key=lambda x: x[4])
print(f"\n  期望命中率 25.00%; 实际单槽位命中率分布: "
      f"min={min(x[3] for x in slot_res)*100:.1f}% max={max(x[3] for x in slot_res)*100:.1f}%")
print(f"\n  Top10 最偏离槽位:")
print(f"  {'dt':<4}{'blk':<5}{'side':<7}{'row':<5}{'col':<5}{'命中':>6}{'期数':>7}{'命中率':>9}{'p值':>10}")
for key, h, t, rate, p in slot_res[:10]:
    print(f"  {key[0]:<4}{key[1]:<5}{key[2]:<7}{key[3]:<5}{key[4]:<5}{h:>6}{t:>7}{rate*100:>8.2f}%{p:>10.4g}")

pv_all = np.array([x[4] for x in slot_res])
m_ = len(pv_all)
o = np.argsort(pv_all)
bh = pv_all[o] * m_ / np.arange(1, m_+1)
bh = np.minimum.accumulate(bh[::-1])[::-1]
n_sig = int((bh < 0.05).sum())
print(f"\n  FDR(q<0.05) 后显著槽位: {n_sig} / {m_}")
print(f"  判定: {'✅ 存在真实槽位偏好' if n_sig>0 else '❌ 256个槽位全部与随机无法区分'}")

# 池化
print(f"\n  池化结构维度 (合并全部槽位):")
for label, fi in (("dtype", 0), ("block", 1), ("side", 2), ("row", 3), ("col", 4)):
    groups = collections.defaultdict(lambda: [0, 0])
    for key, h, t, rate, p in slot_res:
        g = groups[key[fi]]
        g[0] += h; g[1] += t
    out = []
    for g, (h, t) in sorted(groups.items(), key=lambda kv: str(kv[0])):
        r = h/t
        pp = stats.binomtest(h, t, BASE, alternative="two-sided").pvalue
        out.append(f"{g}:{r*100:.2f}%(L={r/BASE:.3f},p={pp:.3g})")
    print(f"    {label:<7} " + "  ".join(out))

# 槽位重复度 (同一号码出现几次) 是否有信息
print(f"\n  号码在槽位中的重复次数 是否有信息:")
rr = []
for iss in excel_iss:
    cnt = collections.Counter(r["num"] for r in by[iss][2])
    for v, k in cnt.items():
        rr.append((k, 1 if v in DRAW[iss] else 0))
for k in sorted(set(x[0] for x in rr)):
    sub = [y for x, y in rr if x == k]
    if len(sub) >= 50:
        rate = np.mean(sub)
        p = stats.binomtest(int(sum(sub)), len(sub), BASE, alternative="two-sided").pvalue
        print(f"    出现{k:2d}次: 样本{len(sub):5d}  命中率={rate*100:6.2f}%  Lift={rate/BASE:.3f}  p={p:.4g}")

_FH.flush()
print("\n  [完成]")
