# -*- coding: utf-8 -*-
"""多维度融合选号器：把点位/三高/胆组/胆尾/杀号/形态/遗漏融合成一个分数，
给出每期推荐 20 码，并做 point-in-time 回测（只用开奖前已知的信号）。

子命令：
  pick --period 2026327            输出该期推荐 20 码 + 每个号码的入选理由
  backtest                         在 2026089–2026326 上回测若干策略
  --weights k=v,...                覆盖默认权重

产物：data/storage/points/fusion_pick.json（推荐）/ fusion_backtest.json（回测）
"""
from __future__ import annotations

import argparse
import csv
import json
import math
from pathlib import Path

BASE = Path(__file__).resolve().parent
DATA = BASE.parent.parent
POINTS_CSV = DATA / "storage" / "points" / "points_from_sources.csv"
TRI_JSON = DATA / "storage" / "points" / "tri_high_points.json"
OTHER_JSON = DATA / "storage" / "points" / "other_numbers_history.json"
PICK_OUT = DATA / "storage" / "points" / "fusion_pick.json"
LEDGER = DATA / "storage" / "points" / "fusion_picks.csv"
TUNED = DATA / "storage" / "points" / "fusion_tuned.json"


def weights():
    # 默认用平衡先验；tune 的权重只在训练集内有效（验证集 4.73 vs 源表 4.74），不作为默认
    return dict(DEFAULT_W)


def record(args):
    """把当期融合 20 码写入对账台账（已存在则不重复写）。"""
    draws = load_draws()
    periods = sorted(draws)
    points, tri, other = load_points(), load_tri(), load_other()
    w = weights()
    p = args.period
    feats = features(p, periods, draws, points, tri, other)
    picks = pick(score(feats, w))
    import csv as _csv
    rows = []
    if LEDGER.exists():
        rows = list(_csv.DictReader(open(LEDGER, encoding="utf-8-sig")))
    if any(r["period"] == p for r in rows):
        print(f"{p} 已在台账中")
    else:
        rows.append({"period": p, "picks": " ".join(f"{n:02d}" for n in picks),
                     "hits": "", "source20": " ".join(f"{n:02d}" for n in points.get(p, [])),
                     "source_hits": "", "weights": json.dumps(w, ensure_ascii=False)})
        with open(LEDGER, "w", encoding="utf-8-sig", newline="") as f:
            wr = _csv.DictWriter(f, fieldnames=["period", "picks", "hits", "source20", "source_hits", "weights"])
            wr.writeheader(); wr.writerows(rows)
        print(f"{p} 已写入台账：{' '.join(f'{n:02d}' for n in picks)}")
    score_ledger(draws)


def score_ledger(draws=None):
    """按已开奖历史回填命中数，并打印对照。"""
    if not LEDGER.exists():
        return
    draws = draws or load_draws()
    import csv as _csv
    rows = list(_csv.DictReader(open(LEDGER, encoding="utf-8-sig")))
    changed = False
    for r in rows:
        p = r["period"]
        if p not in draws:
            continue
        d = set(draws[p])
        h = len({int(x) for x in r["picks"].split()} & d)
        sh = len({int(x) for x in (r["source20"] or "").split()} & d) if r.get("source20") else None
        if str(r.get("hits")) != str(h) or (sh is not None and str(r.get("source_hits")) != str(sh)):
            r["hits"], r["source_hits"] = h, "" if sh is None else sh
            changed = True
    if changed:
        with open(LEDGER, "w", encoding="utf-8-sig", newline="") as f:
            wr = _csv.DictWriter(f, fieldnames=["period", "picks", "hits", "source20", "source_hits", "weights"])
            wr.writeheader(); wr.writerows(rows)
    sc = [r for r in rows if r.get("hits") not in ("", None)]
    if sc:
        mf = sum(int(r["hits"]) for r in sc) / len(sc)
        ms = sum(int(r["source_hits"]) for r in sc if r.get("source_hits") not in ("", None)) / len([r for r in sc if r.get("source_hits") not in ("", None)])
        print(f"台账 {len(sc)} 期：融合 {mf:.3f} / 源表 {ms:.3f}")
BT_OUT = DATA / "storage" / "points" / "fusion_backtest.json"

N = 80
DEFAULT_W = {
    "pts": 1.0, "tri_rep": 1.2, "tri_edge": 0.8, "tri_cold": 0.5,
    "dan20": 0.6, "group": 0.3, "tail": 0.5, "kill": -0.9,
    "rep": 0.35, "edge": 0.35, "horse": 0.3, "rep2": 0.25, "edge2": 0.25,
    "omission": 0.0,
}
DIMS = ("点位", "三高重", "三高边", "三高冷", "20码", "胆组", "胆尾", "杀号", "重码", "边码", "马步", "隔一重", "隔一边", "遗漏")


def load_draws():
    import sys
    sys.path.insert(0, str(BASE))
    from parse_other_numbers import load_history
    h = load_history()
    return {p: sorted(int(x) for x in v) for p, v in h.items()}


def load_points():
    out = {}
    with open(POINTS_CSV, encoding="utf-8-sig") as f:
        for r in csv.DictReader(f):
            ps = [int(x) for x in r["points"].split() if x.strip()]
            if len(ps) == 20:
                out[r["period"]] = ps
    return out


def load_tri():
    j = json.load(open(TRI_JSON, encoding="utf-8"))
    out = {}
    for r in j["records"]:
        out[r["period"]] = {
            "rep": {int(x) for x in r.get("repeat_high") or []},
            "edge": {int(x) for x in (r.get("edge_high_left") or []) + (r.get("edge_high_right") or [])},
            "cold": {int(x) for x in r.get("cold_high") or []},
        }
    return out


def load_other():
    j = json.load(open(OTHER_JSON, encoding="utf-8"))
    return j["records"]


def groups(rec: dict, key: str) -> list[list[int]]:
    return [[int(x) for x in g if str(x).strip().isdigit()] for g in (rec.get(key) or [])]


def features(period: str, draws_sorted: list[str], draws: dict, points: dict, tri: dict, other: dict) -> dict[int, dict]:
    """返回每个号码的分项贡献（未经权重）。只用 period 开奖前已知的数据。"""
    feats = {n: {d: 0.0 for d in DIMS} for n in range(1, N + 1)}
    for n in points.get(period, []):
        feats[n]["点位"] = 1
    t = tri.get(period)
    if t:
        for n in t["rep"]:
            if 1 <= n <= N: feats[n]["三高重"] = 1
        for n in t["edge"]:
            if 1 <= n <= N: feats[n]["三高边"] = 1
        for n in t["cold"]:
            if 1 <= n <= N: feats[n]["三高冷"] = 1
    rec = other.get(period) or {}
    for n in (int(x) for x in (rec.get("dan_codes_20") or [])):
        if 1 <= n <= N: feats[n]["20码"] = 1
    for key in ("dan_groups", "dan_groups_yiyuan", "dan_groups_sijing2", "dan_groups_sijing3"):
        for g in groups(rec, key):
            for n in set(g):
                if 1 <= n <= N: feats[n]["胆组"] += 1
    tails = {int(x) for x in (rec.get("dan_tails") or [])}
    if tails:
        for n in range(1, N + 1):
            if n % 10 in tails: feats[n]["胆尾"] = 1
    kill = set()
    for key in ("kill_groups", "kill_groups2"):
        for g in groups(rec, key):
            kill |= {n for n in g if 1 <= n <= N}
    for n in kill:
        feats[n]["杀号"] = 1

    i = draws_sorted.index(period) if period in draws_sorted else len(draws_sorted)
    if i >= 1:
        prev = set(draws[draws_sorted[i - 1]])
        for n in prev:
            feats[n]["重码"] = 1
        for n in prev:
            for m in (n - 1, n + 1):
                if 1 <= m <= N: feats[m]["边码"] = 1
        for n in prev:
            for m in (n - 2, n + 2):
                if 1 <= m <= N: feats[m]["马步"] = 1
    if i >= 2:
        prev2 = set(draws[draws_sorted[i - 2]])
        for n in prev2:
            feats[n]["隔一重"] = 1
        for n in prev2:
            for m in (n - 1, n + 1):
                if 1 <= m <= N: feats[m]["隔一边"] = 1

    # 遗漏：距上次开出期数（只回看开奖前历史）
    last_seen = {}
    for j in range(i - 1, -1, -1):
        for n in draws[draws_sorted[j]]:
            last_seen.setdefault(n, i - j)
        if len(last_seen) >= N:
            break
    for n in range(1, N + 1):
        gap = last_seen.get(n, 45)
        feats[n]["遗漏"] = min(gap / 30.0, 2.0)
    return feats


def score(feats: dict[int, dict], w: dict) -> dict[int, float]:
    keymap = {"点位": "pts", "三高重": "tri_rep", "三高边": "tri_edge", "三高冷": "tri_cold",
              "20码": "dan20", "胆组": "group", "胆尾": "tail", "杀号": "kill",
              "重码": "rep", "边码": "edge", "马步": "horse", "隔一重": "rep2",
              "隔一边": "edge2", "遗漏": "omission"}
    return {n: sum(v * w.get(keymap[d], 0.0) for d, v in feats[n].items()) for n in feats}


def pick(sc: dict[int, float], k=20) -> list[int]:
    return sorted(sc, key=lambda n: (-sc[n], n))[:k]


def hits(picks, draw) -> int:
    return len(set(picks) & set(draw))


def run_backtest(args):
    draws = load_draws()
    periods = sorted(draws)
    points, tri, other = load_points(), load_tri(), load_other()
    sets = {
        "pointset": [p for p in periods if p in points and p <= "2026326"],
        "alldim": [p for p in periods if p in points and p in other and p <= "2026326"],
    }
    res = {"weights": dict(DEFAULT_W), "sets": {}}
    for name, ps in sets.items():
        idx = [periods.index(p) for p in ps]
        rows = {"source_points": [], "fusion": [], "fusion_nokill": []}
        w_nokill = dict(DEFAULT_W, kill=0.0)
        for p in ps:
            feats = features(p, periods, draws, points, tri, other)
            d = draws[p]
            rows["source_points"].append(hits(points[p], d))
            rows["fusion"].append(hits(pick(score(feats, DEFAULT_W)), d))
            rows["fusion_nokill"].append(hits(pick(score(feats, w_nokill)), d))
        n = len(ps)
        res["sets"][name] = {"n": n, "first": ps[0], "last": ps[-1], "variants": {}}
        for k, v in rows.items():
            mean = sum(v) / n
            sd = (sum((x - mean) ** 2 for x in v) / (n - 1)) ** 0.5
            res["sets"][name]["variants"][k] = {
                "mean": round(mean, 4), "sd": round(sd, 3),
                "z_vs_5": round((mean - 5) / (sd / math.sqrt(n)), 2),
                "ge6": round(sum(1 for x in v if x >= 6) / n, 4),
            }
    BT_OUT.write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps(res, ensure_ascii=False, indent=1))


def run_pick(args):
    draws = load_draws()
    periods = sorted(draws)
    points, tri, other = load_points(), load_tri(), load_other()
    p = args.period
    feats = features(p, periods, draws, points, tri, other)
    sc = score(feats, DEFAULT_W)
    top = pick(sc)
    detail = []
    for n in top:
        why = {d: round(v, 2) for d, v in feats[n].items() if v}
        detail.append({"num": f"{n:02d}", "score": round(sc[n], 3), "why": why})
    order = pick(sc, 80)
    out = {"period": p, "picks": [f"{n:02d}" for n in top],
           "bench": [f"{n:02d}" for n in order[20:30]],
           "avoid": [f"{n:02d}" for n in order[-10:]],
           "detail": detail,
           "weights": DEFAULT_W, "note": "point-in-time：只用该期开奖前已知的源表信号"}
    PICK_OUT.write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps(out, ensure_ascii=False, indent=1))


def tune(args):
    """前 60% 训练权重（坐标上升），后 40% 验证；对比源表 20 码。"""
    draws = load_draws()
    periods = sorted(draws)
    points, tri, other = load_points(), load_tri(), load_other()
    ps = [p for p in periods if p in points and p <= "2026326"]
    feats = {p: features(p, periods, draws, points, tri, other) for p in ps}
    split = int(len(ps) * 0.6)
    train, test = ps[:split], ps[split:]
    w = dict(DEFAULT_W)
    grids = {k: [0, 0.25, 0.5, 0.75, 1.0, 1.5, 2.0, 3.0] for k in
             ("pts", "tri_rep", "tri_edge", "tri_cold", "dan20", "group", "tail", "rep", "edge", "horse", "rep2", "edge2")}
    grids["kill"] = [-3, -2, -1.5, -1, -0.5, 0, 0.5]

    def mean_hits(periods_, w_):
        return sum(hits(pick(score(feats[p], w_)), draws[p]) for p in periods_) / len(periods_)

    base = mean_hits(train, w)
    for _ in range(2):
        for k in grids:
            cur = w[k]
            best_v, best_m = cur, mean_hits(train, w)
            for v in grids[k]:
                w[k] = v
                m = mean_hits(train, w)
                if m > best_m + 1e-9:
                    best_v, best_m = v, m
            w[k] = best_v
    train_m, test_m = mean_hits(train, w), mean_hits(test, w)
    test_src = sum(hits(points[p], draws[p]) for p in test) / len(test)
    out = {"split": {"train": [train[0], train[-1], len(train)], "test": [test[0], test[-1], len(test)]},
           "base_weights": DEFAULT_W, "tuned_weights": w,
           "train_mean": round(train_m, 4), "test_mean": round(test_m, 4),
           "test_source_points": round(test_src, 4),
           "caveat": "训练集内均值会高于验证集；验证集才是可比数字"}
    print(json.dumps(out, ensure_ascii=False, indent=1))
    (DATA / "storage" / "points" / "fusion_tuned.json").write_text(
        json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")


def main():
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    sp = sub.add_parser("pick"); sp.add_argument("--period", required=True)
    sub.add_parser("backtest")
    sub.add_parser("tune")
    rp = sub.add_parser("record"); rp.add_argument("--period", required=True)
    sub.add_parser("score")
    args = ap.parse_args()
    if args.cmd == "pick":
        run_pick(args)
    elif args.cmd == "tune":
        tune(args)
    elif args.cmd == "record":
        record(args)
    elif args.cmd == "score":
        score_ledger()
    else:
        run_backtest(args)


if __name__ == "__main__":
    main()