# -*- coding: utf-8 -*-
"""
剩余数据源穷举挖掘 + 修正检验
==============================
A. 重号分布的正确离散检验 (卡方) — 修正上一版用 KS 检验离散数据的错误
B. daily_points.txt (278期点位预测) 的真实预测能力
C. 《跟随+点位+开奖数据.xlsx》遗漏统计 表的检验
D. 出球顺序 (一位~二十位) 挖掘
E. Excel 结构槽位 256 组穷举
"""
import os, sys, collections, math, json, re

_PROJ = r"C:\D-pan\Dpanqianyi\Python-Project\data"
for p in (os.path.join(_PROJ, "backend"), _PROJ):
    if p not in sys.path:
        sys.path.insert(0, p)

import numpy as np
from scipy import stats

_OUT_DIR = os.path.dirname(os.path.abspath(__file__))
_FH = open(os.path.join(_OUT_DIR, "mine_remaining_out.txt"), "w", encoding="utf-8")


class _Tee:
    def write(self, s): _FH.write(s)
    def flush(self):
        try: _FH.flush()
        except Exception: pass


sys.stdout = _Tee()
N_TOTAL, K_DRAW = 80, 20
BASE = K_DRAW / N_TOTAL
RESULTS = []


def hr(t):
    print("\n" + "=" * 86)
    print(t)
    print("=" * 86)


def evaluate(name, pairs, note=""):
    """pairs: list of (predicted_set, actual_set)"""
    a = b = c = d = 0
    sizes = []
    for S, actual in pairs:
        if not S:
            continue
        sizes.append(len(S))
        for n in range(1, N_TOTAL + 1):
            m, dd = n in S, n in actual
            if m and dd: a += 1
            elif m and not dd: b += 1
            elif (not m) and dd: c += 1
            else: d += 1
    if a + b == 0:
        return None
    rate = a / (a + b)
    odds, p = stats.fisher_exact([[a, b], [c, d]])
    rec = {"name": name, "rate": rate, "lift": rate / BASE, "odds": odds, "p": p,
           "n": len(sizes), "size": float(np.mean(sizes)) if sizes else 0, "note": note}
    RESULTS.append(rec)
    return rec


# ═══════════════════════════════════════════════════════════════
# 载入历史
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
            if ":" in part:
                k, v = part.split(":", 1)
                d[k.strip()] = v.strip()
        if "period" in d and "numbers" in d:
            nums = [int(x) for x in d["numbers"].split("-") if x.strip()]
            if len(nums) == K_DRAW:
                rows.append((int(d["period"]), d.get("date", ""), nums))
rows.sort(key=lambda r: r[0])
ISSUES = [r[0] for r in rows]
DRAW = {r[0]: set(r[2]) for r in rows}
N = len(rows)
M = np.zeros((N, N_TOTAL), dtype=bool)
for i, (_, _, nums) in enumerate(rows):
    for n in nums:
        M[i, n-1] = True
print(f"  历史 {N} 期  {ISSUES[0]} ~ {ISSUES[-1]}")

# ═══════════════════════════════════════════════════════════════
hr("A. 修正: 相邻两期重号个数 的【离散】分布检验 (卡方)")
# ═══════════════════════════════════════════════════════════════
rep = np.array([len(set(rows[i][2]) & set(rows[i-1][2])) for i in range(1, N)])
from scipy.stats import hypergeom
ks = np.arange(0, 21)
pmf = hypergeom.pmf(ks, N_TOTAL, K_DRAW, K_DRAW)
obs = np.array([(rep == k).sum() for k in ks], float)
expc = pmf * len(rep)
print(f"  实测 mean={rep.mean():.4f} sd={rep.std():.4f}")
print(f"  理论 mean={K_DRAW*K_DRAW/N_TOTAL:.4f} sd={math.sqrt(K_DRAW*K_DRAW/N_TOTAL*(1-K_DRAW/N_TOTAL)*(N_TOTAL-K_DRAW)/(N_TOTAL-1)):.4f}")
# 合并期望<5的尾部
keep = expc >= 5
obs2 = np.append(obs[keep], obs[~keep].sum())
exp2 = np.append(expc[keep], expc[~keep].sum())
chi2 = ((obs2 - exp2)**2 / exp2).sum()
dof = len(obs2) - 1
pv = 1 - stats.chi2.cdf(chi2, dof)
print(f"\n  卡方拟合优度: 分组数={len(obs2)} chi2={chi2:.3f} dof={dof} p={pv:.4f}")
print(f"  ==> {'✅ 重号个数完全符合随机(超几何)分布' if pv>0.05 else '⚠️ 偏离随机'}")
print(f"  (上一版用 KS 检验离散数据, 方法错误, 已修正)")

# ═══════════════════════════════════════════════════════════════
hr("B. daily_points.txt (点位预测) 的真实预测能力")
# ═══════════════════════════════════════════════════════════════
pts_path = os.path.join(_PROJ, "daily_points.txt")
pts = {}
with open(pts_path, encoding="utf-8") as f:
    for line in f:
        line = line.strip()
        if not line:
            continue
        m = re.search(r"period:(\d+)", line)
        mp = re.search(r"(?:points|点们|点位)[:\uff1a]([0-9\s\-]+)", line)
        if m and mp:
            nums = [int(x) for x in re.findall(r"\d{1,2}", mp.group(1))]
            nums = [x for x in nums if 1 <= x <= N_TOTAL]
            if nums:
                pts[int(m.group(1))] = set(nums)
        else:
            # 可能格式不同, 记录原样
            pass
print(f"  解析出点位的期数: {len(pts)}")
if pts:
    k0 = sorted(pts)[0]
    k1 = sorted(pts)[-1]
    print(f"  范围: {k0} ~ {k1}")
    print(f"  样例 {k1}: {sorted(pts[k1])}")
    sz = [len(v) for v in pts.values()]
    print(f"  每期点位数: mean={np.mean(sz):.1f} min={min(sz)} max={max(sz)}")

    pairs = [(S, DRAW[i]) for i, S in pts.items() if i in DRAW]
    print(f"  与开奖匹配上的期数: {len(pairs)}")
    if pairs:
        r = evaluate("点位预测(daily_points)", pairs, "同期待开")
        print(f"\n  命中率 = {r['rate']*100:.2f}%  基线=25.00%  Lift={r['lift']:.4f}")
        print(f"  OR={r['odds']:.4f}  Fisher p={r['p']:.4g}  码数/期={r['size']:.1f}")
        hits = [len(S & DRAW[i]) for i, S in pts.items() if i in DRAW]
        print(f"  每期命中数: mean={np.mean(hits):.2f}/{len(next(iter(pts.values())))}   "
              f"(随机期望 {np.mean([len(S) for i,S in pts.items() if i in DRAW])*BASE:.2f})")

    # 点位作为"杀号"(未入选号)
    pairs_c = [(set(range(1, N_TOTAL+1)) - S, DRAW[i]) for i, S in pts.items() if i in DRAW]
    r2 = evaluate("点位未选(杀号)", pairs_c)
    print(f"\n  点位未选部分: 命中率={r2['rate']*100:.2f}%  Lift={r2['lift']:.4f}  p={r2['p']:.4g}")

    # 点位与上一期开奖的关系 (是否只是上期开奖号?)
    same = [len(pts[i] & DRAW.get(i-1, set())) for i in pts if i-1 in DRAW]
    print(f"\n  点位 ∩ 上期开奖 平均个数 = {np.mean(same):.2f} / 20  "
          f"(若=5.0 说明点位≈随机; 若=20 说明点位=上期重号)")

# ═══════════════════════════════════════════════════════════════
hr("C. 《遗漏统计》表 检验")
# ═══════════════════════════════════════════════════════════════
import openpyxl
xl_path = os.path.join(_PROJ, "跟随+点位+开奖数据.xlsx")
try:
    wb = openpyxl.load_workbook(xl_path, data_only=True, read_only=True)
    if "遗漏统计" in wb.sheetnames:
        ws = wb["遗漏统计"]
        data = list(ws.iter_rows(values_only=True))
        print(f"  行数={len(data)}")
        for row in data[:5]:
            print(f"    {row}")
    wb.close()
except Exception as e:
    print(f"  ERR {e}")

# ═══════════════════════════════════════════════════════════════
hr("D. 出球顺序挖掘")
# ═══════════════════════════════════════════════════════════════
order_path = os.path.join(_PROJ, "archive", "backup", "快8历史出球顺序.xlsx")
try:
    wb = openpyxl.load_workbook(order_path, data_only=True, read_only=True)
    ws = wb["Sheet1"]
    orows = list(ws.iter_rows(values_only=True))
    wb.close()
    header = orows[0]
    data = [r for r in orows[1:] if r[0] is not None]
    print(f"  出球顺序记录数: {len(data)}")
    print(f"  表头: {header[:6]}...")
    # 构造 期号 -> [位置号码]
    ORDER = {}
    for r in data:
        try:
            iss = int(r[0])
        except Exception:
            continue
        pos = [int(x) for x in r[2:22] if x is not None]
        if len(pos) == K_DRAW:
            ORDER[iss] = pos
    print(f"  有效出球顺序期数: {len(ORDER)}  {min(ORDER)} ~ {max(ORDER)}")

    # 位置是否均匀: 每个位置位 1..20, 其号码分布
    pos_arr = np.zeros((len(ORDER), K_DRAW), dtype=int)
    iss_list = sorted(ORDER)
    for i, iss in enumerate(iss_list):
        pos_arr[i] = ORDER[iss]
    print(f"\n  各位置号码均值 (理论 40.5):")
    for p in range(K_DRAW):
        col = pos_arr[:, p]
        t, pv = stats.ttest_1samp(col, 40.5)
        flag = " " if pv > 0.05 else "*"
        print(f"    第{p+1:2d}位: mean={col.mean():6.2f} sd={col.std():5.2f} t={t:6.2f} p={pv:.4f} {flag}")
    # 全局: 位置与号码是否独立 (卡方)
    print(f"\n  位置-号码 独立性 (卡方):")
    bin_edges = np.arange(0, 81, 10)
    ct = np.zeros((K_DRAW, len(bin_edges)-1))
    for p in range(K_DRAW):
        idx = np.clip(np.digitize(pos_arr[:, p], bin_edges) - 1, 0, len(bin_edges)-2)
        for b in idx:
            ct[p, b] += 1
    chi2, pv, dof, _ = stats.chi2_contingency(ct)
    print(f"    chi2={chi2:.2f} dof={dof} p={pv:.4f} "
          f"{'✅ 位置与号码独立(出球顺序无信息)' if pv>0.05 else '⚠️ 相关'}")

    # 出球顺序能否预测下一期?
    pairs = []
    for i in range(1, len(iss_list)):
        prev, cur = iss_list[i-1], iss_list[i]
        if cur in DRAW:
            # 用上一期前 k 位的号码预测本期
            pairs.append((set(ORDER[prev][:10]), DRAW[cur]))
    if pairs:
        r = evaluate("上期出球前10位→本期", pairs)
        print(f"\n  上期前10位号码 预测本期: 命中率={r['rate']*100:.2f}% Lift={r['lift']:.4f} p={r['p']:.4g}")
    pairs2 = [(set(ORDER[iss]), DRAW[iss+1]) for iss in iss_list if iss+1 in DRAW]
except Exception as e:
    import traceback
    print(f"  ERR {e}")
    traceback.print_exc()

# ═══════════════════════════════════════════════════════════════
hr("E. Excel 结构槽位 256 组穷举")
# ═══════════════════════════════════════════════════════════════
from core.excel_deep_mining_v2 import load_excel_full
recs = load_excel_full()
by = collections.defaultdict(lambda: collections.defaultdict(list))
for r in recs:
    by[r["issue"]][r["dtype"]].append(r)
excel_iss = sorted([i for i in by if i in DRAW], key=int)
print(f"  Excel 有效期数: {len(excel_iss)}")

SLOTS = []
for dtype in (1, 2):
    for blk in range(4):
        for side in ("left", "right"):
            for rw in range(4):
                for c in range(4):
                    SLOTS.append((dtype, blk, side, rw, c))
print(f"  槽位总数: {len(SLOTS)}")

slot_pairs = collections.defaultdict(list)
for iss in excel_iss:
    actual = DRAW[iss]
    for key in SLOTS:
        dtype, blk, side, rw, c = key
        v = None
        for r in by[iss][dtype]:
            if r["block"] == blk and r["side"] == side and r.get("row") == rw and r.get("col") == c:
                v = r["num"]
                break
        if v is not None:
            slot_pairs[key].append(({v}, actual))

slot_res = []
for key, pr in slot_pairs.items():
    a = sum(1 for S, act in pr if next(iter(S)) in act)
    n = len(pr)
    p = stats.binomtest(a, n, BASE, alternative="two-sided").pvalue
    slot_res.append((key, a, n, a/n, p))

slot_res.sort(key=lambda x: x[4])
print(f"\n  单槽位命中率 (预期 {len(excel_iss)*BASE:.1f}/{len(excel_iss)}) Top10 最偏离:")
print(f"  {'dtype':<6}{'blk':<5}{'side':<7}{'row':<5}{'col':<5}{'命中':>6}{'期数':>6}{'命中率':>9}{'p值':>10}")
for key, a, n, rate, p in slot_res[:10]:
    print(f"  {key[0]:<6}{key[1]:<5}{key[2]:<7}{key[3]:<5}{key[4]:<5}{a:>6}{n:>6}{rate*100:>8.2f}%{p:>10.4g}")

# FDR across 256 slots
pv_all = np.array([x[4] for x in slot_res])
m_ = len(pv_all)
o = np.argsort(pv_all)
bh = pv_all[o] * m_ / np.arange(1, m_+1)
bh = np.minimum.accumulate(bh[::-1])[::-1]
n_sig = int((bh < 0.05).sum())
print(f"\n  FDR(q<0.05) 后显著的槽位: {n_sig} / {m_}")
print(f"  判定: {'✅ 存在真实槽位偏好' if n_sig>0 else '❌ 256个槽位全部与随机无法区分'}")

# 池化: 按 block/side/row/col 聚合
print(f"\n  池化 (全部槽位合并) 结构维度:")
for label, fn in (
    ("dtype", lambda k: k[0]), ("block", lambda k: k[1]),
    ("side", lambda k: k[2]), ("row", lambda k: k[3]), ("col", lambda k: k[4]),
):
    groups = collections.defaultdict(lambda: [0, 0])
    for key, pr in slot_pairs.items():
        g = groups[fn(key)]
        g[0] += sum(1 for S, act in pr if next(iter(S)) in act)
        g[1] += len(pr)
    print(f"    -- {label}")
    for g, (hits, tot) in sorted(groups.items(), key=lambda kv: str(kv[0])):
        rate = hits/tot
        p = stats.binomtest(hits, tot, BASE, alternative="two-sided").pvalue
        print(f"       {str(g):<8}{hits:>7}/{tot:<7}{rate*100:>7.2f}%  Lift={rate/BASE:.3f}  p={p:.4g}")

# ═══════════════════════════════════════════════════════════════
hr("F. 全部新增信号 FDR 汇总")
# ═══════════════════════════════════════════════════════════════
RESULTS.sort(key=lambda r: r["p"])
m_ = len(RESULTS)
print(f"  共 {m_} 个信号")
print(f"  {'信号':<28}{'码数/期':>9}{'命中率':>9}{'Lift':>8}{'p值':>11}{'BH-q':>10}{'判定':>8}")
for i, r in enumerate(RESULTS):
    q = min(r["p"] * m_ / (i + 1), 1.0)
    print(f"  {r['name']:<28}{r['size']:>9.1f}{r['rate']*100:>8.2f}%"
          f"{r['lift']:>8.3f}{r['p']:>11.4g}{q:>10.3g}{'✅' if q<0.05 else '❌':>8}")

_FH.flush()
print("\n  [完成]")
