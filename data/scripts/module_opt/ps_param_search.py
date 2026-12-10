# -*- coding: utf-8 -*-
"""Nested walk-forward parameter search for point_suppression scoring (research only).

Reads cached candidate features (ps_feature_build.py) and searches scoring weights.
Acceptance rule: parameters are chosen on a 150-period training window and scored on
the NEXT 50 periods; only out-of-sample aggregates are reported. Nothing is written
back to production code.

Usage: python data/scripts/module_opt/ps_param_search.py
"""
import itertools
import json
import math
import os
import sys
from datetime import datetime

HERE = os.path.dirname(os.path.abspath(__file__))
PROJ = os.path.abspath(os.path.join(HERE, "..", ".."))
FEAT = os.path.join(PROJ, "storage", "cache", "module_opt",
                    "point_suppression_features_w400.json")
OUT = os.path.join(PROJ, "storage", "outputs", "reports")

REGION_BASE = 1.0 - math.comb(77, 20) / math.comb(80, 20)

# production defaults (suppression_engine.score_unhit_candidates literals)
DEFAULT = dict(spring=25.0, res=6.0, cap=5, r1=12.0, tail=8.0, r2=4.0,
               surr=10.0, gap_a=15.0, gap_lo=3, gap_hi=7, gap_long=12, gap_b=5.0)

GRID = dict(
    spring=[0.0, 10.0, 25.0, 40.0],
    res=[0.0, 6.0, 12.0],
    r1=[0.0, 12.0, 25.0],
    tail=[0.0, 8.0],
    r2=[0.0, 4.0],
    surr=[0.0, 10.0, 20.0],
    gap_a=[0.0, 15.0, 30.0],
    cap=[3, 5],
)

TEST_BLOCK = 50
TRAIN_WINDOW = 150


def score(c, p):
    s = (c["reg_rate"] / REGION_BASE) * p["spring"]
    s += min(c["res"], p["cap"]) * p["res"]
    s += p["r1"] * (1 if c["r1"] else 0)
    s += p["tail"] * (1 if c["tail"] else 0)
    s += p["r2"] * (1 if c["r2"] else 0)
    s += p["surr"] * c["surr_sum"]
    g = c["gap"]
    if p["gap_lo"] <= g <= p["gap_hi"]:
        s += p["gap_a"]
    elif g > p["gap_long"]:
        s += p["gap_b"]
    return s


def _auc(scored, actual):
    """Mann-Whitney AUC of scores separating hits (1) from misses (0)."""
    pos = [s for s, n in scored if n in actual]
    neg = [s for s, n in scored if n not in actual]
    if not pos or not neg:
        return None
    wins = 0.0
    for a in pos:
        for b in neg:
            wins += 1.0 if a > b else (0.5 if a == b else 0.0)
    return wins / (len(pos) * len(neg))


def evaluate(rows, p, with_auc=True):
    top1 = top3 = picks = 0
    aucs = []
    for r in rows:
        cands = r["cands"]
        if not cands:
            continue
        actual = set(r["actual"])
        ranked = sorted(cands, key=lambda c: -score(c, p))
        picks += 1
        if ranked[0]["num"] in actual:
            top1 += 1
        if any(c["num"] in actual for c in ranked[:3]):
            top3 += 1
        if with_auc:
            a = _auc([(score(c, p), c["num"]) for c in cands], actual)
            if a is not None:
                aucs.append(a)
    return dict(n=picks, top1=top1, top3=top3,
                top1_rate=round(top1 / picks, 4) if picks else 0.0,
                top3_rate=round(top3 / picks, 4) if picks else 0.0,
                auc=round(sum(aucs) / len(aucs), 4) if aucs else 0.0)


def grid():
    keys = list(GRID)
    for vals in itertools.product(*(GRID[k] for k in keys)):
        p = dict(DEFAULT)
        p.update(dict(zip(keys, vals)))
        yield p


def main():
    if len(sys.argv) > 1 and sys.argv[1] == "--selftest":
        rows = [{"period": 1, "actual": [1, 2], "cands": [
            {"num": 1, "k": 2, "res": 4, "gap": 5, "reg_rate": 0.6,
             "r1": True, "tail": False, "r2": False, "surr_sum": 0.4, "n_surr": 1},
            {"num": 2, "k": 1, "res": 1, "gap": 1, "reg_rate": 0.58,
             "r1": False, "tail": False, "r2": False, "surr_sum": 0.0, "n_surr": 0},
            {"num": 3, "k": 1, "res": 1, "gap": 2, "reg_rate": 0.58,
             "r1": False, "tail": False, "r2": False, "surr_sum": 0.0, "n_surr": 0}]}]
        m = evaluate(rows, DEFAULT)
        print("selftest", m)
        assert m["top1"] == 1 and m["top3"] == 1 and m["auc"] == 0.75, m
        print("ok")
        return

    data = json.load(open(FEAT, "r", encoding="utf-8"))
    rows = data["rows"]
    print(f"features: {len(rows)} periods {rows[0]['period']}..{rows[-1]['period']}")

    base = evaluate(rows, DEFAULT)
    print(f"defaults all: {base}")

    combos = list(grid())
    print(f"grid size: {len(combos)}")

    blocks = []
    i = TRAIN_WINDOW
    while i < len(rows):
        test = rows[i:i + TEST_BLOCK]
        train = rows[max(0, i - TRAIN_WINDOW):i]
        best = None
        for p in combos:
            m = evaluate(train, p, with_auc=False)
            key = (m["top1"] + m["top3"] * 0.5, m["auc"])
            if best is None or key > best[0]:
                best = (key, p, m)
        _, bp, bm = best
        tm = evaluate(test, bp)
        dm = evaluate(test, DEFAULT)
        blocks.append(dict(
            test_start=test[0]["period"], test_end=test[-1]["period"],
            train_start=train[0]["period"], train_end=train[-1]["period"],
            chosen={k: bp[k] for k in GRID},
            train=bm, test_opt=tm, test_default=dm))
        print(f"[{test[0]['period']}-{test[-1]['period']}] "
              f"train {bm['top1_rate']}/{bm['top3_rate']}/auc{bm['auc']} -> "
              f"opt {tm['top1_rate']}/{tm['top3_rate']}/auc{tm['auc']} "
              f"vs def {dm['top1_rate']}/{dm['top3_rate']}/auc{dm['auc']} | "
              f"{blocks[-1]['chosen']}", flush=True)
        i += TEST_BLOCK

    def agg(key):
        n = sum(b[key]["n"] for b in blocks)
        t1 = sum(b[key]["top1"] for b in blocks)
        t3 = sum(b[key]["top3"] for b in blocks)
        return dict(n=n, top1=t1, top3=t3,
                    top1_rate=round(t1 / n, 4) if n else 0.0,
                    top3_rate=round(t3 / n, 4) if n else 0.0)

    agg_opt = agg("test_opt")
    agg_def = agg("test_default")
    print(f"\nOOS pooled: opt {agg_opt} | default {agg_def}")

    out = dict(generated_at=datetime.now().isoformat(),
               features_file=os.path.basename(FEAT),
               n_periods=len(rows), periods=[rows[0]["period"], rows[-1]["period"]],
               grid_size=len(combos), train_window=TRAIN_WINDOW,
               test_block=TEST_BLOCK, defaults=DEFAULT,
               in_sample_default=base, blocks=blocks,
               oos_opt=agg_opt, oos_default=agg_def)
    os.makedirs(OUT, exist_ok=True)
    path = os.path.join(OUT, "point_suppression_opt_latest.json")
    with open(path, "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, indent=1)
    print("saved", path)


if __name__ == "__main__":
    main()
