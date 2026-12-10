# -*- coding: utf-8 -*-
"""Replay report for point_suppression: 400-period OOS rate vs ledger window."""
import json
import math
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
PROJ = os.path.abspath(os.path.join(HERE, "..", ".."))
sys.path.insert(0, HERE)
from ps_param_search import DEFAULT, evaluate, score  # noqa: E402

FEAT = os.path.join(PROJ, "storage", "cache", "module_opt", "point_suppression_features_w400.json")
LEDGER = os.path.join(PROJ, "storage", "cache", "paper_trading_modules.jsonl")


def wilson(hits, n, z=1.96):
    if n == 0:
        return (0.0, 0.0)
    p = hits / n
    d = 1 + z * z / n
    c = p + z * z / (2 * n)
    r = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n))
    return ((c - r) / d, (c + r) / d)


def z_binom(hits, n, p0=0.25):
    if n == 0:
        return 0.0
    p = hits / n
    return (p - p0) / math.sqrt(p0 * (1 - p0) / n)


def main():
    rows = json.load(open(FEAT, "r", encoding="utf-8"))["rows"]
    overall = evaluate(rows, DEFAULT)
    lo, hi = wilson(overall["top1"], overall["n"])
    print(f"400-period replay: top1 {overall['top1']}/{overall['n']} = {overall['top1_rate']:.4f} "
          f"(Wilson {lo:.3f}-{hi:.3f}, z={z_binom(overall['top1'], overall['n']):.2f}), "
          f"top3 {overall['top3_rate']:.4f}, AUC {overall['auc']:.4f}")

    print("\nblocks of 50:")
    for i in range(0, len(rows), 50):
        m = evaluate(rows[i:i + 50], DEFAULT)
        print(f"  {rows[i]['period']}-{rows[min(i+49, len(rows)-1)]['period']}: "
              f"{m['top1_rate']:.3f} top1, {m['top3_rate']:.3f} top3, auc {m['auc']:.3f}")

    led = {}
    if os.path.exists(LEDGER):
        for line in open(LEDGER, "r", encoding="utf-8"):
            line = line.strip()
            if not line:
                continue
            try:
                r = json.loads(line)
            except Exception:
                continue
            if r.get("module") == "point_suppression":
                led.setdefault(int(r["period"]), []).append(r)
    led_p = sorted(led)
    print(f"\nledger: {len(led_p)} periods {led_p[0] if led_p else '-'}..{led_p[-1] if led_p else '-'}")

    feat_periods = {r["period"]: r for r in rows}
    overlap = [p for p in led_p if p in feat_periods]
    if overlap:
        m = evaluate([feat_periods[p] for p in overlap], DEFAULT)
        led_hits = sum(len([x for x in led[p] if x.get("hits")]) for p in overlap)
        led_picks = sum(len(led[p]) for p in overlap)
        print(f"overlap {len(overlap)} periods: replay top1 {m['top1_rate']:.4f}, "
              f"ledger {led_hits}/{led_picks} = {led_hits/max(1,led_picks):.4f}")
        diff = [(p, sum(x.get('hits') or 0 for x in led[p]), feat_periods[p]) for p in overlap]
        mismatch = [p for p, h, _ in diff if h != (1 if evaluate([feat_periods[p]], DEFAULT)['top1'] else 0)]
        print(f"  per-period mismatch vs ledger: {len(mismatch)} {mismatch[:12]}")

    recent = rows[-59:]
    m = evaluate(recent, DEFAULT)
    print(f"\nlast 59 periods (ledger-like window): top1 {m['top1']}/{m['n']} = {m['top1_rate']:.4f}")


if __name__ == "__main__":
    main()
