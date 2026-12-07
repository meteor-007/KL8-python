#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""深度挖掘 KL8 形态序列（重码/边码/连码/马步/隔期重码/隔一边码/上期关联）。

数据：2020001–2026325 真实开奖（parse_other_numbers.load_history，2145 期；2020 年仅 64 期）
输出：data/storage/points/pattern_research.json

模块：
  A 描述统计：观测均值 vs 随机基线（逐期结构固定、本期随机 20 码）的 z/p、方差比
  B 序列结构：滞后自相关（全样本+分半）、游程、三分位转移、含池大小的偏相关
  C 候选池回测：重码池/±1 池/±2 池/并集池，逐期命中 vs 期望，累计超额
  D 号码级：频率卡方、遗漏值(gap)分桶后下期出现率
  E 2026 点位 20 码与形态/候选池的耦合
  F 分半稳健性：弱信号在前后两半是否复现
用法：python data/scripts/ops/pattern_research.py
"""
import json
import math
import os
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from parse_other_numbers import load_history  # noqa: E402

ROOT = os.path.abspath(os.path.join(HERE, "..", "..", ".."))
OUT = os.path.join(ROOT, "data", "storage", "points", "pattern_research.json")
LEDGERS = [
    os.path.join(ROOT, "data", "storage", "raw", "daily_points.txt"),
    os.path.join(ROOT, "data", "archive", "storage_legacy", "raw", "daily_points.txt"),
]
MAXN = 80
COLS = ["rep", "edge", "lian", "horse", "rep2", "edge2", "assoc", "cand"]


def normalize(draw):
    return sorted(set(int(x) for x in draw))


def shift_mask(mask, k):
    out = np.zeros_like(mask)
    if k > 0:
        out[k:] = mask[:-k]
    else:
        out[:k] = mask[-k:]
    return out


def geometry(prev_mask):
    c1 = shift_mask(prev_mask, 1) | shift_mask(prev_mask, -1)
    c2 = shift_mask(prev_mask, 2) | shift_mask(prev_mask, -2)
    return c1, c2


def counts_from_masks(cur_mask_vec, prev_mask, prev2_mask=None):
    c1, c2 = geometry(prev_mask)
    rep = cur_mask_vec[:, prev_mask].sum(1)
    cand = cur_mask_vec[:, c1].sum(1)
    rep_c1 = (cur_mask_vec[:, prev_mask & c1]).sum(1)
    edge = cand - rep_c1
    horse = cur_mask_vec[:, c2].sum(1)
    idx = np.argwhere(cur_mask_vec)
    rows, cols = idx[:, 0], idx[:, 1]
    order = np.lexsort((cols, rows))
    rows, cols = rows[order], cols[order]
    same = np.diff(rows) == 0
    consec = np.zeros(len(cols) - 1, dtype=bool)
    consec[same] = np.diff(cols)[same] == 1
    starts = consec.copy()
    starts[1:] &= ~(consec[:-1] & same[1:])
    runs = np.bincount(rows[1:][starts], minlength=cur_mask_vec.shape[0]).astype(float)
    if prev2_mask is not None:
        d1, _ = geometry(prev2_mask)
        rep2 = cur_mask_vec[:, prev2_mask].sum(1)
        edge2 = cur_mask_vec[:, d1].sum(1) - (cur_mask_vec[:, prev2_mask & d1]).sum(1)
    else:
        rep2 = np.zeros(cur_mask_vec.shape[0])
        edge2 = np.zeros(cur_mask_vec.shape[0])
    assoc = rep + edge
    return rep, edge, runs, horse, rep2, edge2, assoc, cand, rep_c1


def null_distribution(prev_mask, prev2_mask, n_samples=4000, seed=20261207):
    rng = np.random.default_rng(seed)
    cur = np.zeros((n_samples, MAXN + 1), dtype=bool)
    pick = np.argsort(rng.random((n_samples, MAXN)), axis=1)[:, :20] + 1
    cur[np.arange(n_samples)[:, None], pick] = True
    arrs = counts_from_masks(cur, prev_mask, prev2_mask)
    out = {}
    for name, a in zip(COLS + ["rep_c1"], arrs):
        out[name] = {"mean": float(np.mean(a)), "std": float(np.std(a, ddof=1))}
    return out


def zscore(obs_mean, mean, std, n):
    se = std / math.sqrt(n) if std else 0.0
    z = (obs_mean - mean) / se if se else 0.0
    p = math.erfc(abs(z) / math.sqrt(2)) if se else 1.0
    return round(z, 2), round(p, 6)


def autocorr(x, k=1):
    x = np.asarray(x, dtype=float)
    if len(x) <= k + 2:
        return 0.0
    a, b = x[:-k], x[k:]
    if a.std() == 0 or b.std() == 0:
        return 0.0
    return float(np.corrcoef(a, b)[0, 1])


def perm_p(x, stat, n=4000, seed=7):
    rng = np.random.default_rng(seed)
    arr = np.asarray(x, dtype=float)
    obs = stat(arr)
    hits = 0
    for _ in range(n):
        if abs(stat(rng.permutation(arr))) >= abs(obs):
            hits += 1
    return round(obs, 4), round((hits + 1) / (n + 1), 4)


def runs_test(x):
    x = np.asarray(x, dtype=float)
    med = np.median(x)
    s = x > med
    runs = 1 + int((s[1:] != s[:-1]).sum())
    n1 = int(s.sum())
    n2 = int(len(s) - n1)
    if n1 == 0 or n2 == 0:
        return 0.0
    mu = 2 * n1 * n2 / (n1 + n2) + 1
    var = 2 * n1 * n2 * (2 * n1 * n2 - n1 - n2) / ((n1 + n2) ** 2 * (n1 + n2 - 1))
    return round((runs - mu) / math.sqrt(var), 2)


def partial_corr(x, y, z):
    x, y, z = (np.asarray(v, dtype=float) for v in (x, y, z))
    def resid(a):
        b = np.polyfit(z, a, 1)
        return a - (b[0] * z + b[1])
    rx, ry = resid(x), resid(y)
    return float(np.corrcoef(rx, ry)[0, 1])


def max_dd(cum):
    peak = np.maximum.accumulate(cum)
    return float(np.min(cum - peak))


def load_ledger_points():
    rows = []
    for path in LEDGERS:
        if not os.path.exists(path):
            continue
        with open(path, encoding="utf-8") as fh:
            for line in fh:
                line = line.strip()
                if not line or "period:" not in line or "points:" not in line:
                    continue
                try:
                    period = line.split("period:")[1].split(",")[0].strip()
                    pts = [int(x) for x in line.split("points:")[1].replace("-", " ").split()]
                except Exception:
                    continue
                rows.append((period, pts))
        break
    rows.sort(key=lambda r: int(r[0]))
    return rows


def main():
    h = load_history()
    periods = sorted(h, key=lambda p: int(p))
    draws = [normalize(h[p]) for p in periods]
    T = len(draws)
    masks = np.zeros((T, MAXN + 1), dtype=bool)
    for i, d in enumerate(draws):
        masks[i, d] = True

    # ---------- 观测序列 ----------
    series = {k: [] for k in COLS}
    pool = {"pm1": [], "pm2": [], "union": []}
    npool = []
    for t in range(1, T):
        pm = masks[t - 1]
        pm2 = masks[t - 2] if t >= 2 else None
        vals = counts_from_masks(masks[t:t + 1], pm, pm2)
        for k, v in zip(COLS, vals[:8]):
            series[k].append(float(np.ravel(v)[0]))
        c1, c2 = geometry(pm)
        pool["pm1"].append(int(c1.sum()))
        pool["pm2"].append(int(c2.sum()))
        pool["union"].append(int((c1 | c2).sum()))
        npool.append(int((pm | c1).sum()))

    # 空分布（用真实上期/上上期结构平均）
    nulls = [null_distribution(masks[t - 1], masks[t - 2], n_samples=3000) for t in range(2, 42)]
    null = {k: {"mean": float(np.mean([x[k]["mean"] for x in nulls])),
                "std": float(np.mean([x[k]["std"] for x in nulls]))} for k in nulls[0]}

    desc = {}
    n = len(series["rep"])
    for k in COLS:
        v = np.array(series[k])
        z, p = zscore(float(v.mean()), null[k]["mean"], null[k]["std"], n)
        desc[k] = {"obs_mean": round(float(v.mean()), 4), "obs_std": round(float(v.std(ddof=1)), 3),
                   "null_mean": round(null[k]["mean"], 4), "null_std": round(null[k]["std"], 3),
                   "var_ratio": round(float(v.var(ddof=1)) / null[k]["std"] ** 2, 3),
                   "z": z, "p": p, "min": int(v.min()), "max": int(v.max())}

    # ---------- B 序列结构 ----------
    struct = {}
    half = n // 2
    for k in COLS:
        v = series[k]
        lag1, p1 = perm_p(v, lambda a: autocorr(a, 1), n=2000)
        lag2 = round(autocorr(v, 2), 4)
        struct[k] = {"lag1": round(lag1, 4), "lag1_perm_p": p1, "lag2": lag2,
                     "runs_z": runs_test(v),
                     "lag1_half1": round(autocorr(v[:half], 1), 4),
                     "lag1_half2": round(autocorr(v[half:], 1), 4)}
    cross = {}
    for i, a in enumerate(["rep", "edge", "horse", "assoc", "lian"]):
        for b in ["rep", "edge", "horse", "assoc", "lian"][i + 1:]:
            cross[f"{a}-{b}"] = round(float(np.corrcoef(series[a], series[b])[0, 1]), 3)
    lag_cross = {}
    for a in ["rep", "horse", "edge2", "lian"]:
        for b in ["rep", "horse", "edge", "assoc"]:
            lag_cross[f"{a}->{b}"] = round(float(np.corrcoef(np.asarray(series[a][:-1]), np.asarray(series[b][1:]))[0, 1]), 3)
    # lian_t -> assoc_{t+1}：原始相关 vs 控制 |N_t| 后的偏相关
    lian = np.asarray(series["lian"])
    assoc = np.asarray(series["assoc"])
    nxt = np.asarray(npool[:-1], dtype=float)
    lian_assoc = {"raw": round(float(np.corrcoef(lian[:-1], assoc[1:])[0, 1]), 3),
                  "partial_controlling_pool_size": round(partial_corr(lian[:-1], assoc[1:], nxt), 3),
                  "corr_poolsize_assoc_next": round(float(np.corrcoef(nxt, assoc[1:])[0, 1]), 3)}
    trans = {}
    for k in ["rep", "horse", "edge", "assoc"]:
        q = np.quantile(series[k], [1 / 3, 2 / 3])
        lv = [0 if x <= q[0] else (1 if x <= q[1] else 2) for x in series[k]]
        mat = np.zeros((3, 3))
        for i in range(len(lv) - 1):
            mat[lv[i], lv[i + 1]] += 1
        trans[k] = np.round(mat / mat.sum(1, keepdims=True), 3).tolist()

    # ---------- C 候选池回测 ----------
    hits = {
        "rep": np.array(series["rep"]),
        "pm1": np.array(series["cand"]),
        "pm2": np.array(series["horse"]),
        "union": np.array([masks[t][geometry(masks[t - 1])[0] | geometry(masks[t - 1])[1]].sum() for t in range(1, T)]),
    }
    strategy = {}
    cum = {}
    for name, hs in hits.items():
        size = {"rep": np.full(n, 20), "pm1": np.array(pool["pm1"]),
                "pm2": np.array(pool["pm2"]), "union": np.array(pool["union"])}[name]
        exp = 20 * size / 80
        ex = hs - exp
        se = float(np.std(ex, ddof=1) / math.sqrt(n))
        cum[name] = np.cumsum(ex)
        strategy[name] = {"pool_mean": round(float(size.mean()), 2), "mean_hits": round(float(hs.mean()), 3),
                          "expected_hits": round(float(exp.mean()), 3),
                          "lift": round(float(hs.sum() / exp.sum()), 4),
                          "excess_total": round(float(ex.sum()), 1),
                          "t_stat": round(float(ex.sum() / (se * n)) if se else 0, 2),
                          "max_drawdown": round(max_dd(cum[name]), 1)}

    # ---------- D 号码级 ----------
    freq = masks[1:].sum(0)[1:]
    znum = (freq - n * 0.25) / math.sqrt(n * 0.25 * 0.75)
    num = {"chi2": round(float((znum ** 2).sum()), 1), "df": 79,
           "max_abs_z": round(float(np.max(np.abs(znum))), 2),
           "bonferroni_z_crit": round(float(1.96 + 2.5), 2),
           "top5": [[int(i + 1), round(float(znum[i]), 2)] for i in np.argsort(znum)[-5:][::-1]],
           "bottom5": [[int(i + 1), round(float(znum[i]), 2)] for i in np.argsort(znum)[:5]]}

    gaps, last = {}, {}
    for t in range(T - 1):
        for nn in range(1, 81):
            if masks[t, nn]:
                last[nn] = t
        for nn in range(1, 81):
            if masks[t, nn] or nn not in last:
                continue
            g = t - last[nn]
            bucket = "0-5" if g <= 5 else "6-10" if g <= 10 else "11-15" if g <= 15 else "16-25" if g <= 25 else "26-40" if g <= 40 else "41+"
            gaps.setdefault(bucket, [0, 0])
            gaps[bucket][1] += 1
            if masks[t + 1, nn]:
                gaps[bucket][0] += 1
    gap_table = {b: {"rate": round(hit / tot, 4), "n": tot,
                     "z_vs_025": round((hit / tot - 0.25) / math.sqrt(0.25 * 0.75 / tot), 2)}
                 for b, (hit, tot) in gaps.items()}

    # ---------- E 2026 点位耦合 ----------
    pts_rows = load_ledger_points()
    idx_of = {p: i for i, p in enumerate(periods)}
    hits_p, overlap = [], []
    for period, pts in pts_rows:
        if period not in idx_of:
            continue
        t = idx_of[period]
        if t == 0:
            continue
        c1, c2 = geometry(masks[t - 1])
        ptset = set(pts)
        hits_p.append(int(masks[t][pts].sum()))
        overlap.append(len(ptset & {i for i in range(1, 81) if c2[i]}))
    point_stats = {}
    if hits_p:
        arr = np.array(hits_p)
        point_stats = {
            "n_periods": len(hits_p),
            "hits_mean": round(float(arr.mean()), 3),
            "hits_expected_random": 5.0,
            "hits_std": round(float(arr.std(ddof=1)), 3),
            "hits_z_vs_5": round((float(arr.mean()) - 5) / (arr.std(ddof=1) / math.sqrt(len(arr))), 2),
            "autocorr_lag1": round(autocorr(hits_p, 1), 3),
            "horse_pool_overlap_mean": round(float(np.mean(overlap)), 2),
            "horse_pool_overlap_expected": round(20 * float(np.mean(pool["pm2"])) / 80, 2),
            "hits_dist": {str(k): int((arr == k).sum()) for k in range(0, 11)},
        }

    # ---------- G 随机对照（同长度 iid 20/80，作为同口径基线） ----------
    rng = np.random.default_rng(20261207)
    sm = np.zeros((T, MAXN + 1), dtype=bool)
    for i in range(T):
        sm[i, rng.choice(MAXN, 20, replace=False) + 1] = True
    sim_series = {k: [] for k in COLS}
    sim_pool2 = []
    for t in range(1, T):
        vals = counts_from_masks(sm[t:t + 1], sm[t - 1], sm[t - 2] if t >= 2 else None)
        for k, v in zip(COLS, vals[:8]):
            sim_series[k].append(float(np.ravel(v)[0]))
        sim_pool2.append(int(geometry(sm[t - 1])[1].sum()))
    sim_series = {k: np.array(v) for k, v in sim_series.items()}
    sim_ex = sim_series["horse"] - 20 * np.array(sim_pool2) / 80
    synthetic = {
        "means": {k: round(float(v.mean()), 3) for k, v in sim_series.items()},
        "horse_lift_vs_20_80": round(float(sim_series["horse"].sum() / (20 * np.array(sim_pool2) / 80).sum()), 4),
        "horse_t": round(float(sim_ex.sum() / (sim_ex.std(ddof=1) * math.sqrt(len(sim_ex)))), 2),
        "lian_edge_next": round(float(np.corrcoef(sim_series["lian"][:-1], sim_series["edge"][1:])[0, 1]), 3),
        "rep_edge_same": round(float(np.corrcoef(sim_series["rep"], sim_series["edge"])[0, 1]), 3),
    }

    # ---------- F 分半稳健性 ----------
    pool_arr = np.asarray(npool, dtype=float)
    robustness = {
        "rep_lag1": [round(autocorr(series["rep"][:half], 1), 4), round(autocorr(series["rep"][half:], 1), 4)],
        "runs_rep": [runs_test(series["rep"][:half]), runs_test(series["rep"][half:])],
        "edge2_mean": [round(float(np.mean(series["edge2"][:half])), 3), round(float(np.mean(series["edge2"][half:])), 3)],
        "cand_mean": [round(float(np.mean(series["cand"][:half])), 3), round(float(np.mean(series["cand"][half:])), 3)],
        "lian_assoc_raw": [round(float(np.corrcoef(lian[:half - 1], assoc[1:half])[0, 1]), 3),
                           round(float(np.corrcoef(lian[half:-1], assoc[half + 1:])[0, 1]), 3)],
        "lian_assoc_partial": [round(partial_corr(lian[:half - 1], assoc[1:half], pool_arr[:half - 1]), 3),
                               round(partial_corr(lian[half:-1], assoc[half + 1:], pool_arr[half:-1]), 3)],
    }

    result = {
        "range": {"first": periods[0], "last": periods[-1], "n": n, "draws": T,
                  "note": "2020 年仅 64 期（自 2020-10 左右），其余年份整年；数据源=源文件历史表"},
        "null_model": {k: {kk: round(vv, 3) for kk, vv in v.items()} for k, v in null.items()},
        "A_descriptive": desc,
        "B_serial": {"autocorr": struct, "cross_same_period": cross, "cross_lag1": lag_cross,
                     "lian_assoc_next": lian_assoc, "tercile_transition": trans},
        "C_strategy": strategy,
        "D_number": {"freq_chi2": num, "gap_next_rate": gap_table},
        "E_points_coupling": point_stats,
        "F_robustness": robustness,
        "G_synthetic_control": synthetic,
    }
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    with open(OUT, "w", encoding="utf-8") as fh:
        json.dump(result, fh, ensure_ascii=False, indent=1)
    print(json.dumps({k: result[k] for k in ["range", "C_strategy", "E_points_coupling", "F_robustness"]}, ensure_ascii=False, indent=1))


def sqrt_n(n):
    return math.sqrt(n)


if __name__ == "__main__":
    main()