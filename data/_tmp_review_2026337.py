# -*- coding: utf-8 -*-
"""临时：独立复核 2026337 各模块推荐 vs 实际开奖（只读）"""
import json, os, collections

BASE = os.path.dirname(os.path.abspath(__file__))
LEDGER = os.path.join(BASE, "storage", "cache", "paper_trading_modules.jsonl")
PERIOD = "2026337"
ACTUAL = [4, 36, 12, 35, 7, 5, 37, 27, 45, 57, 58, 80, 26, 79, 31, 48, 33, 40, 9, 73]
A = set(ACTUAL)

rows = []
with open(LEDGER, encoding="utf-8") as f:
    for line in f:
        line = line.strip()
        if not line:
            continue
        try:
            rows.append(json.loads(line))
        except Exception:
            pass

recs = [r for r in rows if r.get("period") == PERIOD]
print(f"2026337 前瞻账模块数: {len(recs)}")
print(f"实际开奖 20 码: {' '.join(f'{n:02d}' for n in sorted(A))}")
print()
print("| 模块 | 推荐数 | 推荐 | 命中 | 命中率 | Lift |")
print("| :--- | :---: | :--- | :---: | :---: | :---: |")
tot_p = tot_h = 0
bad = []
for r in sorted(recs, key=lambda x: str(x.get("module"))):
    picks = r.get("picks") or []
    if not picks:
        continue
    pset = set(int(x) for x in picks)
    hit = sorted(pset & A)
    tot_p += len(pset)
    tot_h += len(hit)
    known = r.get("hits")
    flag = ""
    if known is not None and int(known) != len(hit):
        flag = f" ⚠️账本记{known}"
        bad.append((r.get("module"), known, len(hit)))
    print(f"| {r.get('module')} | {len(pset)} | {' '.join(f'{n:02d}' for n in sorted(pset))} | "
          f"{' '.join(f'{n:02d}' for n in hit) or '—'} | {len(hit)/len(pset)*100:.0f}% | {len(hit)/len(pset)/0.25:.2f} |{flag}")

print()
print(f"合计 {tot_p} 次试验 · {tot_h} 命中 · 池化 {tot_h/tot_p*100:.2f}% · Lift {tot_h/tot_p/0.25:.3f}")
if bad:
    print("账本与实际不一致:", bad)
else:
    print("账本 hits 字段与实际一致（或尚未结算）")
