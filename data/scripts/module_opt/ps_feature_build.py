# -*- coding: utf-8 -*-
"""Build no-lookahead candidate features for point_suppression (research only).

Mirrors backend.modules.point_suppression.suppression_engine.score_unhit_candidates,
but stores raw features so scoring weights can be re-evaluated offline without
recomputing patterns. Production code is untouched.

Usage: python data/scripts/module_opt/ps_feature_build.py [WINDOW]
Output: data/storage/cache/module_opt/point_suppression_features_w<WINDOW>.json
"""
import json
import os
import sys
import time
from collections import defaultdict
from datetime import datetime

HERE = os.path.dirname(os.path.abspath(__file__))
PROJ = os.path.abspath(os.path.join(HERE, "..", ".."))
sys.path.insert(0, os.path.join(PROJ, "backend"))
sys.path.insert(0, PROJ)

from core.point_suppression import (  # noqa: E402
    NUM, REGION_BASE, PointSuppressionAnalyzer, get_period_picks,
    load_draws_from_file, spillover_regions,
)

HIST = os.path.join(PROJ, "storage", "raw", "kl8_history_final.txt")
OUT_DIR = os.path.join(PROJ, "storage", "cache", "module_opt")
WINDOW = int(sys.argv[1]) if len(sys.argv) > 1 else 400


def _update_state(active, picks, act):
    prio = set(picks["top10"]) | set(picks["strong"])
    new = defaultdict(int)
    for x in range(1, NUM + 1):
        if x in prio:
            new[x] = active[x] + 1 if x not in act else 0
        else:
            new[x] = active[x] if (active[x] > 0 and x not in act) else 0
    return new


def main():
    draws = load_draws_from_file(HIST)
    n = len(draws)
    start_t = max(120, n - WINDOW)
    analyzer = PointSuppressionAnalyzer(draws)
    t0 = time.time()

    active = defaultdict(int)
    for t in range(40, start_t):
        hist = draws[:t]
        active = _update_state(active, get_period_picks(hist), draws[t]["nums"])
    print(f"warmup {start_t - 40} periods in {time.time() - t0:.1f}s, "
          f"active_now={sum(1 for v in active.values() if v > 0)}", flush=True)

    rows = []
    for t in range(start_t, n):
        hist = draws[:t]
        act = draws[t]["nums"]
        patterns = analyzer.analyze_historical_patterns(train_len=t)
        picks = get_period_picks(hist)
        last_draw = hist[-1]["nums"]
        prev_draw = hist[-2]["nums"] if len(hist) >= 2 else set()
        cands = []
        for x in range(1, NUM + 1):
            k = active.get(x, 0)
            if k == 0:
                continue
            info = picks["info"][x]
            st = patterns["spring_stats"].get(k, {"count": 1, "region_hit": 0, "single_hit": 0})
            reg_rate = st["region_hit"] / st["count"] if st["count"] > 10 else REGION_BASE
            sp = spillover_regions(x)
            surr = patterns["surrogate_map"].get(x, [])
            active_surrs = [s for s in surr if s[0] in last_draw or s[0] in prev_draw]
            cands.append({
                "num": x, "k": k, "res": info["res"], "gap": info["gap"],
                "reg_rate": round(reg_rate, 6),
                "r1": bool(sp["r1"] & last_draw),
                "tail": bool(sp["tail"] & last_draw),
                "r2": bool(sp["r2"] & last_draw),
                "surr_sum": round(sum(s[2] - 1.0 for s in active_surrs), 4),
                "n_surr": len(active_surrs),
            })
        rows.append({"t": t, "period": draws[t]["period"],
                     "actual": sorted(act), "cands": cands})
        active = _update_state(active, picks, act)
        done = t - start_t + 1
        if done % 50 == 0:
            print(f"{done}/{n - start_t} {draws[t]['period']} cands={len(cands)} "
                  f"{time.time() - t0:.0f}s", flush=True)

    os.makedirs(OUT_DIR, exist_ok=True)
    out = os.path.join(OUT_DIR, f"point_suppression_features_w{WINDOW}.json")
    with open(out, "w", encoding="utf-8") as f:
        json.dump({"generated_at": datetime.now().isoformat(), "window": WINDOW,
                   "start_t": start_t, "n_draws": n, "rows": rows}, f, ensure_ascii=False)
    avg = sum(len(r["cands"]) for r in rows) / max(1, len(rows))
    print(f"saved {out}\nrows={len(rows)} avg_cands={avg:.1f} elapsed={time.time() - t0:.0f}s")


if __name__ == "__main__":
    main()
