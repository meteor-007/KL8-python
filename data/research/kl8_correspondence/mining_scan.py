#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""
KL8 全量规则挖掘扫描（按位置 × 特征 × 滞后）
- 数据：data/storage/raw/kl8_history_final.txt（2146 期，2020001–2026325）
- 每期 20 号升序；规则＝“特征相等”判定式，逐条算精确/经验基准、z、p
- 全局 BH-FDR(q=0.05) + 70/30 样本外复核
- 输出：out/mining_scan.json（汇总 + 近失规则 + 幸存规则 + 下一期信号）
"""
import json, math, re
from pathlib import Path
import numpy as np
from math import comb

HERE = Path(__file__).resolve().parent
DATA = HERE.parents[1] / 'storage' / 'raw' / 'kl8_history_final.txt'
OUT = HERE / 'out' / 'mining_scan.json'
OUT.parent.mkdir(parents=True, exist_ok=True)


def load():
    rows = {}
    for line in DATA.read_text(encoding='utf-8', errors='ignore').splitlines():
        line = line.strip()
        if not line:
            continue
        parts = line.split(',')
        if len(parts) < 3:
            continue
        try:
            period = int(parts[1].split(':')[-1].strip())
        except ValueError:
            continue
        nums = re.findall(r'\d+', parts[2].split(':')[-1])
        if len(nums) != 20:
            continue
        draw = sorted(int(x) for x in nums)
        if draw[0] < 1 or draw[-1] > 80 or len(set(draw)) != 20:
            continue
        rows[period] = draw
    periods = sorted(rows)
    X = np.array([rows[p] for p in periods], dtype=int)
    return np.array(periods), X


# ---------- 特征 ----------
def f_parity(v):    return np.asarray(v) % 2
def f_tailbig(v):   return (np.asarray(v) % 10 >= 5).astype(int)
def f_road(v):      return np.asarray(v) % 3
def f_half(v):      return (np.asarray(v) > 40).astype(int)
def f_band(v):      return (np.asarray(v) - 1) // 10

FEATS = {'parity': f_parity, 'tail_big': f_tailbig, 'road': f_road,
         'half': f_half, 'band': f_band}


def pmf(k):
    vs = np.arange(k, 80 - 20 + k + 1)
    ps = np.array([comb(v - 1, k - 1) * comb(80 - v, 20 - k) / comb(80, 20) for v in vs])
    return vs, ps


PMF = {k: pmf(k) for k in range(1, 21)}


def q_exact(k, feat):
    """位置 k 上特征 feat 的精确类别分布 {class: prob}"""
    vs, ps = PMF[k]
    fv = np.asarray(feat(vs))
    d = {}
    for c in np.unique(fv):
        d[int(c)] = float(ps[fv == c].sum())
    return d


def q_emp(arr):
    vals, cnts = np.unique(np.asarray(arr), return_counts=True)
    return {int(v): float(cnts[i] / len(arr)) for i, v in enumerate(vals)}


def p0_pair(qa, qb):
    return float(sum(pa * qb.get(c, 0.0) for c, pa in qa.items()))


def ztest(hits, p0):
    n = len(hits)
    r = float(np.mean(hits))
    se = math.sqrt(p0 * (1 - p0) / n) if 0 < p0 < 1 else 0.0
    z = (r - p0) / se if se > 0 else 0.0
    p = math.erfc(abs(z) / math.sqrt(2))
    return r, z, p


def bh(pvals, q=0.05):
    m = len(pvals)
    order = np.argsort(pvals)
    thresh = q * np.arange(1, m + 1) / m
    passed = np.asarray(pvals)[order] <= thresh
    rej = np.zeros(m, bool)
    if passed.any():
        kmax = int(np.nonzero(passed)[0].max())
        rej[order[:kmax + 1]] = True
    return rej


def main():
    periods, X = load()
    n = len(X)
    print(f"draws={n} period {periods[0]}..{periods[-1]}")

    rules = []  # dict: family, K target pos, j pred pos, lag, feat, rate, p0, z, p, hits

    # ---------- 族 T：同位置时间延续（L=1,2,3） ----------
    for k in range(1, 21):
        v = X[:, k - 1]
        for fname, feat in FEATS.items():
            fv = np.asarray(feat(v))
            qk = q_emp(fv)
            p0 = p0_pair(qk, qk)
            for L in (1, 2, 3):
                if n - L < 50:
                    continue
                hits = fv[:-L] == fv[L:]
                r, z, p = ztest(hits, p0)
                rules.append(dict(family='temporal', K=k, j=k, lag=L, feat=fname,
                                  rate=r, p0=p0, z=z, p=p, hits=hits.astype(np.uint8)))

    # ---------- 族 C：上期第 j 位 → 下期第 k 位（跨位时间） ----------
    for j in range(1, 21):
        vj = X[:, j - 1]
        for fname, feat in FEATS.items():
            fj = np.asarray(feat(vj))[:-1]
            for k in range(1, 21):
                vk = X[:, k - 1]
                fk = np.asarray(feat(vk))[1:]
                qj = q_emp(np.asarray(feat(X[:, j - 1])))
                qk = q_emp(np.asarray(feat(X[:, k - 1])))
                p0 = p0_pair(qj, qk)
                hits = fj == fk
                r, z, p = ztest(hits, p0)
                rules.append(dict(family='cross', K=k, j=j, lag=1, feat=fname,
                                  rate=r, p0=p0, z=z, p=p, hits=hits.astype(np.uint8)))

    # ---------- 族 X：上期三连位和值特征 → 下期第 k 位 ----------
    trio = {}
    for s in range(1, 19):  # 三连位起点
        ssum = X[:, s - 1] + X[:, s] + X[:, s + 1]
        for fname, feat in (('tail_big', f_tailbig), ('road', f_road)):
            ftr = np.asarray(feat(ssum))
            trio[(s, fname)] = (np.asarray(ftr), q_emp(ftr))
    for (s, fname) in trio:
        ftr, qtr = trio[(s, fname)]
        for k in range(1, 21):
            if s <= k <= s + 2:  # 目标位在橙球三元组内 → 依赖，剔除
                continue
            fk = np.asarray(FEATS[fname](X[:, k - 1]))
            qk = q_emp(fk)
            p0 = p0_pair(qtr, qk)
            hits = ftr[:-1] == fk[1:]
            r, z, p = ztest(hits, p0)
            rules.append(dict(family='trio', K=k, j=s, lag=1, feat=fname,
                              rate=r, p0=p0, z=z, p=p, hits=hits.astype(np.uint8)))

    # ---------- 族 G：全局盘面特征（和值尾/路、跨度、奇偶、重号、同尾） ----------
    S = X.sum(axis=1)
    span = X[:, -1] - X[:, 0]
    oddcnt = (X % 2).sum(axis=1)
    repcnt = np.array([len(set(X[i].tolist()) & set(X[i - 1].tolist())) if i > 0 else 0 for i in range(n)])
    same_tail = np.array([sum(c * (c - 1) // 2 for c in np.bincount(r % 10, minlength=10)) for r in X])
    gfeats = {
        'sum_tail_big': (S % 10 >= 5).astype(int),
        'sum_road': S % 3,
        'span_hi': (span > int(span.mean())).astype(int),
        'odd_hi': (oddcnt >= 11).astype(int),
        'rep_hi': (repcnt >= 6).astype(int),
        'same_tail_hi': (same_tail >= 18).astype(int),
    }
    for name, arr in gfeats.items():
        q = q_emp(arr)
        p0 = p0_pair(q, q)
        for L in (1, 2):
            hits = arr[:-L] == arr[L:]
            r, z, p = ztest(hits, p0)
            rules.append(dict(family='global', K=0, j=0, lag=L, feat=name,
                              rate=r, p0=p0, z=z, p=p, hits=hits.astype(np.uint8)))

    m = len(rules)
    pv = np.array([r['p'] for r in rules])
    # 期望命中 <10 的规则（如 band 强退化）不做显著性检验，避免正态近似失效
    testable = np.array([r['p0'] * len(r['hits']) >= 10 for r in rules], bool)
    rej = np.zeros(m, bool)
    idx = np.nonzero(testable)[0]
    if idx.size:
        rej[idx[bh(pv[idx])]] = True
    print(f"candidate rules = {m}; testable = {int(testable.sum())}; BH-rejected = {int(rej.sum())}")

    # ---------- 70/30：训练段选规则，样本外复核 ----------
    for i, r in enumerate(rules):
        h = r['hits']
        cut = int(0.7 * len(h))
        tr, oos = h[:cut], h[cut:]
        r['train_rate'], r['train_z'], r['train_p'] = ztest(tr, r['p0'])
        r_oos, z_oos, p_oos = ztest(oos, r['p0'])
        r['oos_rate'], r['oos_z'], r['oos_p'] = r_oos, z_oos, p_oos
        r['testable'] = bool(testable[i])
        r['cand'] = bool(testable[i] and r['train_p'] < 0.05)
        r['confirmed'] = bool(r['cand'] and r_oos > r['p0'] and p_oos < 0.05)
        r['confirmed_strict'] = bool(r['cand'] and r_oos > r['p0'] and p_oos < 0.01)
        r['robust'] = bool(rej[i]) and r_oos > r['p0'] and z_oos > 1.0
        del r['hits']

    # ---------- 汇总 ----------
    fam_count = {}
    for i, r in enumerate(rules):
        f = r['family']
        d = fam_count.setdefault(f, dict(n=0, testable=0, bh=0, cand=0, confirmed=0,
                                         robust=0, best_p=1.0))
        d['n'] += 1
        d['testable'] += int(r['testable'])
        d['bh'] += int(rej[i])
        d['cand'] += int(r['cand'])
        d['confirmed'] += int(r['confirmed'])
        d['robust'] += int(r['robust'])
        if r['testable']:
            d['best_p'] = min(d['best_p'], r['p'])

    top = sorted([r for r in rules if r['testable']], key=lambda r: r['p'])[:15]
    surv = [r for i, r in enumerate(rules) if rej[i]]
    rob = [r for r in rules if r['robust']]
    cand = [r for r in rules if r['cand']]
    conf = [r for r in rules if r['confirmed']]
    conf_strict = [r for r in rules if r['confirmed_strict']]

    def brief(r):
        return dict(family=r['family'], K=r['K'], j=r['j'], lag=r['lag'], feat=r['feat'],
                    rate=round(r['rate'], 5), p0=round(r['p0'], 5),
                    z=round(r['z'], 3), p=round(r['p'], 6),
                    train_rate=round(r['train_rate'], 4), train_p=round(r['train_p'], 5),
                    oos_rate=round(r['oos_rate'], 4), oos_z=round(r['oos_z'], 3),
                    oos_p=round(r['oos_p'], 5), cand=r['cand'],
                    confirmed=r['confirmed'], robust=r['robust'])

    res = dict(
        n_draws=n, period_first=int(periods[0]), period_last=int(periods[-1]),
        candidates=m, testable=int(testable.sum()),
        bh_family_size=m, bh_rejected=int(rej.sum()),
        train_candidates=len(cand), oos_confirmed=len(conf),
        oos_confirmed_strict=len(conf_strict), robust=int(len(rob)),
        families=fam_count,
        top15=[brief(r) for r in top],
        survivors=[brief(r) for r in surv],
        robust_list=[brief(r) for r in rob],
    )
    # 幸存规则对下一期（2026326）的信号
    sig = []
    for r in surv:
        if r['family'] == 'temporal':
            pred = int(FEATS[r['feat']](X[n - 1 - (r['lag'] - 1), r['K'] - 1]))
            sig.append(dict(rule=brief(r), signal=f"{r['feat']}(第{r['K']}位)= {pred}"))
        elif r['family'] == 'cross':
            pred = int(FEATS[r['feat']](X[n - 1, r['j'] - 1]))
            sig.append(dict(rule=brief(r), signal=f"{r['feat']}(第{r['K']}位)= {pred}"))
        elif r['family'] == 'trio':
            pred = int(FEATS[r['feat']](X[n - 1, r['j'] - 1] + X[n - 1, r['j']] + X[n - 1, r['j'] + 1]))
            sig.append(dict(rule=brief(r), signal=f"{r['feat']}(第{r['K']}位)= {pred}"))
        else:
            arr = gfeats[r['feat']]
            pred = int(arr[n - 1 - (r['lag'] - 1)])
            sig.append(dict(rule=brief(r), signal=f"{r['feat']}@2026326= {pred}"))
    res['signals_2026326'] = sig

    OUT.write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding='utf-8')
    print(json.dumps(dict(candidates=m, testable=int(testable.sum()),
                          bh=int(rej.sum()), cand=len(cand),
                          confirmed=len(conf), confirmed_strict=len(conf_strict),
                          robust=len(rob), signals=len(sig),
                          families=fam_count), ensure_ascii=False, indent=1))
    print('top3:', [(r['family'], r['K'], r['j'], r['lag'], r['feat'],
                     round(r['p'], 6), round(r['rate'], 4), round(r['p0'], 4),
                     round(r['train_p'], 4), round(r['oos_p'], 4)) for r in top[:3]])


if __name__ == '__main__':
    main()