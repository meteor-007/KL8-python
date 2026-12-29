#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""从 data/validation/file 的点位图 xls（单份 60~80MB / 33 个 Sheet）里，
只抽出流水线真正要用的那一小块：

    - 目标期号（点位块首行，不是文件名期号）
    - K 列 20 码点位
    - 三高高概率特征池（重复高 / 边码高左翼 / 边码高右翼 / 冷号高）

口径与 data/scripts/import_daily_excel.ps1 完全一致（Excel COM 版的纯 Python 复刻）：
  1) 在工作簿里选 sheet 名含「快乐8点位图」且行数最大的那张（实践上就是「快乐8点位图（思静分享）」
     这张 3883 行的历史矩阵，其余 32 张是教程/图表/胆组参考页）；
  2) A 列自下而上找第一个 ^20\\d{5}$，若上一行也是更小的期号，则块首行才是目标期；
  3) 块内 K 列连续数字组成的 19~20 码段，取最后一段去重后恰为 20 码的；
  4) 块首行 +22..+32 行里按标签抓三高。

输出一个长表 CSV（默认 data/storage/points/points_from_sources.csv），
236 份原始 xls 的 11.7GB 抽完只剩几百 KB。

用法：
  python data/scripts/ops/extract_points_from_xls.py                 # 全量抽取
  python data/scripts/ops/extract_points_from_xls.py --limit 3       # 只跑前 3 份
  python data/scripts/ops/extract_points_from_xls.py --check         # 抽取并和 daily_points 对账
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import os
import re
import sys

import xlrd

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
SRC_DIR = os.path.join(ROOT, "data", "validation", "file")
OUT_CSV = os.path.join(ROOT, "data", "storage", "points", "points_from_sources.csv")
DAILY_POINTS = os.path.join(ROOT, "data", "storage", "raw", "daily_points.txt")
PERIOD_RE = re.compile(r"^20\d{5}$")
PERIOD_FROM_NAME = re.compile(r"(20\d{5})")

FIELDS = [
    "period", "name_period", "filename", "bytes", "md5",
    "points", "points_count", "repeat_high", "edge_high_left", "edge_high_right", "cold_high",
    "block_row", "sheet", "note",
]


MD5_CACHE = os.path.join(ROOT, "data", "storage", "cache", "extract_md5_cache.json")


def _load_md5_cache() -> dict:
    try:
        with open(MD5_CACHE, encoding="utf-8") as fh:
            return json.load(fh)
    except Exception:
        return {}


def _save_md5_cache(cache: dict) -> None:
    try:
        os.makedirs(os.path.dirname(MD5_CACHE), exist_ok=True)
        tmp = MD5_CACHE + ".tmp"
        with open(tmp, "w", encoding="utf-8") as fh:
            json.dump(cache, fh)
        os.replace(tmp, MD5_CACHE)
    except Exception:
        pass


def md5_of(path: str, chunk: int = 8 << 20) -> str:
    """按 文件绝对路径|大小|mtime 缓存 md5，避免每次全量重算 3GB+ 源文件。"""
    try:
        st = os.stat(path)
        key = f"{os.path.abspath(path)}|{st.st_size}|{int(st.st_mtime)}"
    except OSError:
        return ""
    cache = _load_md5_cache()
    hit = cache.get(key)
    if hit:
        return hit
    h = hashlib.md5()
    with open(path, "rb") as fh:
        for block in iter(lambda: fh.read(chunk), b""):
            h.update(block)
    val = h.hexdigest()
    cache[key] = val
    _save_md5_cache(cache)
    return val


def pick_sheet(wb: "xlrd.book.Book"):
    """选行数最大的、名字含「快乐8点位图」的 sheet。"""
    best, best_rows = None, -1
    for name in wb.sheet_names():
        if "快乐8点位图" not in name:
            continue
        sh = wb.sheet_by_name(name)
        if sh.nrows > best_rows:
            best, best_rows = sh, sh.nrows
    return best


def cell_text(sh, r: int, c: int) -> str:
    if r >= sh.nrows or c >= sh.ncols:
        return ""
    v = sh.cell_value(r, c)
    if isinstance(v, float):
        if v == int(v):
            return str(int(v))
        return str(v)
    return str(v).strip()


def extract(path: str) -> dict:
    wb = xlrd.open_workbook(path, on_demand=True)
    sh = pick_sheet(wb)
    if sh is None:
        return {"note": "无「快乐8点位图」sheet"}
    note = ""

    # A 列自下而上找期号（ps1 的 1-based 循环等价改写）
    period_row = -1
    found = ""
    for r in range(sh.nrows - 1, -1, -1):
        val = cell_text(sh, r, 0)
        if PERIOD_RE.match(val):
            found, period_row = val, r
            break
    if period_row < 0:
        return {"sheet": sh.name, "note": "A 列无 7 位期号"}
    hit_period = found  # 自下而上命中的行（可能是本期行，也可能是"下期占位"行）

    # 2026-12-10 修正（对齐 ps1 与本文档第 13 行口径）：一块点位块的 A 列会相邻贴两行期号
    # （本期 X / 下期占位 X+1），20 码属于「块首行」那一期。自下而上命中的是占位行，
    # 必须回退到块首行，否则当天点位会被记成下一期（2026330 的点位图被判成 2026331，
    # 只能靠 20 码回查台账自愈，台账没写进去时就写脏一期）。
    if period_row > 0:
        prev_val = cell_text(sh, period_row - 1, 0)
        if PERIOD_RE.match(prev_val) and int(found) - int(prev_val) == 1:
            note = f"期号取块首行 {found}->{prev_val}"
            found = prev_val

    # 期号最终以「点位与 daily_points 台账唯一匹配」为准（见文件末尾校准），
    # A 列最新期号仅作为兜底与冲突时的就近参照。

    # K 列（第 11 列，0-based 10）连续 19~20 码段
    runs, cur = [], []
    start = period_row + 1
    end = min(sh.nrows - 1, start + 119)
    for r in range(start, end + 1):
        if r > start:
            a = cell_text(sh, r, 0)
            if PERIOD_RE.match(a):
                break
        v = cell_text(sh, r, 10)
        if v.isdigit() and 1 <= int(v) <= 80:
            cur.append(int(v))
            continue
        if len(cur) >= 19:
            runs.append(cur)
        cur = []
    if len(cur) >= 19:
        runs.append(cur)

    pts: list[int] = []
    for cand in reversed(runs):
        uniq = list(dict.fromkeys(cand))
        if len(uniq) == 20:
            pts = uniq
            break
    if not pts and runs:
        pts = list(dict.fromkeys(runs[-1]))
    if pts and len(pts) < 20:
        note = f"K列仅{len(pts)}码"
    if not pts:
        note = "K列未取到19码以上点位段"

    # 三高特征池：块首行 +22..+32（1-based），列 12..25（1-based）
    tri = {"repeat_high": [], "edge_high_left": [], "edge_high_right": [], "cold_high": []}
    for r in range(period_row + 21, min(sh.nrows, period_row + 32)):
        label = cell_text(sh, r, 0)
        if "重复高概率" in label:
            tri["repeat_high"] = [int(cell_text(sh, r, c)) for c in range(11, 25)
                                  if cell_text(sh, r, c).isdigit()]
        elif "边码高概率" in label:
            tri["edge_high_left"] = [int(cell_text(sh, r, c)) for c in range(11, 15)
                                     if cell_text(sh, r, c).isdigit()]
            tri["edge_high_right"] = [int(cell_text(sh, r, c)) for c in range(16, 22)
                                      if cell_text(sh, r, c).isdigit()]
        elif "冷号高概率" in label:
            tri["cold_high"] = [int(cell_text(sh, r, c)) for c in range(11, 25)
                                if cell_text(sh, r, c).isdigit()]

    m = PERIOD_FROM_NAME.search(os.path.basename(path))
    # 期号校准：A 列期号偶有「比实际内容早一期」的情况，用 20 码反查台账更可靠
    resolved = found
    if len(pts) == 20:
        hits = _index().get(tuple(sorted(pts)), [])
        if len(hits) == 1:
            resolved = hits[0]
        elif len(hits) > 1:
            resolved = min(hits, key=lambda p: abs(int(p) - int(found)))
        if resolved != found:
            note = (note + "; " if note else "") + f"期号按点位校准 {found}->{resolved}"
        else:
            # 台账冲突自愈：块首行期号在 daily_points 里已有**不同**点位 → 说明这一块矩阵
            # 其实属于自下而上命中的本期行（相邻两行是 上一期/本期，而不是 本期/下期占位）。
            _led = load_daily_points().get(str(found))
            _lnums = {int(x) for x in (_led or "").split() if x.isdigit()}
            if _lnums and _lnums != set(pts) and hit_period != found:
                resolved = hit_period
                note = (note + "; " if note else "") + f"期号按台账冲突修正 {found}->{resolved}"
    return {
        "period": resolved,
        "name_period": m.group(1) if m else "",
        "filename": os.path.basename(path),
        "bytes": os.path.getsize(path),
        "md5": md5_of(path),
        "sheet": sh.name,
        "block_row": period_row + 1,
        "points": " ".join(f"{n:02d}" for n in pts),
        "points_count": len(pts),
        "repeat_high": " ".join(f"{n:02d}" for n in tri["repeat_high"]),
        "edge_high_left": " ".join(f"{n:02d}" for n in tri["edge_high_left"]),
        "edge_high_right": " ".join(f"{n:02d}" for n in tri["edge_high_right"]),
        "cold_high": " ".join(f"{n:02d}" for n in tri["cold_high"]),
        "note": note,
    }


def load_daily_points() -> dict[str, str]:
    out: dict[str, str] = {}
    if not os.path.exists(DAILY_POINTS):
        return out
    for line in open(DAILY_POINTS, encoding="utf-8", errors="replace"):
        m = re.search(r"period:(\d{7}).*?points:(.*)", line)
        if m:
            out[m.group(1)] = m.group(2).strip()
    return out


_IDX: dict[tuple, list[str]] | None = None


def _index() -> dict[tuple, list[str]]:
    """20 码（升序 tuple）-> 期号列表，用于按点位反查期号。"""
    global _IDX
    if _IDX is None:
        _IDX = {}
        for period, pts in load_daily_points().items():
            nums = [int(x) for x in pts.split() if x.isdigit()]
            if len(nums) == 20:
                _IDX.setdefault(tuple(sorted(nums)), []).append(period)
    return _IDX


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--check", action="store_true", help="与 daily_points.txt 对账")
    ap.add_argument("--out", default=OUT_CSV)
    args = ap.parse_args()

    files = [os.path.join(SRC_DIR, n) for n in sorted(os.listdir(SRC_DIR))
             if n.lower().endswith((".xls", ".xlsx", ".xlsm")) and not n.startswith("_")]
    if args.limit:
        files = files[: args.limit]
    if not files:
        print("[ERR] 没找到源文件", file=sys.stderr)
        return 2

    rows, errs = [], 0
    for i, path in enumerate(files, 1):
        try:
            rows.append(extract(path))
        except Exception as exc:  # 单份坏表不拖垮整批
            errs += 1
            rows.append({"filename": os.path.basename(path), "note": f"解析失败: {type(exc).__name__}: {exc}"})
        if i % 10 == 0 or i == len(files):
            print(f"  [{i}/{len(files)}] 已抽 {sum(1 for r in rows if r.get('points'))} 份含点位", flush=True)

    os.makedirs(os.path.dirname(args.out), exist_ok=True)
    with open(args.out, "w", newline="", encoding="utf-8-sig") as fh:
        w = csv.DictWriter(fh, fieldnames=FIELDS, extrasaction="ignore")
        w.writeheader()
        w.writerows(rows)

    ok = [r for r in rows if r.get("points")]
    total_src = sum(r.get("bytes") or 0 for r in rows)
    out_size = os.path.getsize(args.out)
    print(f"抽出 {len(ok)}/{len(rows)} 份有点位，失败 {errs} 份")
    print(f"原始 {total_src / 1048576:.1f} MB -> 抽取件 {out_size / 1024:.1f} KB (压缩 {total_src / max(out_size, 1):.0f}x)")

    if args.check:
        daily = load_daily_points()
        same = diff = missing = 0
        bad = []
        for r in ok:
            p = r["period"]
            if p not in daily:
                missing += 1
                continue
            if " ".join(daily[p].split()) == r["points"]:
                same += 1
            else:
                diff += 1
                bad.append((p, daily[p], r["points"]))
        print(f"与 daily_points 对账: 一致 {same} / 不一致 {diff} / 该期不在 daily_points {missing}")
        for p, d, x in bad[:5]:
            print(f"  {p}\n    daily: {d}\n    抽出 : {x}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
