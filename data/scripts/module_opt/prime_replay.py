# -*- coding: utf-8 -*-
"""400-period no-lookahead replay of prime_composite top3 picks."""
import json
import math
import os
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
PROJ = os.path.abspath(os.path.join(HERE, "..", ".."))
sys.path.insert(0, os.path.join(PROJ, "backend"))
sys.path.insert(0, PROJ)

from backend.utils.history_loader import load_history  # noqa: E402
from backend.modules.prime_composite.prime_composite_engine import (  # noqa: E402
    PrimeCompositeTailEngine, PRIME_LIST,
)

LEDGER = os.path.join(PROJ, "storage", "cache", "paper_trading_modules.jsonl")
OUT = os.path.join(PROJ, "storage", "outputs", "reports")
WINDOW = int(sys.argv[1]) if len(sys.argv) > 1 else 400


def wilson(hits, n, z=1.96):
    p = hits / n
    d = 1 + z * z / n
    c = p + z * z / (2 * n)
    r = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n))
    return ((c - r) / d, (c + r) / d)


def main():
    asc = sorted(load_history(), key=lambda d: int(d["issue"]))
    n = len(asc)
    start = max(60, n - WINDOW)
    rows = []
    t0 = time.time()
    for t in range(start, n):
        hist_desc = list(reversed(asc[:t]))
        engine = PrimeCompositeTailEngine(history=hist_desc)
        res = engine.analyze_prime_attendance_pool(sample_n=30)
        picks = list(res["top3_prime_core"])
        actual = set(asc[t]["numbers"])
        rows.append({"period": int(asc[t]["issue"]), "picks": picks,
                     "hits": len(set(picks) & actual), "actual": sorted(actual),
                     "scores": {c["number"]: c["momentum_score"] for c in res["prime_cards"]}})
        if (t - start + 1) % 50 == 0:
            print(f"{t - start + 1}/{n - start} {asc[t]['issue']} "
                  f"hits={sum(r['hits'] for r in rows)}/{len(rows)*3} {time.time()-t0:.0f}s", flush=True)

    hits = sum(r["hits"] for r in rows)
    picks_total = 3 * len(rows)
    rate = hits / picks_total
    lo, hi = wilson(hits, picks_total)
    z = (rate - 0.25) / math.sqrt(0.25 * 0.75 / picks_total)
    print(f"\nreplay {len(rows)} periods: {hits}/{picks_total} = {rate:.4f} "
          f"(lift {rate/0.25:.3f}, Wilson {lo:.3f}-{hi:.3f}, z={z:.2f})")

    led = {}
    for line in open(LEDGER, "r", encoding="utf-8"):
        line = line.strip()
        if not line:
            continue
        try:
            r = json.loads(line)
        except Exception:
            continue
        if r.get("module") == "prime_composite":
            led[int(r["period"])] = r
    mine = {r["period"]: r for r in rows}
    overlap = sorted(set(led) & set(mine))
    if overlap:
        mh = sum(mine[p]["hits"] for p in overlap)
        lh = sum(int(led[p].get("hits") or 0) for p in overlap)
        same = sum(1 for p in overlap if set(mine[p]["picks"]) == set(led[p]["picks"]))
        print(f"overlap {len(overlap)} periods: replay {mh}/{len(overlap)*3}, "
              f"ledger {lh}/{len(overlap)*3}, identical pick sets {same}")

    os.makedirs(OUT, exist_ok=True)
    path = os.path.join(OUT, "prime_composite_replay_latest.json")
    with open(path, "w", encoding="utf-8") as f:
        json.dump({"replay_periods": len(rows), "hits": hits, "picks": picks_total,
                   "rate": round(rate, 4), "lift": round(rate / 0.25, 4),
                   "wilson": [round(lo, 4), round(hi, 4)], "z": round(z, 3),
                   "rows": rows}, f, ensure_ascii=False, indent=1)
    print("saved", path)


if __name__ == "__main__":
    main()
