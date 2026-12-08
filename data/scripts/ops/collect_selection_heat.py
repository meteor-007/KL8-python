# -*- coding: utf-8 -*-
"""快乐8「少人选号码」数据采集 + 变动比对。

数据源（乐彩网 17500.cn 模拟大数据，用户口径的"第一篇/第二篇"）：
  第一篇 选号热度表 https://www.17500.cn/chart/kl8-xntztablen.html   每期 80 个号按热度排名（第1名最热 → 第80名最冷）
  第二篇 选号次数表 https://www.17500.cn/chart/kl8-xntztable.html    每期 80 个号各自的选号次数
用法：
  python scripts/ops/collect_selection_heat.py            # 采集最新一期并对比上次快照
  python scripts/ops/collect_selection_heat.py --no-save  # 只看不写快照
退出码 0 正常；1 抓取/解析失败。
"""
import json
import re
import html
import sys
import urllib.request
from datetime import datetime
from pathlib import Path

ZH_URL = "https://www.17500.cn/chart/kl8-xntztablen.html"   # 选号热度表
CS_URL = "https://www.17500.cn/chart/kl8-xntztable.html"    # 选号次数表
SNAP = Path("storage/outputs/selection_heat_snapshot.json")
UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/120 Safari/537.36"}
COLD_N = 20          # 关注最冷 20 名


def fetch(url):
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=25) as r:
        return r.read().decode("utf-8", "ignore")


def parse_table(s):
    m = re.search(r"<table[\s\S]*?</table>", s)
    if not m:
        raise RuntimeError("页面无 <table>")
    rows = []
    for r in re.findall(r"<tr[\s\S]*?</tr>", m.group(0)):
        cells = [html.unescape(re.sub(r"<[^>]+>", "", c)).strip()
                 for c in re.findall(r"<t[dh][^>]*>([\s\S]*?)</t[dh]>", r)]
        if len(cells) >= 20 and re.match(r"^\d{3,4}$", cells[0]):
            rows.append(cells)
    return rows


def heat_rank(cells):
    """热度表：cells[3:] 是第1名→第80名的号码，返回 {号码: 名次}，名次1最热。"""
    nums = [c.zfill(2) for c in cells[3:] if re.match(r"^\d{1,2}$", c)]
    return {n: i + 1 for i, n in enumerate(nums)}


def count_map(cells):
    """次数表：cells[3+i] 是号码 i+1 的选号次数。"""
    cnt = []
    for c in cells[3:]:
        c = c.replace(",", "")
        if re.match(r"^\d+$", c):
            cnt.append(int(c))
    if len(cnt) < 80:
        raise RuntimeError(f"次数表只有 {len(cnt)} 个计数")
    return {f"{i+1:02d}": cnt[i] for i in range(80)}


def analyze(period, heat, cnt):
    """合成冷门度：热度名次 + 次数名次，越大越"少人选"。"""
    cnt_rank = {n: r + 1 for r, (n, _) in enumerate(sorted(cnt.items(), key=lambda kv: kv[1]))}  # 1=次数最少
    cold_heat = sorted(heat, key=lambda n: -heat[n])[:COLD_N]      # 热度名次最靠后
    cold_cnt = sorted(cnt, key=lambda n: cnt[n])[:COLD_N]          # 次数最少
    score = {n: (heat[n] / 80) + ((80 - cnt_rank[n] + 1) / 80) for n in heat}
    combined = sorted(heat, key=lambda n: -score[n])
    return {
        "period": period,
        "cold_by_heat": cold_heat,
        "cold_by_count": cold_cnt,
        "both": sorted(set(cold_heat) & set(cold_cnt)),
        "combined_top": combined[:COLD_N],
        "heat_rank": heat,
        "counts": cnt,
    }


def main():
    no_save = "--no-save" in sys.argv
    heat_rows = parse_table(fetch(ZH_URL))
    cnt_rows = parse_table(fetch(CS_URL))
    heat = {r[0]: heat_rank(r) for r in heat_rows}
    cnt = {r[0]: count_map(r) for r in cnt_rows}
    period = max(heat, key=int)
    if period not in cnt:
        raise RuntimeError(f"次数表缺 {period} 期")
    res = analyze(period, heat[period], cnt[period])

    prev = None
    if SNAP.exists():
        try:
            prev = json.loads(SNAP.read_text(encoding="utf-8"))
        except Exception:
            prev = None

    print(f"期号 {period}  采集时间 {datetime.now():%Y-%m-%d %H:%M}")
    print(f"第一篇 热度最冷20: {' '.join(res['cold_by_heat'])}")
    print(f"第二篇 次数最少20: {' '.join(res['cold_by_count'])}")
    print(f"两篇交集({len(res['both'])}): {' '.join(res['both'])}")
    print(f"合成最冷20: {' '.join(res['combined_top'])}")

    changed = []
    if prev is None:
        changed.append("首次采集（无历史快照可比）")
    elif prev.get("period") == period:
        for key, label in (("cold_by_heat", "第一篇热度"), ("cold_by_count", "第二篇次数")):
            old, new = set(prev.get(key, [])), set(res[key])
            add, drop = sorted(new - old), sorted(old - new)
            if add or drop:
                changed.append(f"{label}变动: 新进 {add or '无'} / 掉出 {drop or '无'}")
    elif prev:
        changed.append(f"期号推进: {prev.get('period')} → {period}（旧快照为上一期）")
    if changed:
        print("变动:\n  " + "\n  ".join(changed))
    else:
        print("变动: 无（与上次快照一致）")

    if not no_save:
        SNAP.parent.mkdir(parents=True, exist_ok=True)
        SNAP.write_text(json.dumps({
            **res,
            "fetched_at": datetime.now().isoformat(timespec="seconds"),
            "prev_period": prev.get("period") if prev else None,
        }, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"快照已写: {SNAP}")
    return 0


if __name__ == "__main__":
    sys.exit(main())