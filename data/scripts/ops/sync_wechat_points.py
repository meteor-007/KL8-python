# -*- coding: utf-8 -*-
"""微信收件目录 → validation/file 点位三件套同步。

背景
----
微信电脑版把收到的文件平铺在 `C:\\xwechat_files\\<wxid>\\msg\\file\\YYYY-MM\\` 下,
只按月份归档, 文件名只有期号 + 重复计数(`2026350.xls`、`2026350(1).xls`、`2026350(1)(1).xls`),
三个文件从名字上无法区分。本脚本用 **sheet 名** 判定类型(稳定), 再按「同类型里体积最大」去重,
复制成管道需要的中文名: `<期号>-点位图.xls` / `<期号>-胆图.xls` / `<期号>-统计图.xls`。

判定规则(2026-12 实测)
----------------------
- 统计图: 含 `图表0` / `图表3遗漏值中奖期数表` 之类 sheet
- 点位图: 含 `快乐8点位图（思静分享）`
- 胆图  : 含 `快乐8游戏找胆图（初级版）`

用法
----
  python data/scripts/ops/sync_wechat_points.py                # 取最近 3 天内最新期号
  python data/scripts/ops/sync_wechat_points.py --period 2026351
  python data/scripts/ops/sync_wechat_points.py --dry-run      # 只看不复制

退出码: 0=三类齐全(已复制或已存在); 2=缺件; 1=异常
"""
from __future__ import annotations

import argparse
import re
import shutil
import sys
import time
from pathlib import Path

DEFAULT_SRC = Path(r"C:\xwechat_files\wxid_75789r1mv07c22_6cc0\msg\file")
DATA = Path(__file__).resolve().parents[2]
DEFAULT_DST = DATA / "validation" / "file"

NAME_RE = re.compile(r"^(20\d{5})((?:\(\d+\))*)\.(xls|xlsx|xlsm)$", re.I)
KIND_ORDER = ("点位图", "胆图", "统计图")
DRAW_FILE = DATA / "storage" / "raw" / "kl8_history_final.txt"


def last_drawn_period() -> int | None:
    """开奖库最新一期期号（文件首行）。"""
    try:
        with open(DRAW_FILE, encoding="utf-8", errors="replace") as f:
            first = f.readline()
        m = re.search(r"period:(\d{5,7})", first)
        return int(m.group(1)) if m else None
    except Exception:
        return None


def classify(path: Path) -> str | None:
    """按 sheet 名判定类型; 打不开的文件返回 None。"""
    try:
        import xlrd
        book = xlrd.open_workbook(str(path), on_demand=True)
        names = [str(n) for n in book.sheet_names()]
        book.release_resources()
    except Exception:
        return None
    joined = "|".join(names)
    if any(n.startswith("图表") for n in names):
        return "统计图"
    if "点位图" in joined and "截图表" in joined:
        return "点位图"
    if "找胆图" in joined or "胆组" in joined:
        return "胆图"
    return None


def scan(src: Path, days: float) -> dict[int, dict[str, list[Path]]]:
    cutoff = time.time() - days * 86400
    found: dict[int, dict[str, list[Path]]] = {}
    for f in src.rglob("*"):
        if not f.is_file():
            continue
        m = NAME_RE.match(f.name)
        if not m:
            continue
        if f.stat().st_mtime < cutoff:
            continue
        period = int(m.group(1))
        kind = classify(f)
        if not kind:
            continue
        found.setdefault(period, {}).setdefault(kind, []).append(f)
    return found


def main() -> int:
    # schtasks 调用时控制台是 GBK，统一成 UTF-8 再输出，避免 emoji/中文抛 UnicodeEncodeError
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass
    ap = argparse.ArgumentParser()
    ap.add_argument("--src", default=str(DEFAULT_SRC))
    ap.add_argument("--dst", default=str(DEFAULT_DST))
    ap.add_argument("--period", type=int, default=None)
    ap.add_argument("--days", type=float, default=3.0, help="只看最近 N 天收到的文件")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--force", action="store_true", help="同名文件已存在且大小不同时覆盖(旧件备份到 _archive)")
    args = ap.parse_args()

    src, dst = Path(args.src), Path(args.dst)
    if not src.is_dir():
        print(f"❌ 源目录不存在: {src}")
        return 1
    found = scan(src, args.days)
    if not found:
        print(f"⚠️ 最近 {args.days} 天在 {src} 没找到点位三件套")
        return 2
    period = args.period or max(found)
    if args.period is None:
        last = last_drawn_period()
        if last and max(found) < last + 1:
            print(f"⚠️ 未就绪：开奖库最新 {last}，应等 {last+1} 的文件；"
                  f"微信目录里最新只有 {max(found)}（可能在旧文件里打转，不复制）")
            return 2
    kinds = found.get(period, {})
    print(f"目标期 {period} ｜ 候选: " + ", ".join(f"{k}x{len(v)}" for k, v in kinds.items()))

    done, missing = [], []
    for kind in KIND_ORDER:
        cands = kinds.get(kind) or []
        if not cands:
            missing.append(kind)
            continue
        best = max(cands, key=lambda p: p.stat().st_size)
        target = dst / f"{period}-{kind}.xls"
        if target.exists():
            if target.stat().st_size == best.stat().st_size:
                print(f"   = {kind}: 已存在且大小一致，跳过 ({target.name})")
                done.append(kind)
                continue
            if not args.force:
                # 不往投放目录塞 -new 文件（会干扰导入器的同名候选），只告警
                print(f"   ! {kind}: 已存在但大小不同，跳过（确认要替换请加 --force，旧件进 _archive）")
                done.append(kind)
                continue
            arch = dst / "_archive"
            arch.mkdir(exist_ok=True)
            shutil.move(str(target), str(arch / f"{target.stem}.bak{int(time.time())}{target.suffix}"))
            print(f"   ~ {kind}: 旧件已备份到 _archive，准备覆盖")
        if args.dry_run:
            print(f"   + {kind}: {best.name} ({best.stat().st_size/1048576:.1f}MB) → {target.name} [dry-run]")
        else:
            shutil.copy2(best, target)
            print(f"   ✅ {kind}: {best.name} ({best.stat().st_size/1048576:.1f}MB) → {target.name}")
        done.append(kind)

    if missing:
        print(f"⚠️ {period} 缺少: {' / '.join(missing)}")
        return 2
    print(f"✅ {period} 点位三件套就绪（{dst}）")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
