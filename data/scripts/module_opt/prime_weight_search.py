# -*- coding: utf-8 -*-
"""Nested walk-forward weight search for prime_composite top3 momentum score.

score = w_reb * min(2.5, omit/avg_interval)*30 + w_mom * (recent_n/7.5)*40 + w_base * (global_rate/25)*30
Production defaults: (0.40, 0.35, 0.25), sample_n=30, cap=2.5.

Research only: production code untouched until a weight set survives OOS validation.
"""
import itertools
import json
import math
import os
import sys
import time
from collections import Counter, deque
from datetime import datetime

HERE = os.path.dirname(os.path.abspath(__file__))
PROJ = os.path.abspath(os.path.join(HERE, "..", ".."))
sys.path.insert(0, os.path.join(PROJ, "backend"))
sys.path.insert(0, PROJ)

from backend.utils.history_loader import load_history  # noqa: E402
from backend.modules.prime_composite.prime_composite_engine import PRIME_LIST  # noqa: E402

OUT = os.path.join(PROJ, "storage", "outputs", "reports")
WINDOW = 400
TRAIN, TEST = 150, 50
DEFAULT = dict(w_reb=0.40, w_mom=0.35, w_base=0.25, sample_n=30, cap=2.5)


def build_features():
    asc = sorted(load_history(), key=lambda d: int(d["issue"]))
    n = len(asc)
    start = max(30, n - WINDOW)
    gcount = Counter()
    last_idx = {p: -1 for p in PRIME_LIST}
    intervals = {p: [] for p in PRIME_LIST}
    recent = {p: deque(maxlen=60) for p in PRIME_LIST}
    for p in PRIME_LIST:
        for i in range(start):
            if p in set(asc[i]["numbers"]):
                if last_idx[p] >= 0:
                    intervals[p].append(i - last_idx[p])
                last_idx[p] = i
                gcount[p] += 1
                recent[p].append(i)
    rows = []
    t0 = time.time()
    for t in range(start, n):
        cands = []
        for p in PRIME_LIST:
            seen = [i for i in recent[p] if i < t and i >= t - 60]
            r_cnt = len([i for i in seen if i >= t - 30])
            omit = t - 1 - last_idx[p] if last_idx[p] >= 0 else t
            iv = intervals[p]
            avg_iv = (sum(iv) / len(iv)) if iv else 4.0
            g_rate = gcount[p] / t * 100.0 if t else 25.0
            cands.append({"p": p, "r30": r_cnt, "omit": omit,
                          "avg_iv": avg_iv, "g_rate": g_rate})
        actual = set(asc[t]["numbers"])
        rows.append({"period": int(asc[t]["issue"]), "actual": sorted(actual),
                     "cands": cands})
        act = actual
        for p in PRIME_LIST:
            if p in act:
                if last_idx[p] >= 0:
                    intervals[p].append(t - last_idx[p])
                last_idx[p] = t
                gcount[p] += 1
                recent[p].append(t)
        if (t - start + 1) % 100 == 0:
            print(f"features {t - start + 1}/{n - start} {time.time()-t0:.1f}s", flush=True)
    return rows


def score(c, cfg):
    reb = min(cfg["cap"], c["omit"] / c["avg_iv"] if c["avg_iv"] > 0 else 4.0) * 30.0
    mom = (c["r30"] / 7.5) * 40.0
    base = (c["g_rate"] / 25.0) * 30.0
    return cfg["w_reb"] * reb + cfg["w_mom"] * mom + cfg["w_base"] * base


def evaluate(rows, cfg):
    hits = 0
    aucs = []
    for r in rows:
        ranked = sorted(r["cands"], key=lambda c: -score(c, cfg))[:3]
        actual = set(r["actual"])
        hits += len({c["p"] for c in ranked} & actual)
        pos = [score(c, cfg) for c in r["cands"] if c["p"] in actual]
        neg = [score(c, cfg) for c in r["cands"] if c["p"] not in actual]
        if pos and neg:
            w = 0.0
            for a in pos:
                for b in neg:
                    w += 1.0 if a > b else (0.5 if a == b else 0.0)
            aucs.append(w / (len(pos) * len(neg)))
    n = len(rows)
    return dict(n=n, hits=hits, picks=n * 3, rate=round(hits / (n * 3), 4),
                auc=round(sum(aucs) / len(aucs), 4) if aucs else 0.0)


def grid():
    ws = []
    for a in range(0, 11):
        for b in range(0, 11 - a):
            c = 10 - a - b
            ws.append((a / 10, b / 10, c / 10))
    for (wr, wm, wb) in ws:
        for sn in (30,):
            for cap in (2.5, 3.5):
                yield dict(w_reb=wr, w_mom=wm, w_base=wb, sample_n=sn, cap=cap)


def main():
    rows = build_features()
    base = evaluate(rows, DEFAULT)
    print(f"defaults: {base}")
    combos = list(grid())
    print(f"grid {len(combos)}")
    blocks = []
    i = TRAIN
    while i < len(rows):
        train, test = rows[max(0, i - TRAIN):i], rows[i:i + TEST]
        best = max(combos, key=lambda c: (evaluate(train, c)["auc"],
                                          evaluate(train, c)["rate"]))
        tm, dm = evaluate(test, best), evaluate(test, DEFAULT)
        blocks.append(dict(test=[test[0]["period"], test[-1]["period"]],
                           chosen=best, train=evaluate(train, best),
                           test_opt=tm, test_default=dm))
        print(f"[{test[0]['period']}-{test[-1]['period']}] "
              f"opt rate {tm['rate']} auc {tm['auc']} | def {dm['rate']} auc {dm['auc']} "
              f"| {best}", flush=True)
        i += TEST
    n = sum(b["test_opt"]["n"] for b in blocks)
    ho = sum(b["test_opt"]["hits"] for b in blocks)
    hd = sum(b["test_default"]["hits"] for b in blocks)
    zo = (ho / (n * 3) - 0.25) / math.sqrt(0.25 * 0.75 / (n * 3))
    zd = (hd / (n * 3) - 0.25) / math.sqrt(0.25 * 0.75 / (n * 3))
    print(f"\nOOS: opt {ho}/{n*3} = {ho/(n*3):.4f} (z={zo:.2f}) | "
          f"default {hd}/{n*3} = {hd/(n*3):.4f} (z={zd:.2f})")
    out = dict(generated_at=datetime.now().isoformat(), n_periods=len(rows),
               periods=[rows[0]["period"], rows[-1]["period"]],
               defaults=DEFAULT, in_sample_default=base,
               blocks=blocks, oos_opt=dict(hits=ho, picks=n * 3, z=round(zo, 3)),
               oos_default=dict(hits=hd, picks=n * 3, z=round(zd, 3)))
    path = os.path.join(OUT, "prime_composite_opt_latest.json")
    with open(path, "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, indent=1)
    print("saved", path)


if __name__ == "__main__":
    main()
