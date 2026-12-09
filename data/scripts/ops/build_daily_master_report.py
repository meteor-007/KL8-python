# -*- coding: utf-8 -*-
"""生成"今日全系统研报"：把全维度选号研报 + 各模块今日结论汇总成一份主报告。

用法：
    python scripts/ops/build_daily_master_report.py [--period 2026327]

输出：
    storage/reports/daily_master_report_<period>.md
"""
from __future__ import annotations

import argparse
import datetime as dt
import glob
import json
import os
import sys

DATA_DIR = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


def p(*parts: str) -> str:
    return os.path.join(DATA_DIR, *parts)


def read_text(path: str, n: int | None = None) -> str:
    if not os.path.exists(path):
        return ""
    with open(path, encoding="utf-8", errors="replace") as fh:
        lines = fh.read().splitlines()
    if n is not None:
        lines = lines[:n]
    return "\n".join(lines).strip()


def _demote_md_headings(text: str, up: int = 1) -> str:
    """把 markdown 标题整体降一级（## → ###），代码块内不动。

    2026-12-09：预测研报整篇内嵌进本报告第一节时，它自带的「## 一、一屏摘要」
    「## 二、数据与方法」…会和本报告的「## 二、各子系统今日结论」撞号 ——
    同一份文件里出现两套 ## 编号，观感就是"格式乱"。内嵌时统一降级，主报告只保留
    一条 ## 主脊（〇/一/二/三），研报各节降为 ###。
    """
    out: list[str] = []
    in_code = False
    for line in text.splitlines():
        if line.lstrip().startswith("```"):
            in_code = not in_code
            out.append(line)
            continue
        if not in_code and line.startswith("#"):
            out.append("#" * up + line)
        else:
            out.append(line)
    return "\n".join(out)


def latest_period() -> str | None:
    hist = p("storage", "raw", "kl8_history_final.txt")
    if os.path.exists(hist):
        with open(hist, encoding="utf-8", errors="replace") as fh:
            for line in fh:
                for tok in line.split(","):
                    if tok.startswith("period:"):
                        return tok.split(":", 1)[1].strip()
    return None


def digest_json(path: str, max_chars: int = 700) -> str:
    if not os.path.exists(path):
        return ""
    try:
        obj = json.load(open(path, encoding="utf-8"))
    except Exception as exc:  # noqa: BLE001
        return f"(JSON 解析失败: {exc})"
    text = json.dumps(obj, ensure_ascii=False, indent=1)
    return text[:max_chars] + ("\n…（截断，见原文件）" if len(text) > max_chars else "")


def build(period: str) -> str:
    latest = latest_period() or "—"
    forecast = p("storage", "reports", f"forecast_report_{period}.md")
    out: list[str] = []
    A = out.append

    A(f"# 快乐8 · 第 {period} 期全系统研报（全流程产物汇总）")
    A("")
    A(f"- 生成时间：{dt.datetime.now().strftime('%Y-%m-%d %H:%M')}（北京时间）")
    A("- 格式契约：**v2**（2026-12-09 起固定 〇/一/二/三 主脊 + 研报内嵌降级为 ###；"
      "校验 `python scripts/ops/report_contract.py --period <期> --strict`）")
    A(f"- 目标期：**{period}** ｜ 最新已开：{latest}")
    A("- 口径：所有信号只用该期开奖前已知数据（point-in-time），不含事后信息")
    A("- 说明：本文件由 `scripts/ops/build_daily_master_report.py` 汇总各模块当日产物；"
      "第二部分为全维度选号实验室研报全文，第三部分为各子系统结论摘要（原文可点路径查看）。")
    A("")

    A("## 〇、全系统产物索引")
    A("")
    A("| 子系统 | 产物文件 |")
    A("|---|---|")
    idx = [
        ("全维度选号实验室", f"storage/reports/forecast_report_{period}.md"),
        ("统一决策主脑", f"storage/outputs/unified_brain/unified_decision_report_{period}.md"),
        ("三维交集共识", f"storage/outputs/reports/consensus_straddle_report_{period}.md"),
        ("一胆拖三盾", f"storage/outputs/reports/spear_shield_report_{period}.md"),
        ("深层关联", f"storage/outputs/deep_association/深层关联分析_{period}.md"),
        ("16 窗频次", f"storage/outputs/reports/sixteen_analysis_report_{period}.md"),
        ("点位+遗漏", f"storage/outputs/reports/point_omission_report_{period}.md"),
        ("全模块预测明细（50 模块逐条）", f"storage/reports/全模块预测明细_{period}.md"),
        ("顺口溜", f"storage/outputs/jingle/顺口溜预测_{period}.txt"),
        ("定金选2", f"storage/outputs/gold_pick2/定金选2预测_{period}.txt"),
        ("30 球", f"storage/outputs/thirty_ball/thirty_ball_{period}.json"),
        ("点路压缩", f"storage/outputs/point_road_compressor/point_road_compressed_{period}.json"),
        ("跟单排序", f"storage/outputs/follow_rank/follow_rank_{period}.json"),
        ("汇总复盘", f"storage/outputs/aggregation/汇总复盘_{period}.txt"),
    ]
    for name, rel in idx:
        mark = "✅" if os.path.exists(p(rel)) else "—"
        A(f"| {name} | {mark} `{rel}` |")
    A("")

    A("---")
    A("")
    A(f"## 一、全维度选号实验室（研报全文）")
    A("")
    body_raw = read_text(forecast)
    body = _demote_md_headings(body_raw, 2) if body_raw else ""
    A(body if body else "*(研报未生成)*")
    A("")

    A("---")
    A("")
    A("## 二、各子系统今日结论（摘要）")
    A("")

    modules = [
        ("统一决策主脑（金胆/选2/3码）",
         f"storage/outputs/unified_brain/unified_decision_report_{period}.md", 24),
        ("三维交集共识（至尊金胆/5码/选2）",
         f"storage/outputs/reports/consensus_straddle_report_{period}.md", 26),
        ("一胆拖三盾（攻矛×守盾组合拳）",
         f"storage/outputs/reports/spear_shield_report_{period}.md", 26),
        ("深层关联（最优3码/共识金胆）",
         f"storage/outputs/deep_association/深层关联分析_{period}.md", 20),
        ("16 窗频次跃迁（五大梯队）",
         f"storage/outputs/reports/sixteen_analysis_report_{period}.md", 46),
        ("点位+遗漏（降级状态，仅供参考）",
         f"storage/outputs/reports/point_omission_report_{period}.md", 40),
        ("顺口溜预测", f"storage/outputs/jingle/顺口溜预测_{period}.txt", 20),
        ("定金选2", f"storage/outputs/gold_pick2/定金选2预测_{period}.txt", 20),
        ("汇总复盘（上期命中复盘）",
         f"storage/outputs/aggregation/汇总复盘_{period}.txt", 30),
    ]
    _po_digest: list[str] | None = None
    for title, rel, nl in modules:
        A(f"### {title}")
        A("")
        if "point_omission_report" in rel:
            # 2026-12-09：原实现 read_text(path, 40) 只留前 40 行，止于「基础统计表」，
            # 把「六、终极推荐清单」（五码核心 44 48 10 30 43 / 两码备防 41 69 / 浓缩）
            # 整段截掉 → 用户反馈"预测详细数据又没了"。
            # 现改为与预测研报共用 report_contract 摘要，只留决策相关口径，不再按行截断。
            if _po_digest is None:
                try:
                    import sys as _sys_po
                    _here_po = os.path.dirname(os.path.abspath(__file__))
                    if _here_po not in _sys_po.path:
                        _sys_po.path.insert(0, _here_po)
                    import report_contract as _rc
                    _po_digest = _rc.point_omission_digest(period, heading=None, shift=2)
                except Exception as exc:  # noqa: BLE001
                    _po_digest = [f"> ⚠️ 点位+遗漏摘要渲染失败：{exc}", ""]
            A("\n".join(_po_digest).strip() or "*(该模块本期无产物)*")
            A("")
            continue
        text = read_text(p(rel), nl)
        A(_demote_md_headings(text, 2) if text else "*(该模块本期无产物)*")
        A("")

    A("### 30 球 / 点路压缩 / 跟单排序（JSON 摘要）")
    A("")
    for title, rel in [
        ("30 球", f"storage/outputs/thirty_ball/thirty_ball_{period}.json"),
        ("点路压缩", f"storage/outputs/point_road_compressor/point_road_compressed_{period}.json"),
        ("跟单排序", f"storage/outputs/follow_rank/follow_rank_{period}.json"),
    ]:
        A(f"#### {title}")
        A("")
        A("```json")
        A(digest_json(p(rel)))
        A("```")
        A("")

    A("---")
    A("")
    # 多维明细：点位/重码/边码/马步/连码/隔期/三高/胆组/杀号/胆尾/融合主推/分档。
    # 之前这层只在对话里手工给，研报里缺 → 用户看不到维度依据。统一由
    # scripts/ops/multidim_report.py 生成，缺源数据时分项降级为「—」，不中断研报。
    # 2026-12-09：预测研报已内嵌「## 十一、多维明细」，master 原实现又追加一遍，
    # 造成同一天同一节出现两次（用户观感"格式乱"）→ 已内嵌则跳过。
    if "## 十一、多维明细" in body_raw:
        pass
    else:
        try:
            try:
                import multidim_report as _md
            except ImportError:
                from scripts.ops import multidim_report as _md
            for _ln in _md.build(period):
                A(_ln)
            A("")
        except Exception as e:
            A(f"> ⚠️ 多维明细渲染失败（不影响其它章节）：{e}")
            A("")

    A("---")
    A("")
    A("## 三、使用与风险声明")
    A("")
    A("- 上述各模块均为**缩码/排序/解释**工具，回测显示其命中率与随机基线无显著差异（详见实验室研报第七节）。")
    A("- 任何组合都不构成收益承诺；请按自身纪律控制仓位。")
    A("")

    return "\n".join(out) + "\n"


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--period", default=None)
    args = ap.parse_args()
    period = args.period or latest_period()
    if not period:
        print("[ERR] 无法确定目标期", file=sys.stderr)
        return 2
    period = str(period)
    text = build(period)
    out = p("storage", "reports", f"daily_master_report_{period}.md")
    with open(out, "w", encoding="utf-8") as fh:
        fh.write(text)
    print(f"[OK] 全系统研报已生成: {out} ({len(text)} 字)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())