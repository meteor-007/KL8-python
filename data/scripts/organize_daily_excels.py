# -*- coding: utf-8 -*-
"""
每日点位 Excel 归档器
======================================================================
用途：
  每天把「点位图 / 找胆图 / 统计图」三份 Excel 丢进 data/validation/file，
  本脚本按文件名中的 7 位期号识别当期，按工作簿 Sheet 类型改名归档：

    2026325-点位图.xls
    2026325-胆图.xls
    2026325-统计图.xls

规则：
  1. 只处理「最新一期」（或 --period 指定期），不碰历史文件；
  2. 类型按 Sheet 名判断，优先级：点位图 > 找胆图 > 统计图；
  3. 已有同名规范文件时：同尺寸视为重复，移入 _archive/；
     新文件更大/更新则旧规范文件移入 _archive/，新文件顶上；
  4. 默认 dry-run，只打印计划；加 --apply 才真正移动/改名。

用法：
  python data/scripts/organize_daily_excels.py                # 预览最新一期
  python data/scripts/organize_daily_excels.py --apply        # 执行
  python data/scripts/organize_daily_excels.py --period 2026325 --apply
"""
import argparse
import datetime as _dt
import os
import re
import shutil
import sys
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass

BASE_DIR = Path(__file__).resolve().parents[1] / "validation" / "file"
ARCHIVE_DIR = BASE_DIR / "_archive"
PERIOD_RE = re.compile(r"(20\d{5})")
CANON_RE = re.compile(r"^\d{7}-(点位图|胆图|统计图)\.(xls|xlsx)$", re.IGNORECASE)
TYPES = ("点位图", "胆图", "统计图")


def _sheet_names(path: Path):
    """读取工作簿 Sheet 名；xls 用 xlrd，xlsx 用 openpyxl。"""
    if path.suffix.lower() == ".xlsx":
        from openpyxl import load_workbook
        wb = load_workbook(path, read_only=True, data_only=True)
        try:
            return list(wb.sheetnames)
        finally:
            wb.close()
    import xlrd
    wb = xlrd.open_workbook(str(path), on_demand=True)
    try:
        return [wb.sheet_by_index(i).name for i in range(wb.nsheets)]
    finally:
        wb.release_resources()


def classify(path: Path):
    """按 Sheet 名判断类型；点位图优先。"""
    try:
        names = _sheet_names(path)
    except Exception as exc:
        print(f"  [WARN] 读取失败，跳过 {path.name}: {exc}")
        return None
    joined = "\n".join(names)
    if "快乐8点位图" in joined:
        return "点位图"
    if "找胆图" in joined:
        return "胆图"
    if ("统计图" in joined) or ("图表" in joined) or ("走势图" in joined):
        return "统计图"
    return None


def period_of(path: Path):
    m = PERIOD_RE.search(path.name)
    return m.group(1) if m else None


def archive(path: Path, apply: bool):
    """移入 _archive/，加时间戳避免重名。"""
    ARCHIVE_DIR.mkdir(parents=True, exist_ok=True)
    ts = _dt.datetime.now().strftime("%Y%m%d_%H%M%S")
    dest = ARCHIVE_DIR / f"{path.stem}.{ts}{path.suffix}"
    n = 1
    while dest.exists():
        dest = ARCHIVE_DIR / f"{path.stem}.{ts}_{n}{path.suffix}"
        n += 1
    print(f"  [ARCHIVE] {path.name} -> _archive/{dest.name}")
    if apply:
        shutil.move(str(path), str(dest))


def pick_best(paths):
    """优先修改时间新、其次体积大。"""
    return sorted(paths, key=lambda p: (p.stat().st_mtime, p.stat().st_size), reverse=True)[0]


def plan_period(period: str, apply: bool):
    if not BASE_DIR.is_dir():
        print(f"[ERROR] 目录不存在: {BASE_DIR}")
        return 1

    candidates = []
    for p in BASE_DIR.iterdir():
        if not p.is_file() or p.suffix.lower() not in (".xls", ".xlsx"):
            continue
        if p.name.startswith("~$") or p.name.startswith("."):
            continue
        if period_of(p) != period:
            continue
        # 已经是规范名的，不再当候选
        if CANON_RE.match(p.name):
            continue
        kind = classify(p)
        if kind:
            candidates.append({"path": p, "type": kind, "period": period, "size": p.stat().st_size})

    if not candidates:
        print(f"[INFO] 期号 {period} 没有待归档文件（或已全部规范命名）。")
        return 0

    print(f"\n期号 {period} 待归档文件：")
    for c in candidates:
        print(f"  - {c['path'].name}  [{c['type']}]  {c['size']/1024/1024:.1f} MB")

    actions = 0
    for kind in TYPES:
        group = [c for c in candidates if c["type"] == kind]
        if not group:
            continue
        best = pick_best([c["path"] for c in group])
        ext = best.suffix.lower()
        target = BASE_DIR / f"{period}-{kind}{ext}"
        target_exists = target.exists()

        if target_exists:
            t_size = target.stat().st_size
            t_mtime = target.stat().st_mtime
            b_size = best.stat().st_size
            b_mtime = best.stat().st_mtime
            if b_size == t_size:
                print(f"  [SKIP] {target.name} 已存在且尺寸相同，{best.name} 视为重复")
                actions += 1
                for c in group:
                    if c["path"] != target:
                        archive(c["path"], apply)
            elif b_mtime > t_mtime:
                print(f"  [REPLACE] {best.name} 比 {target.name} 更新，旧文件归档")
                archive(target, apply)
                print(f"  [RENAME] {best.name} -> {target.name}")
                if apply:
                    best.rename(target)
                actions += 1
                for c in group:
                    if c["path"] != best:
                        archive(c["path"], apply)
            else:
                print(f"  [KEEP] 保留 {target.name}，{best.name} 归档")
                actions += 1
                for c in group:
                    archive(c["path"], apply)
        else:
            print(f"  [RENAME] {best.name} -> {target.name}")
            if apply:
                best.rename(target)
            actions += 1
            for c in group:
                if c["path"] != best:
                    archive(c["path"], apply)

    print(f"\n{'已执行' if apply else '预览'}：{actions} 组动作。")
    if not apply:
        print("提示：确认无误后加 --apply 执行。")
    return 0


def main():
    parser = argparse.ArgumentParser(description="每日点位 Excel 按 期号-类型 归档")
    parser.add_argument("--period", default="", help="指定 7 位期号；默认取目录中最新的期号")
    parser.add_argument("--apply", action="store_true", help="真正执行改名/归档（默认只预览）")
    parser.add_argument("--dir", default="", help="覆盖默认目录 data/validation/file")
    args = parser.parse_args()

    global BASE_DIR, ARCHIVE_DIR
    if args.dir:
        BASE_DIR = Path(args.dir).resolve()
        ARCHIVE_DIR = BASE_DIR / "_archive"

    period = args.period.strip()
    if not period:
        periods = []
        if BASE_DIR.is_dir():
            for p in BASE_DIR.iterdir():
                if p.is_file() and p.suffix.lower() in (".xls", ".xlsx"):
                    pp = period_of(p)
                    if pp:
                        periods.append(pp)
        if not periods:
            print(f"[INFO] {BASE_DIR} 下没有带 7 位期号的文件。")
            return 0
        period = max(periods)

    if not re.fullmatch(r"20\d{5}", period):
        print(f"[ERROR] 期号格式不对: {period}")
        return 2
    return plan_period(period, args.apply)


if __name__ == "__main__":
    sys.exit(main())