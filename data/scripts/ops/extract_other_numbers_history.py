# -*- coding: utf-8 -*-
"""把 validation/file 下全部点位图源文件解析成「其他号码」历史库。

抽取字段：20 码/复盘 20 码/胆尾/四套胆组/两组杀号/复盘命中数
产物：data/storage/points/other_numbers_history.json

用法：PYTHONPATH=. python data/scripts/ops/extract_other_numbers_history.py [--limit N]
"""
from __future__ import annotations

import json
import os
import re
import sys
import time
from pathlib import Path

from parse_other_numbers import FILE_DIR, parse_file

OUT = Path(FILE_DIR).parent.parent / "storage" / "points" / "other_numbers_history.json"
FIELDS = ("dan_codes_20", "replay_20", "dan_tails", "dan_groups", "dan_groups_yiyuan",
          "dan_groups_sijing2", "dan_groups_sijing3", "kill_groups", "kill_groups2", "replay_hit_count")


def period_of(name: str) -> str | None:
    m = re.match(r"(20\d{5})", name)
    return m.group(1) if m else None


def main() -> int:
    limit = None
    if "--limit" in sys.argv:
        limit = int(sys.argv[sys.argv.index("--limit") + 1])
    files = sorted(Path(FILE_DIR).glob("*.xls"))
    if limit:
        files = files[-limit:]
    records: dict[str, dict] = {}
    if OUT.exists():
        try:
            records = json.load(open(OUT, encoding="utf-8")).get("records", {})
        except Exception:
            records = {}
    t0 = time.time()
    done = 0
    for f in files:
        p = period_of(f.name)
        if not p:
            continue
        done += 1
        # 复盘子表/胆组子表通常比文件名期号晚一期：同时按 p 和 p-1 解析
        targets = [p]
        try:
            pp = f"{int(p) - 1:07d}"
            if pp != p:
                targets.append(pp)
        except ValueError:
            pass
        for tp in targets:
            try:
                one = parse_file(f, tp)
            except Exception as exc:
                print(f"[ERR] {f.name}@{tp}: {exc}")
                continue
            rec = records.setdefault(tp, {})
            for k in FIELDS:
                if one.get(k) and not rec.get(k):
                    rec[k] = one[k]
            rec.setdefault("files", [])
            if f.name not in rec["files"]:
                rec["files"].append(f.name)
        if done % 20 == 0:
            print(f"[{done}/{len(files)}] {p} {time.time() - t0:.0f}s", flush=True)
    # 只保留有内容的期
    clean = {p: r for p, r in records.items() if any(r.get(k) for k in FIELDS)}
    OUT.parent.mkdir(parents=True, exist_ok=True)
    json.dump({"records": clean, "updated_at": time.strftime("%Y-%m-%dT%H:%M:%S")},
              open(OUT, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    ps = sorted(clean)
    print(f"[done] {len(clean)} 期 {ps[0]}..{ps[-1]}，用时 {time.time() - t0:.0f}s")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())