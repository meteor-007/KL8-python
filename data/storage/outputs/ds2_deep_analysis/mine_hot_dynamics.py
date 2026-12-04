# -*- coding: utf-8 -*-
"""
用户新假设专项审计: 「数据来自热码统计 → 突破口在热码/选号过程」
上一轮测过: D2集合 vs 开奖(覆盖率幻觉)、LightGBM、418项穷举
本轮新测维度(全部严格 walk-forward, 只看 t 之前的数据预测 t):
  A. 热码排名裸测(2062期): 近W期频次Top-K 下一期命中率   <- 用户假设的最直白形式
  B. 热榜动态(153期): 新上榜 vs 霸榜 谁准; Excel星标 vs 裸频次Top20 谁强
  C. D2格子动态(153期): 新进格/被踢出/一直蹲坑 的当期命中率
  D. 逐号码解剖(153期, 80个): 「该号在D2内」vs「在D2外」的胜率差
  E. 赌徒谬误: D2当期命中数 是否预测 下期命中数(补回效应)
全部 p 值做 BH-FDR 全局校正, 并报告随机期望的假阳性数。
"""
import json, math, sys
from collections import defaultdict
import numpy as np
from scipy import stats

OUT = open(r"outputs\ds2_deep_analysis\mine_hot_dynamics_out.txt", "w", encoding="utf-8")
def P(*a):
    s = " ".join(str(x) for x in a)
    print(s); OUT.write(s + "\n")

# ---------- 数据加载 ----------
recs = json.load(open(r"outputs\ds2_deep_analysis\raw_records.json", encoding="utf-8"))
hist = {}   # period(str) -> list[int] 20码
for line in open(r"kl8_history_final.txt", encoding="utf-8"):
    line = line.strip()
    if not line.startswith("date:"): continue
    parts = dict(kv.split(":", 1) for kv in line.split(",", 2)[1:])
    per = parts["period"]; nums = [int(x) for x in parts["numbers"].split("-")]
    hist[per] = sorted(nums)
periods_all = sorted(hist.keys())            # 2062期, 升序
draw_matrix = np.zeros((len(periods_all), 81), dtype=np.int8)
for i, per in enumerate(periods_all):
    for n in hist[per]: draw_matrix[i, n] = 1

excel_issues = sorted({r["issue"] for r in recs if r["issue"] in hist})   # 153期
P("=" * 80)
P("数据: 开奖 %d 期 (%s~%s) | Excel 有效 %d 期" % (len(periods_all), periods_all[0], periods_all[-1], len(excel_issues)))
P("基线: 任意固定K码池, 单码命中率=25.00%%, 每期期望命中=0.25K")
P("本轮全部检验数将在结尾统一做 BH-FDR 校正")

ALL_TESTS = []   # (name, p, lift, note)
def ztest_pool(hit, pool_sizes, name, note=""):
    """对变长码池序列做汇总检验: 期望=0.25*|G_t|, 方差=超几何"""
    hit = float(hit); K = np.asarray(pool_sizes, dtype=float)
    exp = 0.25 * K.sum()
    var = (K * 0.25 * 0.75 * (80.0 - 20.0) / (80.0 - 1.0)).sum()
    z = (hit - exp) / math.sqrt(var) if var > 0 else 0.0
    p = 2 * stats.norm.sf(abs(z))
    lift = hit / exp if exp > 0 else float("nan")
    ALL_TESTS.append((name, p, lift, note))
    P("  %-40s 命中=%7.0f 期望=%7.1f Lift=%.3f  z=%+.2f  p=%.4f" % (name, hit, exp, lift, z, p))
    return p, lift

# ---------- A. 热码排名裸测 (2062期) ----------
P("\n" + "=" * 80)
P("A. 「热码统计」最直白形式: 近W期最热Top-K, 下一期中几个? (2062期 walk-forward)")
P("=" * 80)
T = len(periods_all)
cs = np.vstack([np.zeros((1, 81), dtype=np.int32), np.cumsum(draw_matrix, axis=0, dtype=np.int32)])
for W in (5, 10, 20, 30, 50, 100):
    for K in (10, 20):
        hit = 0.0; sizes = []; nper = 0
        for t in range(W, T):
            cnt = cs[t] - cs[t - W]                       # 近W期每号出现次数
            top = np.argsort(-cnt, kind="stable")[:K]     # 频次降序(并列按号码小在前)
            top = top[top > 0]
            hit += draw_matrix[t, top].sum(); sizes.append(len(top)); nper += 1
        ztest_pool(hit, sizes, "近%d期最热Top%d → 下期" % (W, K), "期数=%d" % nper)
# 冷码侧 + 遗漏侧 作对照
for W in (20, 50):
    hit = 0.0; sizes = []
    for t in range(W, T):
        cnt = cs[t] - cs[t - W]
        bot = np.argsort(cnt, kind="stable")[:20]; bot = bot[bot > 0]
        hit += draw_matrix[t, bot].sum(); sizes.append(len(bot))
    ztest_pool(hit, sizes, "近%d期最冷Bottom20 → 下期" % W)
# 当前遗漏最大Top20 (项目已验证的遗漏动量口径, 作正面对照)
hit = 0.0; sizes = []
last_seen = np.full(81, -1, dtype=np.int32)
for t in range(T):
    if t > 0:
        om = np.where(last_seen >= 0, t - last_seen, 0); om[0] = -1
        top = np.argsort(-om, kind="stable")[:20]; top = top[top > 0]
        hit += draw_matrix[t, top].sum(); sizes.append(len(top))
    last_seen[draw_matrix[t] == 1] = t
ztest_pool(hit, sizes, "当前遗漏最大Top20 → 下期 [已验证正信号对照]")

# ---------- 预备: Excel 每期 D2集合/星标集合 ----------
d2_sets, star_sets, d1_sets = {}, {}, {}
for iss in excel_issues:
    rs = [r for r in recs if r["issue"] == iss]
    d2_sets[iss] = {r["num"] for r in rs if r["dtype"] == 2}
    d1_sets[iss] = {r["num"] for r in rs if r["dtype"] == 1}
    star_sets[iss] = {r["num"] for r in rs if r["is_star"]}

# ---------- B. 热榜动态 ----------
P("\n" + "=" * 80)
P("B. 热榜『流动』有没有信息: 新上榜/霸榜/下榜 (153期, 星标=热码标记)")
P("=" * 80)
tenure = defaultdict(int)
buck_hit = defaultdict(float); buck_n = defaultdict(float)
new_hit = new_n = drop_hit = drop_n = 0.0
prev_star = None
for iss in excel_issues:
    win = set(hist[iss]); cur = star_sets[iss]
    for n in cur:
        tenure[n] = tenure[n] + 1 if (prev_star and n in prev_star) else 1
        b = "1新上榜" if tenure[n] == 1 else ("2-3期" if tenure[n] <= 3 else ("4-7期" if tenure[n] <= 7 else "8期+霸榜"))
        buck_n[b] += 1; buck_hit[b] += (n in win)
        if tenure[n] == 1: new_n += 1; new_hit += (n in win)
    if prev_star:
        for n in prev_star - cur:
            drop_n += 1; drop_hit += (n in win)   # 刚下榜的号当期照开?
    for n in set(tenure) - cur: tenure[n] = 0
    prev_star = cur
for b in ("1新上榜", "2-3期", "4-7期", "8期+霸榜"):
    ztest_pool(buck_hit[b], [buck_n[b]], "星标·霸榜%s 命中率" % b, "码次=%d" % buck_n[b])
ztest_pool(drop_hit, [drop_n], "刚被踢出热榜的号(当期)")
# Excel星标(每期~20) vs 裸频次Top20 同期对比
pos = {p: i for i, p in enumerate(periods_all)}
hit_s, hit_f, sizes_s, sizes_f = 0.0, 0.0, [], []
for iss in excel_issues:
    t = pos[iss]; win = draw_matrix[t]
    hit_s += sum(1 for n in star_sets[iss] if win[n]); sizes_s.append(len(star_sets[iss]))
    cnt = cs[t] - cs[max(t - 20, 0)]
    top = np.argsort(-cnt, kind="stable")[:20]; top = top[top > 0]
    hit_f += win[top].sum(); sizes_f.append(len(top))
P("  [同期对比] Excel热码星标(每期%.1f码) vs 裸近20期频次Top20:" % (np.mean(sizes_s)))
ztest_pool(hit_s, sizes_s, "Excel星标热码(你的数据源)")
ztest_pool(hit_f, sizes_f, "裸频次Top20(无加工)")

# ---------- C. D2 格子动态 ----------
P("\n" + "=" * 80)
P("C. 数据源2格子『换血』有没有信息: 新进格/被踢出/蹲坑时长 (153期)")
P("=" * 80)
prev_d2 = None; ten2 = defaultdict(int)
cat_hit = defaultdict(float); cat_n = defaultdict(float)
ten_hit = defaultdict(float); ten_n = defaultdict(float)
for iss in excel_issues:
    win = set(hist[iss]); cur = d2_sets[iss]
    for n in cur:
        ten2[n] = ten2[n] + 1 if (prev_d2 and n in prev_d2) else 1
        c = "新进格子" if ten2[n] == 1 else "一直蹲坑"
        cat_n[c] += 1; cat_hit[c] += (n in win)
        tb = "1期" if ten2[n] == 1 else ("2-5期" if ten2[n] <= 5 else ("6-20期" if ten2[n] <= 20 else "21期+钉子户"))
        ten_n[tb] += 1; ten_hit[tb] += (n in win)
    if prev_d2:
        for n in prev_d2 - cur:
            cat_n["刚被踢出"] += 1; cat_hit["刚被踢出"] += (n in win)
    for n in set(ten2) - cur: ten2[n] = 0
    prev_d2 = cur
for c in ("新进格子", "一直蹲坑", "刚被踢出"):
    ztest_pool(cat_hit[c], [cat_n[c]], "格子动态·%s" % c, "码次=%d" % cat_n[c])
for tb in ("1期", "2-5期", "6-20期", "21期+钉子户"):
    ztest_pool(ten_hit[tb], [ten_n[tb]], "蹲坑时长·%s" % tb, "码次=%d" % ten_n[tb])

# ---------- D. 逐号码: 在D2内 vs 外 ----------
P("\n" + "=" * 80)
P("D. 逐号码解剖: 「这个号在D2里时」是不是比「不在时」更常开? (80个号码)")
P("=" * 80)
per_num = []
for n in range(1, 81):
    a = b = c = d = 0
    for iss in excel_issues:
        win = n in hist[iss]; inside = n in d2_sets[iss]
        if inside and win: a += 1
        elif inside: b += 1
        elif win: c += 1
        else: d += 1
    if a + b < 10 or c + d < 10: continue
    p = stats.fisher_exact([[a, b], [c, d]])[1]
    rin = a / (a + b); rout = c / (c + d)
    per_num.append((n, rin, rout, p))
per_num.sort(key=lambda x: x[3])
P("  偏离最大的5个号(号码: D2内胜率 vs D2外胜率, raw-p):")
for n, rin, rout, p in per_num[:5]:
    P("    %2d号: 内%.1f%% vs 外%.1f%%  p=%.4f" % (n, 100 * rin, 100 * rout, p))
for n, rin, rout, p in per_num:
    ALL_TESTS.append(("逐号码 #%d D2内vs外" % n, p, rin / 0.25, "in_n=%d" % (int(round(rin * 1000)),)))
pn = np.array([x[3] for x in per_num])
P("  80号中 raw p<0.05 的: %d 个 (随机期望 %.1f 个)" % ((pn < 0.05).sum(), 0.05 * len(pn)))

# ---------- E. 赌徒谬误 ----------
P("\n" + "=" * 80)
P("E. 赌徒谬误检验: D2 本期中得少, 下期会『多中补回来』吗?")
P("=" * 80)
hits = [len(d2_sets[iss] & set(hist[iss])) for iss in excel_issues]
hits = np.array(hits, dtype=float)
r1 = np.corrcoef(hits[:-1], hits[1:])[0, 1]
zz = r1 * math.sqrt(len(hits) - 3); p1 = 2 * stats.norm.sf(abs(zz))
ALL_TESTS.append(("D2命中数 lag-1 自相关", p1, float("nan"), "r=%.3f" % r1))
P("  D2逐期命中数 lag-1 自相关 r=%+.3f (0=前后两期毫无关系)  p=%.4f" % (r1, p1))
low = hits[:-1] <= 14; high = hits[:-1] >= 18
P("  本期命中≤14(偏少) → 下期平均命中 = %.2f (总体均值 %.2f)" % (hits[1:][low].mean(), hits.mean()))
P("  本期命中≥18(偏多) → 下期平均命中 = %.2f" % hits[1:][high].mean())

# ---------- 全局 FDR ----------
P("\n" + "=" * 80)
P("全局校正: 本轮共 %d 项检验, 纯随机下期望出现 p<0.05 的个数 = %.1f" % (len(ALL_TESTS), 0.05 * len(ALL_TESTS)))
P("=" * 80)
ps = np.array([t[1] for t in ALL_TESTS]); order = np.argsort(ps)
m = len(ps); bh = np.empty(m)
for rank, idx in enumerate(order, 1): bh[idx] = ps[idx] * m / rank
bh = np.minimum.accumulate(bh[order][::-1])[::-1][np.argsort(order)] if m else bh
bh = np.minimum(bh, 1.0)
survivors = [(ALL_TESTS[i][0], ps[i], bh[i]) for i in range(m) if bh[i] < 0.05]
P("  BH-FDR(q<0.05) 存活: %d 项" % len(survivors))
for name, p, q in survivors: P("    ✅ %s  p=%.5f q=%.5f" % (name, p, q))
top5 = sorted(range(m), key=lambda i: ps[i])[:5]
P("  raw p 最小的5项(未校正):")
for i in top5:
    t = ALL_TESTS[i]
    P("    %-42s p=%.5f  BH-q=%.4f  %s" % (t[0], t[1], bh[i], t[3]))
OUT.close()
print("\n-> 已写出 outputs\\ds2_deep_analysis\\mine_hot_dynamics_out.txt")
