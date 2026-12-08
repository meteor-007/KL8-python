#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""多维明细（点位/重码/边码/马步/连码/隔期/三高/胆组/杀号/胆尾/融合主推/分档）。

用途：把每天研报里原本"只给融合 20 码"这一层，展开成 ①~⑬ 的可核对维度清单，
并给出「点位×形态」的分档表（与 quality_numbers.py 的维度口径完全一致）。

口径（与 2026327 期人工版逐项对过）：
  ② 重码 = 点位 ∩ 上期开奖
  ③ 边码 = (上期开奖 ±1) − 上期开奖            ← 不裁点位，是全量边码池
  ④ 马步 = 上期开奖 ±2（不剔重码），并单独给"与点位重合"
  ⑤ 连码 = 点位内相邻成对
  ⑥ 隔一重码 = 点位 ∩ 上上期开奖
  ⑦ 隔一边码 = (上上期开奖 ±1) − 上上期 − 上期
  ⑧ 上期关联 = 重码 ∪ 边码；隔期关联 = 隔一重 ∪ 隔一边
  ⑨ 三高 = 源表点位图自带的 重高 / 边高(左+右) / 冷高
  ⑬ 分档分 = 点位 1 + 重码 1 + 边码 1 + 马步 1 + 连码 0.5

产物（每次调用都会落盘，供研报/接口/复盘共用一份口径）：
  data/storage/points/multidim_<period>.json   机器可读全维度
  可选 --out 再写一份独立 markdown

用法：
    python scripts/ops/multidim_report.py --period 2026328
    python scripts/ops/multidim_report.py --period 2026328 --out storage/reports/多维明细_2026328.md
"""
from __future__ import annotations

import argparse
import csv
import datetime
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
DATA = ROOT / "data"
HIST = DATA / "storage" / "raw" / "kl8_history_final.txt"
POINTS = DATA / "storage" / "raw" / "daily_points.txt"
SRC_CSV = DATA / "storage" / "points" / "points_from_sources.csv"
OTHER_JSON = DATA / "storage" / "points" / "other_numbers.json"
OTHER_HIST = DATA / "storage" / "points" / "other_numbers_history.json"
QUALITY = DATA / "storage" / "points" / "quality_{period}.json"
FUSION = DATA / "storage" / "points" / "fusion_pick.json"
ARTIFACT = DATA / "storage" / "points" / "multidim_{period}.json"

SCHEMA = 1


def f(nums) -> str:
    return " ".join(f"{int(n):02d}" for n in sorted(nums))


def load_draws() -> dict[str, set[int]]:
    out = {}
    if not HIST.exists():
        return out
    for line in HIST.read_text(encoding="utf-8").splitlines():
        m = re.search(r"period:(\d{7}).*?numbers:([\d\-]+)", line)
        if m:
            out[m.group(1)] = {int(t) for t in m.group(2).split("-")}
    return out


def load_points() -> dict[str, list[int]]:
    out = {}
    if not POINTS.exists():
        return out
    for line in POINTS.read_text(encoding="utf-8").splitlines():
        m = re.search(r"period:(\d{7}),points:([\d\s]+)", line)
        if m:
            out[m.group(1)] = [int(t) for t in m.group(2).split()]
    return out


def load_source_row(period: str) -> dict:
    if not SRC_CSV.exists():
        return {}
    with open(SRC_CSV, encoding="utf-8-sig", newline="") as fh:
        for r in csv.DictReader(fh):
            if r.get("period") == period:
                return r
    return {}


def _split(s: str) -> list[int]:
    return [int(t) for t in (s or "").split() if t.strip().isdigit()]


def _load_other(period: str) -> dict:
    if OTHER_JSON.exists():
        try:
            got = json.loads(OTHER_JSON.read_text(encoding="utf-8")).get("periods", {}).get(period, {})
            if got:
                return got
        except Exception:
            pass
    try:
        hist = json.loads(OTHER_HIST.read_text(encoding="utf-8"))
        return hist.get("records", {}).get(period, {}) or {}
    except Exception:
        return {}


def compute(period: str) -> dict:
    """算出该期全部维度，返回纯数据 dict（markdown / JSON 共用一份口径）。"""
    p = int(period)
    draws, points = load_draws(), load_points()
    prev_key, prev2_key = f"{p - 1:07d}", f"{p - 2:07d}"
    prev, prev2 = draws.get(prev_key, set()), draws.get(prev2_key, set())
    pts = set(points.get(period, []))

    d: dict = {
        "schema": SCHEMA,
        "period": period,
        "prev_period": prev_key,
        "prev2_period": prev2_key,
        "prev_draw": sorted(prev),
        "prev2_draw": sorted(prev2),
        "points": sorted(pts),
        "degraded": [],
    }
    if not pts:
        d["degraded"].append("daily_points 缺该期点位")
        return d

    rep = pts & prev if prev else set()
    edge = {n for n in prev for n in (n - 1, n + 1) if 1 <= n <= 80} - prev
    horse = {n for n in prev for n in (n - 2, n + 2) if 1 <= n <= 80}
    if not prev:
        d["degraded"].append(f"缺上期开奖 {prev_key}")

    s = sorted(pts)
    pairs = [[a, b] for a, b in zip(s, s[1:]) if b - a == 1]
    lian = {n for a, b in pairs for n in (a, b)}

    rep2 = pts & prev2 if prev2 else set()
    edge2 = {n for n in prev2 for n in (n - 1, n + 1) if 1 <= n <= 80} - prev2 - prev
    if not prev2:
        d["degraded"].append(f"缺上上期开奖 {prev2_key}")

    d.update({
        "repeat_codes": sorted(rep),
        "edge_codes": sorted(edge),
        "horse_codes": sorted(horse),
        "horse_hit_points": sorted(horse & pts),
        "pairs": pairs,
        "lian_codes": sorted(lian),
        "repeat2_codes": sorted(rep2),
        "edge2_codes": sorted(edge2),
        "prev_related": sorted(rep | edge),
        "prev2_related": sorted(rep2 | edge2),
    })

    row = load_source_row(period)
    th = {
        "repeat_high": _split(row.get("repeat_high", "")),
        "edge_high_left": _split(row.get("edge_high_left", "")),
        "edge_high_right": _split(row.get("edge_high_right", "")),
        "edge_high": sorted(set(_split(row.get("edge_high_left", ""))) | set(_split(row.get("edge_high_right", "")))),
        "cold_high": _split(row.get("cold_high", "")),
    }
    if not any(th.values()):
        d["degraded"].append("点位图台账缺三高（repeat_high/edge_high/cold_high 为空）")
    d["three_high"] = th

    other = _load_other(period)
    if not other:
        d["degraded"].append("other_numbers 缺该期（20码胆/胆组/杀号/胆尾）")
    d["other_numbers"] = {
        "file": other.get("file"),
        "dan_codes_20": other.get("dan_codes_20") or [],
        "dan_groups": other.get("dan_groups") or [],
        "dan_groups_yiyuan": other.get("dan_groups_yiyuan") or [],
        "dan_groups_sijing2": other.get("dan_groups_sijing2") or [],
        "kill_groups": other.get("kill_groups") or [],
        "kill_groups2": other.get("kill_groups2") or [],
        "dan_tails": other.get("dan_tails") or [],
    }
    if not d["other_numbers"]["dan_tails"]:
        d["degraded"].append("胆尾：源表未提供该列（327/328 实测均无）")

    picks = []
    if FUSION.exists():
        try:
            fp = json.loads(FUSION.read_text(encoding="utf-8"))
            if str(fp.get("period")) == period:
                picks = [int(n) for n in (fp.get("picks") or [])]
        except Exception:
            picks = []
    if not picks:
        d["degraded"].append("fusion_pick.json 缺该期融合码")
    d["fusion_picks"] = picks

    qf = Path(str(QUALITY).format(period=period))
    tiers: dict[str, dict] = {}
    if not qf.exists():
        d["degraded"].append("quality 产物缺该期分档")
        d["tiers"] = tiers
        d["zero_score"] = []
        return d

    q = json.loads(qf.read_text(encoding="utf-8"))
    cats = {r["num"]: r["cats"] for r in q.get("ranked", [])}
    buckets: dict[float, list] = {}
    for num, cs in cats.items():
        sc = sum(1.0 for c in cs if c != "连码") + (0.5 if "连码" in cs else 0.0)
        buckets.setdefault(sc, []).append((int(num), "点位" in cs, cs))

    for sc in sorted(buckets, reverse=True):
        if sc <= 0:
            continue
        items = sorted(buckets[sc])
        tiers[f"{sc:g}"] = {
            "score": sc,
            "numbers": [x[0] for x in items],
            "detail": {f"{num:02d}": cs for num, inp, cs in items},
        }
    d["tiers"] = tiers
    d["zero_score"] = sorted(n for sc, items in buckets.items() if sc <= 0 for n in [x[0] for x in items])
    d["quality"] = {
        "file": qf.name,
        "counts": q.get("counts"),
        "generated_at": q.get("generated_at"),
    }
    return d


def build(period: str) -> list[str]:
    """返回该期的 markdown 明细行（不写文件）。缺数据的分项降级为「—」。"""
    d = compute(period)
    pts = set(d["points"])
    prev_key, prev2_key = d["prev_period"], d["prev2_period"]
    L: list[str] = []
    A = L.append
    A(f"## 十一、多维明细（{period} 期 · ①~⑬ 全维度核对）")
    A("")

    if not pts:
        A("> ⚠️ 本期点位未录入（daily_points.txt 缺该期），以下维度无法计算。")
        return L

    A(f"**① 点位（{len(pts)} 码）**　{f(pts)}")
    A("")

    if d["prev_draw"]:
        rep = d["repeat_codes"]
        edge = d["edge_codes"]
        horse = d["horse_codes"]
        horse_hit = d["horse_hit_points"]
        A(f"**② 重码（{prev_key} 开出、{len(rep)} 个）**　{f(rep) if rep else '—'}")
        A("")
        A(f"**③ 边码（{prev_key} ±1、剔重码，{len(edge)} 个）**　{f(edge) if edge else '—'}")
        A("")
        A(f"**④ 马步（{prev_key} ±2，{len(horse)} 个）**　{f(horse) if horse else '—'}　"
          f"其中与点位重合（{len(horse_hit)} 个）：{f(horse_hit) if horse_hit else '—'}")
        A("")
    else:
        A(f"> ⚠️ 缺上期（{prev_key}）开奖，②③④ 无法计算。")
        A("")

    pairs = d.get("pairs") or []
    lian = d.get("lian_codes") or []
    A(f"**⑤ 连码（点位内成对，{len(pairs)} 对）**　"
      + (" / ".join(f"{a:02d}-{b:02d}" for a, b in pairs) if pairs else "—")
      + (f"　→ 成员 {f(lian)}" if lian else ""))
    A("")

    if d["prev2_draw"]:
        rep2 = d["repeat2_codes"]
        edge2 = d["edge2_codes"]
        A(f"**⑥ 隔一重码（∩{prev2_key}，{len(rep2)} 个）**　{f(rep2) if rep2 else '—'}")
        A("")
        A(f"**⑦ 隔一边码（{prev2_key} ±1、剔 {prev2_key}/{prev_key}，{len(edge2)} 个）**　"
          f"{f(edge2) if edge2 else '—'}")
        A("")
        A(f"**⑧ 上期关联（重码+边码，{len(d['prev_related'])} 个）**　{f(d['prev_related']) if d['prev_related'] else '—'}")
        A(f"　隔期关联（隔一重+隔一边，{len(d['prev2_related'])} 个）：{f(d['prev2_related']) if d['prev2_related'] else '—'}")
        A("")
    else:
        A(f"> ⚠️ 缺上上期（{prev2_key}）开奖，⑥⑦⑧ 部分无法计算。")
        A("")

    th = d.get("three_high") or {}
    rh, el, er, ch = th.get("repeat_high", []), th.get("edge_high_left", []), th.get("edge_high_right", []), th.get("cold_high", [])
    A("**⑨ 三高**（源表点位图自带）")
    A("")
    A(f"- 重高（{len(rh)}）　{f(rh) if rh else '—'}")
    A(f"- 边高（左 {len(el)} + 右 {len(er)} = {len(set(el) | set(er))}）　"
      f"{f(set(el) | set(er)) if set(el) | set(er) else '—'}")
    A(f"- 冷高（{len(ch)}）　{f(ch) if ch else '—'}")
    A("")

    o = d.get("other_numbers") or {}
    dg, kg, kg2, tails = o.get("dan_groups") or [], o.get("kill_groups") or [], o.get("kill_groups2") or [], o.get("dan_tails") or []
    A(f"**⑩ 胆组（{len(dg)} 组）**　" + (" / ".join(" ".join(g) for g in dg) if dg else "—"))
    A("")
    A(f"**⑪ 杀号（{len(kg)} 组）**　" + (" / ".join(" ".join(g) for g in kg) if kg else "—"))
    A("")
    A(f"　杀号2（{len(kg2)} 组）：" + (" / ".join(" ".join(g) for g in kg2) if kg2 else "—"))
    A("")
    A("**⑫ 胆尾**　" + (" ".join(str(t) for t in tails) if tails else
                     "该期胆图未提供胆尾列（源表缺项），暂无"))
    A("")

    picks = d.get("fusion_picks") or []
    A(f"**⑬ 融合主推（{len(picks) or '—'} 码）**　{f(picks) if picks else '—'}")
    A("")

    tiers = d.get("tiers") or {}
    if not tiers:
        A("> ⚠️ 缺 quality 产物，分档表跳过（先跑 scripts/ops/quality_numbers.py）。")
        return L

    A("### 分档（点位 1 + 重码 1 + 边码 1 + 马步 1 + 连码 0.5）")
    A("")
    A("| 分 | 号码 | 构成 |")
    A("| --- | --- | --- |")
    for key in sorted(tiers, key=lambda k: -tiers[k]["score"]):
        t = tiers[key]
        nums = f(t["numbers"])
        tags = "；".join(f"{num}=" + "+".join(cs) for num, cs in t["detail"].items()) if t["score"] >= 1.5 else "（单维，略）"
        A(f"| {t['score']:g} | {nums} | {tags} |")
    zero = d.get("zero_score") or []
    if zero:
        A("")
        A(f"**0 分（{len(zero)} 个，非点位且不沾任何形态）**　{f(zero)}")
    A("")
    return L


def build_payload(period: str) -> dict:
    """机器可读全维度（含降级原因），供研报/接口/复盘消费。"""
    d = compute(period)
    d["generated_at"] = datetime.datetime.now().isoformat(timespec="seconds")
    d["source_ok"] = {k: bool(v) for k, v in (
        ("daily_points", d.get("points")),
        ("three_high", any((d.get("three_high") or {}).values())),
        ("other_numbers", bool((d.get("other_numbers") or {}).get("dan_groups"))),
        ("fusion_picks", bool(d.get("fusion_picks"))),
        ("tiers", bool(d.get("tiers"))),
    )}
    return d


def write_artifact(period: str) -> Path:
    out = Path(str(ARTIFACT).format(period=period))
    out.parent.mkdir(parents=True, exist_ok=True)
    payload = build_payload(period)
    out.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    return out


def selfcheck(periods: list[str] | None = None) -> int:
    """结构自检：最近 3 期跑一遍，验证维度集合互斥/包含关系与分档覆盖。

    不依赖任何硬编码号码，改动口径后第一时间能发现「越界/漏项」。
    """
    pts_all = load_points()
    keys = periods or sorted(pts_all)[-3:]
    bad: list[str] = []
    for period in keys:
        d = build_payload(period)
        pts = set(d["points"])
        if not pts:
            bad.append(f"{period}: 点位缺失")
            continue
        prev = set(d["prev_draw"])
        if set(d["repeat_codes"]) - pts:
            bad.append(f"{period}: 重码越出点位")
        if set(d["edge_codes"]) & prev:
            bad.append(f"{period}: 边码含上期开奖")
        if set(d["lian_codes"]) - pts:
            bad.append(f"{period}: 连码越出点位")
        if any(not (1 <= n <= 80) for n in d["horse_codes"]):
            bad.append(f"{period}: 马步越界")
        if d["tiers"]:
            covered = {n for t in d["tiers"].values() for n in t["numbers"]} | set(d["zero_score"])
            if pts - covered:
                bad.append(f"{period}: 分档漏点位 {sorted(pts - covered)}")
            if len(covered) != 80:
                bad.append(f"{period}: 分档覆盖 {len(covered)}/80")
        print(
            f"[{period}] 点位{len(pts)} 重码{len(d['repeat_codes'])} 边码{len(d['edge_codes'])} "
            f"马步{len(d['horse_codes'])} 连码{len(d['pairs'])}对 三高{len(d['three_high'].get('repeat_high') or [])}/"
            f"{len(d['three_high'].get('edge_high') or [])}/{len(d['three_high'].get('cold_high') or [])} "
            f"胆组{len(d['other_numbers']['dan_groups'])} 杀号{len(d['other_numbers']['kill_groups'])} "
            f"融合{len(d['fusion_picks'])} 档位{len(d['tiers'])} 降级{len(d['degraded'])}"
        )
    if bad:
        print("[FAIL] " + " | ".join(bad))
        return 1
    print("[OK] 多维明细结构自检通过")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--period", default="")
    ap.add_argument("--out", default="")
    ap.add_argument("--json-out", default="")
    ap.add_argument("--no-json", action="store_true")
    ap.add_argument("--selfcheck", action="store_true", help="最近 3 期结构自检，不写文件")
    args = ap.parse_args()

    if args.selfcheck:
        return selfcheck()

    if not args.period:
        ap.error("--period 必填（或用 --selfcheck）")

    if not args.no_json:
        p = Path(args.json_out) if args.json_out else write_artifact(args.period)
        if args.json_out:
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text(json.dumps(build_payload(args.period), ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"[ok] json {p}")

    lines = build(args.period)
    text = "\n".join(lines) + "\n"
    if args.out:
        out = Path(args.out)
        if not out.is_absolute():
            out = DATA / out
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(text, encoding="utf-8")
        print(f"[ok] {out}")
    else:
        sys.stdout.write(text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())