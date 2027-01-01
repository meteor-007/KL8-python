#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""点位图 Excel 导入的纯 Python 兜底通道（不依赖 Excel/WPS COM）。

背景：2026-12-22 起本机 Excel COM（Excel.Application / Ket.Application）
注册失效（REGDB_E_CLASSNOTREG），import_daily_excel.ps1 无法打开工作簿。
本脚本用 xlrd 复刻 PS1 的抽取口径（复用 scripts/ops/extract_points_from_xls.py
里已对齐的实现），把「点位图」最新块写入 daily_points.txt 与 tri_high_points.json。

口径与 PS1 一致：
- 目标期必须 = 开奖库最新期 + 1（diff<1 → exit 2 旧文件；diff>1 → exit 3 超前）
- daily_points 行格式 date:YYYY-MM-DD,period:NNNNNNN,points:01 02 ...
- tri_high 记录含 period/date/repeat_high/edge_high_left/edge_high_right/cold_high

用法：
  python scripts/import_daily_excel_py.py            # 自动挑最新候选文件
  python scripts/import_daily_excel_py.py --file X    # 指定文件
  python scripts/import_daily_excel_py.py --check     # 只解析不落盘
"""
from __future__ import annotations

import argparse
import datetime as _dt
import importlib.util
import json
import os
import re
import shutil
import sys

# 控制台编码兜底：GBK 控制台下 emoji/中文 print 会抛 UnicodeEncodeError
try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

_HERE = os.path.dirname(os.path.abspath(__file__))
_DATA = os.path.dirname(_HERE)
sys.path.insert(0, _DATA)

from backend.utils.paths import get_project_root  # noqa: E402

ROOT = get_project_root()
HISTORY = os.path.join(ROOT, "storage", "raw", "kl8_history_final.txt")
DAILY_POINTS = os.path.join(ROOT, "storage", "raw", "daily_points.txt")
TRI_HIGH = os.path.join(ROOT, "storage", "points", "tri_high_points.json")
VALIDATION_DIR = os.path.join(ROOT, "validation", "file")

_EXTRACTOR_PATH = os.path.join(_DATA, "scripts", "ops", "extract_points_from_xls.py")


def _load_extractor():
    spec = importlib.util.spec_from_file_location("kl8_extract_points", _EXTRACTOR_PATH)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _period_of(d: _dt.date) -> int:
    """期号编码：YYYY*1000 + 当年第几天（如 2027001 = 2027-01-01）。"""
    return d.year * 1000 + int(d.strftime("%j"))


def _date_of_period(period: int) -> _dt.date:
    year, doy = divmod(int(period), 1000)
    return _dt.date(year, 1, 1) + _dt.timedelta(days=doy - 1)


def _read_last_period() -> tuple[int, _dt.date]:
    with open(HISTORY, encoding="utf-8", errors="replace") as fh:
        first = fh.readline().strip()
    m = re.search(r"date:([\d\-]+),period:(\d+)", first)
    if not m:
        raise SystemExit(f"无法解析历史文件首行: {first[:80]}")
    return int(m.group(2)), _dt.date.fromisoformat(m.group(1))


def _candidates(explicit: str | None) -> list[str]:
    if explicit:
        return [explicit]
    files = []
    for name in os.listdir(VALIDATION_DIR):
        if not name.lower().endswith(".xls"):
            continue
        p = os.path.join(VALIDATION_DIR, name)
        if os.path.isfile(p):
            files.append(p)
    files.sort(key=lambda p: os.path.getmtime(p), reverse=True)
    return files[:6]


def _pick(extractor) -> dict:
    last_period, _ = _read_last_period()
    target = last_period + 1
    best = None
    for p in _candidates(None):
        try:
            r = extractor.extract(p)
        except Exception:
            continue
        if r.get("period") is None:
            continue
        if best is None:
            best = r
        if int(r["period"]) == target:
            return r
    if best is None:
        raise SystemExit("❌ 未找到可解析出 20 码点位块的点位图文件")
    return best


def _write_daily_points(period: int, date_str: str, points: list[str]) -> None:
    line = f"date:{date_str},period:{period},points:{' '.join(points)}"
    lines = []
    if os.path.exists(DAILY_POINTS):
        with open(DAILY_POINTS, encoding="utf-8", errors="replace") as fh:
            lines = [ln.rstrip("\r\n") for ln in fh if ln.strip()]
    updated, found = [], False
    for ln in lines:
        if f"period:{period}" in ln:
            updated.append(line)
            found = True
        else:
            updated.append(ln)
    if not found:
        updated.insert(0, line)

    bdir = os.path.join(os.path.dirname(DAILY_POINTS), "backup")
    os.makedirs(bdir, exist_ok=True)
    stamp = _dt.datetime.now().strftime("%Y%m%d_%H%M%S")
    shutil.copy2(DAILY_POINTS, os.path.join(bdir, f"daily_points_{stamp}.bak"))
    with open(DAILY_POINTS, "w", encoding="utf-8", newline="") as fh:
        fh.write("\r\n".join(updated))
    print(f"✅ 点位已落盘: {DAILY_POINTS} (period {period}, {len(points)} 码)")


def _write_tri_high(r: dict, date_str: str) -> None:
    if not os.path.exists(TRI_HIGH):
        return
    with open(TRI_HIGH, encoding="utf-8") as fh:
        data = json.load(fh)
    rec = {
        "period": str(r["period"]),
        "date": date_str,
        "repeat_high": [int(x) for x in r.get("repeat_high", "").split() if x.isdigit()],
        "edge_high_left": [int(x) for x in r.get("edge_high_left", "").split() if x.isdigit()],
        "edge_high_right": [int(x) for x in r.get("edge_high_right", "").split() if x.isdigit()],
        "cold_high": [int(x) for x in r.get("cold_high", "").split() if x.isdigit()],
    }
    records = list(data.get("records") or [])
    idx = next((i for i, x in enumerate(records) if str(x.get("period")) == rec["period"]), -1)
    if idx >= 0:
        records[idx] = rec
    else:
        records.insert(0, rec)
    data["records"] = records
    with open(TRI_HIGH, "w", encoding="utf-8", newline="") as fh:
        json.dump(data, fh, ensure_ascii=False, indent=2)
    print(f"✅ 三高特征已更新: {TRI_HIGH} (period {rec['period']})")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--file", default="")
    ap.add_argument("--check", action="store_true")
    ap.add_argument("--force-period", type=int, default=0,
                    help="人工确认后强制指定期号（当表内标签行有歧义时使用）")
    args = ap.parse_args()

    extractor = _load_extractor()
    last_period, last_date = _read_last_period()

    if args.file:
        r = extractor.extract(args.file)
        if not r.get("points"):
            raise SystemExit(f"❌ 该文件无可用点位块: {r.get('note')}")
    else:
        r = _pick(extractor)

    if args.force_period:
        print(f"⚠️ 人工指定期号 {args.force_period}（表内解析为 {r['period']}）")
        r["period"] = args.force_period

    period = int(r["period"])
    diff = period - last_period
    pts = r["points"].split()
    print(f"📌 选中文件: {os.path.basename(r['filename'])} → sheet [{r['sheet']}] 块首行 {r['block_row']}")
    print(f"📌 抓到期号: {period} (开奖库最新 {last_period})，点位: {' '.join(pts)}")

    # 期号是「YYYY + 当年第几天」，跨年时数字差会跳变（2026351 → 2027001 差 650），
    # 因此不能用 period - last_period 判断先后，一律换算成日期比较。
    expected = _period_of(last_date + _dt.timedelta(days=1))
    if period < expected:
        print(f"⏭️ 点位块 {period} 不晚于开奖库最新期 {last_period}，判定旧文件 (exit 2)")
        return 2
    if period > expected:
        ahead = (_date_of_period(period) - last_date).days
        print(f"❌ 点位块 {period} 超前开奖库 {ahead} 天，拒绝写入 (exit 3)")
        return 3

    target_date = _date_of_period(period).isoformat()
    if args.check:
        print("🔎 CheckOnly：解析完成，不落盘")
        return 0

    _write_daily_points(period, target_date, pts)
    _write_tri_high(r, target_date)
    print(f"🎉 目标期 {period} 点位/三高导入完成")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
