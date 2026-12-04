#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""为 data/validation/file 下的点位图源文件生成「指纹清单」。

用途：
  原始 xls 单份 60~80MB、全目录约 12GB，不适合入库；
  入库的是本脚本生成的 _manifest_fingerprint.csv（文件名/期号/字节/md5/是否重复内容），
  既能在仓库里追溯「哪一期、哪份文件被导入过」，又不用把二进制塞进 git。

用法：
  python data/scripts/ops/manifest_validation_sources.py            # 生成并覆盖清单
  python data/scripts/ops/manifest_validation_sources.py --check    # 只校验，不写文件

输出列：
  period, filename, bytes, mtime, md5, dup_of
  dup_of 非空表示与另一份文件内容完全相同（正常应为空：本目录 239 份内容互不相同）。
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
SRC_DIR = os.path.join(ROOT, "data", "validation", "file")
OUT_CSV = os.path.join(SRC_DIR, "_manifest_fingerprint.csv")
SUFFIXES = (".xls", ".xlsx", ".xlsm")
PERIOD_RE = re.compile(r"(20\d{5})")


def md5_of(path: str, chunk: int = 8 << 20) -> str:
    h = hashlib.md5()
    with open(path, "rb") as fh:
        while True:
            block = fh.read(chunk)
            if not block:
                break
            h.update(block)
    return h.hexdigest()


def collect() -> list[dict]:
    rows: list[dict] = []
    for name in sorted(os.listdir(SRC_DIR)):
        path = os.path.join(SRC_DIR, name)
        if not os.path.isfile(path) or not name.lower().endswith(SUFFIXES):
            continue
        if name.startswith("_"):
            continue
        st = os.stat(path)
        m = PERIOD_RE.search(name)
        rows.append(
            {
                "period": m.group(1) if m else "",
                "filename": name,
                "bytes": st.st_size,
                "mtime": __import__("datetime").datetime.fromtimestamp(st.st_mtime).strftime("%Y-%m-%d %H:%M"),
                "md5": md5_of(path),
                "dup_of": "",
            }
        )
    seen: dict[str, str] = {}
    for r in rows:
        first = seen.get(r["md5"])
        if first:
            r["dup_of"] = first
        else:
            seen[r["md5"]] = r["filename"]
    rows.sort(key=lambda r: (r["period"], r["filename"]))
    return rows


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--check", action="store_true", help="只校验不写文件")
    args = ap.parse_args()

    if not os.path.isdir(SRC_DIR):
        print(f"[ERR] 目录不存在: {SRC_DIR}", file=sys.stderr)
        return 2

    rows = collect()
    dups = [r for r in rows if r["dup_of"]]
    total = sum(r["bytes"] for r in rows)
    periods = {r["period"] for r in rows if r["period"]}

    print(f"文件 {len(rows)} 份，合计 {total / 1048576:.1f} MB，覆盖 {len(periods)} 个期号，内容重复 {len(dups)} 份")
    if dups:
        for r in dups[:10]:
            print(f"  重复: {r['filename']} == {r['dup_of']}")

    if args.check:
        return 0

    with open(OUT_CSV, "w", newline="", encoding="utf-8-sig") as fh:
        w = csv.DictWriter(fh, fieldnames=["period", "filename", "bytes", "mtime", "md5", "dup_of"])
        w.writeheader()
        w.writerows(rows)
    print(f"已写入 {os.path.relpath(OUT_CSV, ROOT)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())