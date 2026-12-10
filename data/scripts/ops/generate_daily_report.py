# -*- coding: utf-8 -*-
"""生成"今日全维度选号实验室"详细研报（Markdown）。

输入（全部为已审计产物，point-in-time）：
  storage/points/quality_<period>.json     组合打分
  storage/points/fusion_pick.json          融合选号
  storage/points/other_numbers.json        胆码/杀号/胆尾
  storage/points/tri_high_points.json      三高
  storage/points/other_numbers_backtest.json / fusion_backtest.json
  storage/points/pattern_research.json     2100+ 期形态研究
  storage/points/fusion_picks.csv          对账台账

输出：storage/reports/forecast_report_<period>.md
用法：python scripts/ops/generate_daily_report.py [--period 2026327] [--out x.md]
"""
from __future__ import annotations

import argparse
import datetime as _dt
import json
import re
import sys
from pathlib import Path

# 脚本位于 data/scripts/ops/ 下，parents[2] 即 data/（backend 工作根）
DATA = Path(__file__).resolve().parents[2]
POINTS = DATA / "storage" / "points"
REPORTS = DATA / "storage" / "reports"
HIST = DATA / "storage" / "raw" / "kl8_history_final.txt"


def load(name: str):
    p = POINTS / name
    if not p.is_file():
        return None
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except Exception:
        return None


def latest_draw() -> dict:
    if not HIST.is_file():
        return {}
    with HIST.open(encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            period = re.search(r"period:(\d+)", line)
            nums = re.search(r"numbers:([\d\-,\s]+)", line)
            date = re.search(r"date:([\d-]+)", line)
            if period:
                return {
                    "period": period.group(1),
                    "numbers": [int(x) for x in re.findall(r"\d+", nums.group(1))] if nums else [],
                    "date": date.group(1) if date else "",
                }
    return {}


def _c2(x):
    """号码统一两位显示：2→02，'2'→'02'，'02'保持。"""
    s = str(x).strip()
    return s.zfill(2) if s.isdigit() else s


def j(v):
    if v is None:
        return "—"
    if isinstance(v, (list, tuple)):
        return " ".join(_c2(x) for x in v) if v else "—"
    return _c2(v) if str(v).strip().isdigit() else str(v)


def fmt_groups(gs) -> str:
    return " ｜ ".join(" ".join(g) for g in (gs or [])) or "—"


def pct(x):
    if x is None:
        return "—"
    return f"{x*100:.2f}%" if abs(x) <= 1 else f"{x:.2f}"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--period", default=None)
    ap.add_argument("--out", default=None)
    args = ap.parse_args()

    last = latest_draw()
    period = args.period or (str(int(last["period"]) + 1) if last.get("period") else None)
    if not period:
        raise SystemExit("无法确定目标期（历史文件为空）")

    q = load(f"quality_{period}.json") or {}
    fusion = load("fusion_pick.json") or {}
    # 2026-12-10 修正：fusion_pick.json 是单一全局文件，不做期号门控就会把上一期的
    # 主推/次选/回避当成当期展示（用户照着买就错期，且标题写着本期看不出来）。
    if fusion.get("period") and str(fusion.get("period")) != str(period):
        print(f"[WARN] fusion_pick.json 期号 {fusion.get('period')} ≠ 目标期 {period}："
              f"融合主推/次选/回避置空，不沿用旧期号码", file=sys.stderr)
        fusion = {}
    other_all = load("other_numbers.json") or {}
    other = (other_all.get("periods") or {}).get(period) or {}
    if not other:
        # 2026-12-09 修复：other_numbers.json 是 325~327 时代的遗留快照（parse_other_numbers.py 硬编码期号），
        # 之后各期只写 other_numbers_history.json。缺当期必须回落到历史账，否则研报第六节整段显示"—"。
        hist = load("other_numbers_history.json") or {}
        other = (hist.get("records") or {}).get(period) or {}
    tri_all = load("tri_high_points.json") or {}
    tri = next((r for r in (tri_all.get("records") or []) if str(r.get("period")) == period), {})
    bt_other = load("other_numbers_backtest.json") or {}
    bt_fusion = load("fusion_backtest.json") or {}
    pat = load("pattern_research.json") or {}

    tiers = q.get("tiers") or {}
    ranked = q.get("ranked") or []
    hist = q.get("history") or {}
    picks = fusion.get("picks") or []
    bench = fusion.get("bench") or []
    avoid = fusion.get("avoid") or []
    detail = fusion.get("detail") or []
    # 2026-12-10：源数据硬缺（质量分档与融合选号都空）= 研报只剩"—"，
    # 不能再静默打 [OK]，这里显式降级并以 3 退出，供流水线 warn。
    _degraded = not ranked and not picks
    weights = fusion.get("weights") or {}
    summary = (other or {}).get("summary") or {}
    groups = {k: (other or {}).get(k) or summary.get(k) for k in (
        "dan_groups", "dan_groups_yiyuan", "dan_groups_sijing2", "dan_groups_sijing3")}
    kills = {k: (other or {}).get(k) for k in ("kill_groups", "kill_groups2")}
    tails = (other or {}).get("dan_tails") or summary.get("dan_tails")

    L = []
    A = L.append
    now = _dt.datetime.now().strftime("%Y-%m-%d %H:%M")
    A(f"# 快乐8 · 第 {period} 期全维度选号研报")
    A("")
    A(f"- 生成时间：{now}（北京时间）")
    A("- 格式契约：**v2**（2026-12-09 起固定 一~十三 节；校验 "
      "`python scripts/ops/report_contract.py --period <期> --strict`）")
    A(f"- 目标期：**{period}** ｜ 最新已开：{last.get('period', '—')}（{last.get('date', '—')}）"
      f" ｜ 最新开奖：{' '.join(f'{n:02d}' for n in last.get('numbers', []))}")
    A("- 口径：全部信号只用该期开奖前已知数据（point-in-time），不含任何事后信息")
    A("- 定位：**组合缩码/排序工具，不是提高命中率的因子**（见第 7 节回测：单独维度与随机 25% 无显著差异）")
    A("")

    # 摘要
    A("## 一、一屏摘要")
    A("")
    A(f"- 融合主推 20 码：**{j(picks)}**")
    A(f"- S 档（含点位且综合分 ≥3.0，满分 4.5）：**{j(tiers.get('S'))}**")
    A(f"- 次选 10（bench）：{j(bench)}")
    A(f"- 回避 10（avoid）：{j(avoid)}")
    A(f"- 三高数量：重 {len(tri.get('repeat_high') or [])} · 左 {len(tri.get('edge_high_left') or [])}"
      f" · 右 {len(tri.get('edge_high_right') or [])} · 冷 {len(tri.get('cold_high') or [])}")
    pf = ((bt_fusion.get("sets") or {}).get("pointset") or {}).get("variants", {})
    A(f"- 融合回测（有源表点位期，n={((bt_fusion.get('sets') or {}).get('pointset') or {}).get('n', '—')}）："
      f"融合均命中 {pf.get('fusion', {}).get('mean', '—')} ｜ 源表点位 {pf.get('source_points', {}).get('mean', '—')}"
      f" ｜ 5 球随机期望 5.00")
    A(f"- 形态结论：{pat.get('range', {}).get('n', '2100+')} 期检验，单维度全部贴合独立同分布；"
      "缩码优势仅 +2~4 个号，整池 25+ 码时不可检")
    A("")

    # 方法
    A("## 二、数据与方法")
    A("")
    A("- 输入：点位图 20 码、上期/上上期开奖（派生重码/边码/马步/连码/隔期形态）、"
      "三高（重/左/右/冷）、源表胆组/杀号/胆尾、融合特征。")
    A("- 组合打分：点位 1 分 · 重码 1 分 · 马步 1 分 · 边码 1 分 · 连码 0.5 分（满分 4.5）；"
      "分档仅对含点位的码：S 档 = 综合分 ≥3.0，A 档 = 2.0~2.5，B 档 = <2.0。")
    A("- 融合选号：点位/三高/20码/胆组/胆尾/重码/边码/马步/隔期/遗漏/杀号加权打分取前 20。"
      f"权重 `{json.dumps(weights, ensure_ascii=False)}`。")
    A("")

    # 逐码打分
    A(f"## 三、组合打分全表（80 码，按分排序）")
    A("")
    A("| 号码 | 得分 | 命中维度 |")
    A("|---|---|---|")
    for r in ranked:
        A(f"| {r.get('num')} | {r.get('score')} | {' + '.join(r.get('cats') or [])} |")
    A("")
    A("分档：")
    for t in ("S", "A", "B"):
        A(f"- **{t} 档**（{len(tiers.get(t) or [])} 码）：{j(tiers.get(t))}")
    A("")

    # 融合选号
    A("## 四、融合选号（20 主推 + 10 次选 + 10 回避）")
    A("")
    A(f"- 主推：**{j(picks)}**")
    A(f"- 次选：{j(bench)}")
    A(f"- 回避：{j(avoid)}")
    A("")
    A("逐码理由（分值与信号）：")
    A("")
    A("| 号码 | 得分 | 信号 |")
    A("|---|---|---|")
    for d in detail:
        why = " ".join(f"{k}={v}" for k, v in (d.get("why") or {}).items())
        A(f"| {d.get('num')} | {d.get('score')} | {why} |")
    A("")

    # 形态
    A("## 五、形态维度（上期/上上期派生）")
    A("")
    draw = last.get("numbers", [])
    A(f"- 最新开奖：{j([f'{n:02d}' for n in draw])}")
    A(f"- 下期重码候选（= 本期 20 码）：{j([f'{n:02d}' for n in draw])}")
    A("- 边码/马步/连码候选见组合打分全表「命中维度」列；隔一重/隔一边同理。")
    _tri_sort = lambda xs: sorted((xs or []), key=lambda x: int(str(x)))
    A(f"- 三高：重 {j(_tri_sort(tri.get('repeat_high')))} ｜ 左 {j(_tri_sort(tri.get('edge_high_left')))}"
      f" ｜ 右 {j(_tri_sort(tri.get('edge_high_right')))} ｜ 冷 {j(_tri_sort(tri.get('cold_high')))}")
    A("")

    # 胆码杀号
    A("## 六、源表胆码/杀号/胆尾")
    A("")
    A(f"- 20 码胆：{j((other or {}).get('dan_codes_20') or summary.get('dan_codes_20'))}")
    A(f"- 胆尾：**{j(tails)}**" + ("（源表未提供，缺失）" if not tails else ""))
    for k, cn in (("dan_groups", "胆组"), ("dan_groups_yiyuan", "一胆拖二"),
                  ("dan_groups_sijing2", "思静2式"), ("dan_groups_sijing3", "思静3式")):
        A(f"- {cn}：{fmt_groups(groups.get(k))}")
    A(f"- 杀号：{fmt_groups(kills.get('kill_groups'))}")
    A(f"- 杀号2：{fmt_groups(kills.get('kill_groups2'))}")
    A("")

    # 回测
    A("## 七、回测可信度（诚实账本）")
    A("")
    A(f"- 样本：{bt_other.get('first', '—')}–{bt_other.get('last', '—')}，共 {bt_other.get('periods', '—')} 期")
    A("")
    A("| 信号 | 实测 | 随机基线 | 说明 |")
    A("|---|---|---|---|")
    spec = {
        "kill": ("hit_rate", "random_hit_rate", "杀号命中率"),
        "kill_group2": ("all_miss_rate", "expected_all_miss", "双杀组全灭率"),
        "dan": ("group_hit_rate", "random_group_hit", "胆组命中率（每组平均{z2}码）"),
        "yiyuan": ("group_hit_rate", "random_group_hit", "一元组命中率"),
        "sijing2": ("group_hit_rate", "random_group_hit", "四镜2命中率"),
        "sijing3": ("group_hit_rate", "random_group_hit", "四镜3命中率"),
        "dan_tails": ("mean_hit", "random_total", "胆尾命中合计/期"),
        "codes20": ("mean_hit", "random_mean", "20码命中数/期"),
    }
    for k, m in (bt_other.get("metrics") or {}).items():
        ok, ek, note = spec.get(k, ("hit_rate", "random_hit_rate", ""))
        val = m.get(ok)
        base = m.get(ek)
        if val is not None and ok.endswith("rate"):
            vfmt, bfmt = pct(val), pct(base)
        else:
            vfmt, bfmt = (f"{val:.3f}" if isinstance(val, (int, float)) else "—"), (f"{base:.3f}" if isinstance(base, (int, float)) else "—")
        note = note.replace("{z}", str(m.get("z", "—"))).replace("{z2}", str(m.get("avg_size", "—")))
        if m.get("z") is not None and "{z}" not in note:
            note = (note + f"｜z={m['z']}") if note else f"z={m['z']}"
        A(f"| {k} | {vfmt} | {bfmt} | {note} |")
    A("")
    sets = bt_fusion.get("sets") or {}
    for name, cn in (("pointset", "有源表点位"), ("alldim", "全维度可用")):
        s = sets.get(name) or {}
        v = s.get("variants") or {}
        if v:
            A(f"- 融合 {cn}（{s.get('first', '—')}–{s.get('last', '—')}，n={s.get('n', '—')}）："
              f"融合均 {v.get('fusion', {}).get('mean', '—')}（z={v.get('fusion', {}).get('z_vs_5', '—')}，"
              f"≥6 占比 {v.get('fusion', {}).get('ge6', '—')}）｜ 源表点位均 "
              f"{v.get('source_points', {}).get('mean', '—')}（z={v.get('source_points', {}).get('z_vs_5', '—')}）"
              f"｜ 去杀号融合均 {v.get('fusion_nokill', {}).get('mean', '—')}")
    A("")
    A("**结论**：杀号、胆组、20 码、胆尾、融合选号全部与随机 25% 无显著差异（|z|<2）；"
      "融合权重只在训练窗内有效，验证窗优势消失。这些模块的价值是**缩码与解释**，不是提高命中率。")
    A("")

    # 形态研究
    A("## 八、2100+ 期形态研究结论")
    A("")
    rng = pat.get("range") or {}
    A(f"- 样本：{rng.get('first', '—')}–{rng.get('last', '—')}，{rng.get('n', '—')} 期 / {rng.get('draws', '—')} 期历史")
    desc = pat.get("A_descriptive") or {}
    A("")
    A("| 维度 | 实测均值 | 零模型均值 | 方差比 | z |")
    A("|---|---|---|---|---|")
    for k, v in desc.items():
        A(f"| {k} | {v.get('obs_mean', '—')} | {v.get('null_mean', '—')} | "
          f"{v.get('var_ratio', '—')} | {v.get('z', '—')} |")
    A("")
    c = pat.get("C_strategy") or {}
    A("- 组合缩码回测（池均值 vs 命中期望，lift=实测/期望）：")
    for k, v in c.items():
        A(f"  - {k}：池均 {v.get('pool_mean', '—')} 码 → 均命中 {v.get('mean_hits', '—')}"
          f"（期望 {v.get('expected_hits', '—')}，lift {v.get('lift', '—')}，t={v.get('t_stat', '—')}）")
    e = pat.get("E_points_coupling") or {}
    A(f"- 点位耦合：{e.get('n_periods', '—')} 期，命中均值 {e.get('hits_mean', '—')}（随机 5），"
      f"z={e.get('hits_z_vs_5', '—')}，自相关 {e.get('autocorr_lag1', '—')}，"
      f"与马步池重叠 {e.get('horse_pool_overlap_mean', '—')}（期望 {e.get('horse_pool_overlap_expected', '—')}）")
    A("- 结论：短程形态（重码/边码/连码分布）与独立同分布零模型逐项吻合；"
      "「连码高→下期边码低」是定义性假象（partial r≈-0.007）；号码频率卡方不显著。")
    A("")

    # 风险
    A("## 九、风险与使用建议")
    A("")
    A("- 以上所有数字不构成中奖保证；快乐8 单球命中率固定 25%，任何缩码只是改变投注覆盖，不改变期望。")
    A("- S 档/融合码适合「预算有限，选 2~6 码做胆拖」，A 档适合组合覆盖；回避码仅表示模型低分，不是杀号保证。")
    A("- 胆尾缺失时融合的 tail 特征按 0 处理；三高缺失时按空集处理（不参与打分）。")
    A("- 台账（fusion_picks.csv）逐期记录融合码与命中，可用于长期审计权重是否漂移。")
    A("")

    # 台账
    A("## 十、融合选号对账台账（近 10 期）")
    A("")
    import csv
    led = POINTS / "fusion_picks.csv"
    if led.is_file():
        with led.open(encoding="utf-8-sig", newline="") as f:
            rows = list(csv.DictReader(f))[-10:]
        A("| 期号 | 融合 20 码 | 命中 | 源表命中 |")
        A("|---|---|---|---|")
        for r in rows:
            A(f"| {r.get('period')} | {r.get('picks', '')} | {r.get('hits') or '—'} | {r.get('source_hits') or '—'} |")
    else:
        A("（台账未生成）")
    A("")

    # 十一、多维明细（点位/重码/边码/马步/连码/隔期/三高/胆组/杀号/胆尾/融合/分档）
    # 与全系统研报、multidim_<period>.json 共用 scripts/ops/multidim_report.py 一套口径；
    # 缺源数据时逐项降级为「—」，绝不影响其它章节。
    A("---")
    A("")
    try:
        import sys as _sys
        _here = str(Path(__file__).resolve().parent)
        if _here not in _sys.path:
            _sys.path.insert(0, _here)
        import multidim_report as _md
        for _ln in _md.build(period):
            A(_ln)
        A("")
    except Exception as e:
        A(f"> ⚠️ 多维明细渲染失败（不影响其它章节）：{e}")
        A("")

    # 十二、【点位+遗漏】终极推荐明细
    # 2026-12-09：此前这两个字只在全系统研报里按"前 40 行"硬截断，只到基础统计表，
    # 六、终极推荐清单（五码核心/两码备防/浓缩）被砍掉 → 用户反馈"预测详细数据又没了"。
    # 现在与全系统研报共用 report_contract.point_omission_digest()，一份文案两处一致。
    A("---")
    A("")
    try:
        import sys as _sys2
        _here2 = str(Path(__file__).resolve().parent)
        if _here2 not in _sys2.path:
            _sys2.path.insert(0, _here2)
        import report_contract as _rc
        for _ln in _rc.point_omission_digest(period):
            A(_ln)
    except Exception as e:
        A(f"> ⚠️ 点位+遗漏摘要渲染失败（不影响其它章节）：{e}")
        A("")

    # 十三、5期点位周期遗留追踪（point_cycle5）
    # 2026-12-09：这一块原先只进"全模块预测明细"第 17 节，两份研报里都没有 →
    # 用户反馈"5期点位遗漏的预测详细数据又没了"。现在三处共用 point_cycle5_report。
    A("---")
    A("")
    A("## 十三、5期点位周期遗留追踪（point_cycle5）")
    A("")
    try:
        import sys as _sys3
        _here3 = str(Path(__file__).resolve().parent)
        if _here3 not in _sys3.path:
            _sys3.path.insert(0, _here3)
        import point_cycle5_report as _pc5
        for _ln in _pc5.build(period):
            A(_ln)
    except Exception as e:
        A(f"> ⚠️ 5期点位周期遗留渲染失败（不影响其它章节）：{e}")
        A("")
    text = "\n".join(L)
    REPORTS.mkdir(parents=True, exist_ok=True)
    out = Path(args.out) if args.out else REPORTS / f"forecast_report_{period}.md"
    out.write_text(text, encoding="utf-8")
    print(f"[OK] 研报已生成: {out}  ({len(text)} 字)")
    if _degraded:
        print(f"[DEGRADED] 目标期 {period} 源数据硬缺（quality ranked 与融合 picks 都为空）："
              f"研报仅含降级说明", file=sys.stderr)
        raise SystemExit(3)
    return out


if __name__ == "__main__":
    main()