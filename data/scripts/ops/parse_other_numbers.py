"""从「找胆图」源文件解析点位图之外的号码集合。

已确认的额外号码来源（2026325(1).xls / 2026326(1).xls / 2026327(1).xls）：
  1. 快乐8游戏找胆图（初级版）      每期 20 码（期数矩阵行）
  2. 快乐八找胆图{NNN}期复盘找规律  每期 20 码（期数矩阵行，含当期开奖对照列）
  3. 思静分享胆组系列               每期若干胆组（3 码一组，空列分隔）
  4. 快乐8游戏杀号（1）             每期若干组 2 码（按胆组统计，空列分隔）
  5. 快乐7找规律复盘围大底          每期命中数（期数,值）

用法：
  python data/scripts/ops/parse_other_numbers.py                # 自动解析最近 3 期
  python data/scripts/ops/parse_other_numbers.py --period 2026327
  python data/scripts/ops/parse_other_numbers.py --out data/storage/points/other_numbers.json

输出 JSON：{period: {dan_codes_20, replay_20, dan_groups, kill_groups, replay_hit_count}}
若 data/storage/raw/kl8_history_final.txt 有该期开奖，附带命中统计。
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
from pathlib import Path

import xlrd

ROOT = Path(__file__).resolve().parents[3]
FILE_DIR = ROOT / "data" / "validation" / "file"
HISTORY = ROOT / "data" / "storage" / "raw" / "kl8_history_final.txt"
OUT_DEFAULT = ROOT / "data" / "storage" / "points" / "other_numbers.json"

# 期号 -> 候选找胆图源文件（矩阵逐日滚动，新文件含最近若干期）
CANDIDATES = {
    "2026325": ["2026327(1).xls", "2026326(1).xls", "2026325(1).xls"],
    "2026326": ["2026327(1).xls", "2026326(1).xls"],
    "2026327": ["2026327(1).xls"],
}


# 源文件名两代：老版 2026327(1).xls、新版 2026329-胆图.xls
MATRIX_RE = re.compile(r"^(2026\d{3})(?!\d)[^/]*\.xls$")
MATRIX_HINTS = ("胆图", "(1)")


def discover_matrix_files() -> list[tuple[int, Path]]:
    """扫描 validation/file 下的找胆图源文件，按文件名期号升序返回。"""
    out: list[tuple[int, Path]] = []
    if FILE_DIR.exists():
        for pth in FILE_DIR.iterdir():
            m = MATRIX_RE.match(pth.name)
            if not (m and pth.is_file()):
                continue
            if not any(h in pth.name for h in MATRIX_HINTS):
                continue
            out.append((int(m.group(1)), pth))
    return sorted(out)


def default_periods(n: int = 3) -> list[str]:
    """默认解析期号：取最新源文件里最近 n 期；源文件缺失时退回历史最新 n 期。"""
    files = discover_matrix_files()
    if files:
        try:
            wb = xlrd.open_workbook(str(files[-1][1]), on_demand=True)
            name = next((s for s in wb.sheet_names() if s.startswith("快乐8游戏找胆图")), None)
            if name:
                rows = sorted(_last_period_rows(wb.sheet_by_name(name)))
                if rows:
                    return rows[-n:]
        except Exception:
            pass
    return sorted(load_history())[-n:]


def candidates_for(period: str, files: list[tuple[int, Path]] | None = None) -> list[str]:
    """某期的候选源文件：手工映射优先，否则取「文件名期号 >= 该期」的最近若干个。"""
    explicit = [n for n in CANDIDATES.get(period, []) if (FILE_DIR / n).exists()]
    if explicit:
        return explicit
    files = discover_matrix_files() if files is None else files
    if not files:
        return []
    p = int(period)
    newer = sorted((fp - p, path.name) for fp, path in files if fp >= p)
    if newer:
        return [name for _, name in newer[:6]]
    return [files[-1][1].name]


def _txt(v) -> str:
    if v is None or v == "":
        return ""
    if isinstance(v, float):
        return str(int(v)) if v == int(v) else str(v).strip()
    return str(v).strip()


def _num(v) -> int | None:
    s = _txt(v)
    if not s:
        return None
    try:
        n = int(float(s))
    except ValueError:
        return None
    return n if 1 <= n <= 80 else None


def _num2(v) -> str:
    n = _num(v)
    return f"{n:02d}" if n else ""


def _period_key(v) -> str:
    s = _txt(v)
    s = re.sub(r"\.0$", "", s)
    if re.fullmatch(r"2026\d{3}", s):
        return s
    if re.fullmatch(r"\d{1,3}", s):          # 杀号表里是 001..327
        return "2026" + s.zfill(3)
    if re.fullmatch(r"26\d{3}", s):          # 5 位旧写法 26327
        return "2026" + s[-3:]
    return ""


def _last_period_rows(sh: xlrd.sheet.Sheet) -> dict[str, int]:
    """返回 期号 -> 行号（0 基），仅取 col A 像期号的行。"""
    out: dict[str, int] = {}
    for r in range(sh.nrows):
        p = _period_key(sh.cell_value(r, 0))
        if p:
            out[p] = r
    return out


def _row_nums(sh, r, cols) -> list[str]:
    out = []
    for c in cols:
        n = _num(sh.cell_value(r, c))
        if n:
            out.append(f"{n:02d}")
    return out


def _groups_with_blank(sh, r, start=1, end=None) -> list[list[str]]:
    """按空列切组：连续非空号码为 1 组。"""
    end = sh.ncols if end is None else end
    groups, cur = [], []
    for c in range(start, end):
        n = _num(sh.cell_value(r, c))
        if n:
            cur.append(f"{n:02d}")
        elif cur:
            groups.append(cur)
            cur = []
    if cur:
        groups.append(cur)
    return groups


def parse_file(path: Path, period: str) -> dict:
    wb = xlrd.open_workbook(str(path), on_demand=True)
    names = wb.sheet_names()
    out: dict = {"file": path.name, "sheets": names}

    def pick(*cands):
        for c in cands:
            if c in names:
                return c
        return None

    # 1) 初级版 20 码
    sh_name = pick("快乐8游戏找胆图（初级版）")
    if sh_name:
        sh = wb.sheet_by_name(sh_name)
        rows = _last_period_rows(sh)
        if period in rows:
            out["dan_codes_20"] = _row_nums(sh, rows[period], range(1, 21))

    # 2) 复盘找规律 20 码（最近一期 sheet）
    replay_candidates = [n for n in names if re.search(r"复盘找规律$", n)]
    for n in sorted(replay_candidates, key=lambda x: int(re.search(r"(\d{3})期", x).group(1)) if re.search(r"(\d{3})期", x) else 0, reverse=True):
        sh = wb.sheet_by_name(n)
        rows = _last_period_rows(sh)
        if period in rows:
            cols = range(1, 21)
            out["replay_20"] = _row_nums(sh, rows[period], cols)
            out["replay_sheet"] = n
            # 胆尾（复盘表 81-83 列，0-9 尾数）
            tails = []
            for c in range(81, 84):
                if c < sh.ncols:
                    v = _num(sh.cell_value(rows[period], c))
                    if v is not None:
                        tails.append(str(v))
            if tails:
                out["dan_tails"] = tails
            break

    # 3) 思静胆组（3 码一组）
    sh_name = pick("思静分享胆组系列")
    if sh_name:
        sh = wb.sheet_by_name(sh_name)
        rows = _last_period_rows(sh)
        if period in rows:
            out["dan_groups"] = _groups_with_blank(sh, rows[period], 1, 37)

    # 3b) 其余胆组系列（均为 3 码一组，空列分隔）
    for sheet_key, field in (
        ("未来亿元户up主播分享胆组系列", "dan_groups_yiyuan"),
        ("思静胆组系列（二）", "dan_groups_sijing2"),
        ("思静胆组系列（三）", "dan_groups_sijing3"),
    ):
        sn = pick(sheet_key)
        if sn:
            sh = wb.sheet_by_name(sn)
            rows = _last_period_rows(sh)
            if period in rows:
                out[field] = _groups_with_blank(sh, rows[period], 1, 41)

    # 4) 杀号（1）（2 码一组）
    sh_name = pick("快乐8游戏杀号（1）")
    if sh_name:
        sh = wb.sheet_by_name(sh_name)
        rows = _last_period_rows(sh)
        if period in rows:
            out["kill_groups"] = _groups_with_blank(sh, rows[period], 1, 31)

    # 4b) 杀号（2）
    sn = pick("快乐8游戏杀号（2）")
    if sn:
        sh = wb.sheet_by_name(sn)
        rows = _last_period_rows(sh)
        if period in rows:
            out["kill_groups2"] = _groups_with_blank(sh, rows[period], 1, 31)

    # 5) 复盘围大底命中数
    sh_name = pick("快乐8找规律复盘围大底")
    if sh_name:
        sh = wb.sheet_by_name(sh_name)
        for r in range(sh.nrows):
            if _txt(sh.cell_value(r, 0)).lstrip("0").endswith(period[-3:]) or _txt(sh.cell_value(r, 0)) == period[-3:]:
                val = _txt(sh.cell_value(r, 1))
                if val:
                    out["replay_hit_count"] = val
                    break
    return out


def load_history() -> dict[str, set[int]]:
    data: dict[str, set[int]] = {}
    if not HISTORY.exists():
        return data
    for line in HISTORY.read_text(encoding="utf-8").splitlines():
        m = re.search(r"period:(\d{7}).*?numbers:([\d\-]+)", line)
        if not m:
            continue
        nums = set()
        for tok in m.group(2).split("-"):
            try:
                n = int(tok)
            except ValueError:
                continue
            if 1 <= n <= 80:
                nums.add(n)
        if nums:
            data[m.group(1)] = nums
    return data


def hits(nums: list[str], draw: set[int]) -> list[int]:
    return sorted(n for n in map(int, nums) if n in draw)


def pattern_stats(period: str, hist: dict[str, set[int]]) -> dict:
    """按《快乐8游戏找胆图各种形态出号统计表》口径计算六形态。

    重码 = 本期开奖 ∩ 上期；边码 = 本期中与上期±1相邻（不含重码）；
    连码 = 本期开奖号里连续号的段数（≥2 连段）；马步号 = 本期开奖中与上期号码相差 2 的号；
    隔一期重码/边码 = 同上但对照上上期；上期关联 = 重码+边码。
    另给出下一期马步候选池 = 本期开奖号码 ±2。
    """
    out: dict = {}
    cur = hist.get(period)
    prev_p = f"{int(period) - 1:07d}"
    prev2_p = f"{int(period) - 2:07d}"
    prev = hist.get(prev_p)
    prev2 = hist.get(prev2_p)
    if prev is not None:
        cand = sorted({n for x in prev for n in (x - 2, x + 2) if 1 <= n <= 80})
        out["horse_candidates_next"] = [f"{n:02d}" for n in cand]
    if cur is None or prev is None:
        return out
    rep = cur & prev
    edge = {n for n in cur if (n - 1) in prev or (n + 1) in prev} - rep
    horse = {n for n in cur if (n - 2) in prev or (n + 2) in prev}
    s = sorted(cur)
    groups, run = 0, 0
    for a, b in zip(s, s[1:]):
        if b == a + 1:
            run += 1
        else:
            if run >= 1:
                groups += 1
            run = 0
    if run >= 1:
        groups += 1
    out.update({
        "repeat": [f"{n:02d}" for n in sorted(rep)],
        "edge": [f"{n:02d}" for n in sorted(edge)],
        "lian_groups": groups,
        "horse": [f"{n:02d}" for n in sorted(horse)],
        "repeat_prev2": [f"{n:02d}" for n in sorted(cur & prev2)] if prev2 else [],
        "edge_prev2": [f"{n:02d}" for n in sorted({n for n in cur if (n - 1) in prev2 or (n + 1) in prev2} - (cur & prev2))] if prev2 else [],
        "assoc_prev": len(rep | edge),
    })
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--period", action="append", help="期号，默认 325/326/327")
    ap.add_argument("--out", default=str(OUT_DEFAULT))
    args = ap.parse_args()
    periods = args.period or default_periods(3)
    hist = load_history()
    files = discover_matrix_files()

    result: dict = {"periods": {}, "draws_loaded": len(hist)}
    for p in periods:
        info: dict = {}
        for fn in candidates_for(p, files):
            path = FILE_DIR / fn
            if not path.exists():
                continue
            one = parse_file(path, p)
            for k in ("file", "dan_codes_20", "replay_20", "dan_tails", "dan_groups", "dan_groups_yiyuan", "dan_groups_sijing2", "dan_groups_sijing3", "kill_groups", "kill_groups2", "replay_hit_count"):
                if k not in info and one.get(k):
                    info[k] = one[k]
            if one.get("replay_sheet"):
                info.setdefault("replay_sheet", one["replay_sheet"])
        if not info:
            print(f"[SKIP] {p}: 所有候选文件均无数据")
            continue
        fn = info.get("file", "")
        info.setdefault("file_sources", {})
        draw = hist.get(p, set())
        summary = {k: info.get(k) for k in ("dan_codes_20", "replay_20", "dan_tails", "dan_groups", "dan_groups_yiyuan", "dan_groups_sijing2", "dan_groups_sijing3", "kill_groups", "kill_groups2", "replay_hit_count")}
        if draw:
            summary["draw"] = sorted(draw)
            if info.get("dan_codes_20"):
                summary["dan_codes_hits"] = hits(info["dan_codes_20"], draw)
            if info.get("replay_20"):
                summary["replay_hits"] = hits(info["replay_20"], draw)
            if info.get("dan_tails"):
                tails = set(info["dan_tails"])
                summary["dan_tails_hits"] = sum(1 for n in draw if str(n % 10) in tails)
            if info.get("kill_groups"):
                killed = [n for g in info["kill_groups"] for n in g]
                summary["kill_appeared"] = sorted(int(n) for n in killed if int(n) in draw)
        else:
            summary["draw"] = None
        try:
            summary["patterns"] = pattern_stats(p, hist)
        except Exception as exc:  # 不因分析失败影响解析
            summary["patterns_error"] = str(exc)
        result["periods"][p] = {**info, "summary": summary}
        print(f"\n== {p} ({fn}) ==")
        for k, v in summary.items():
            if k == "draw" and v:
                print(f"  {k}: {v}")
            else:
                print(f"  {k}: {v}")

    if not result["periods"]:
        print("[ABORT] 没有任何一期解析成功，保留现有输出文件不覆盖")
        return 2
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    # 合并写回：只更新本次解析到的期号，历史期（源文件已滚动的）保持原样，避免整份覆盖丢数据
    if out.exists():
        try:
            old = json.loads(out.read_text(encoding="utf-8"))
            old.setdefault("periods", {}).update(result["periods"])
            old["draws_loaded"] = result.get("draws_loaded", old.get("draws_loaded"))
            result = old
        except Exception as exc:
            print(f"[WARN] 读取已有 {out.name} 失败，本次全量覆盖: {exc}")
    out.write_text(json.dumps(result, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"\n写出 {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())