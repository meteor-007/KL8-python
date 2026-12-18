# -*- coding: utf-8 -*-
"""研报格式契约（Report Contract）：锁定"每天输出的格式必须一样"。

背景
----
2026-12-09 用户反馈：「为啥每天输出的格式都不一样，另外5期点位遗漏的预测详细数据又没了」。
根因不是某天算错，而是**交付物没有契约**：

  * 两份研报（forecast / master）的章节由生成器各自硬编码，加一节就只在一边加；
  * master 汇总模块用 `read_text(path, n)` 硬截断行数，点位+遗漏只留前 40 行，
    「六、终极推荐清单」（五码核心/两码备防/浓缩）被截掉 → 用户以为"详细数据没了"；
  * point_cycle5（5期点位周期遗留）只写进全模块预测明细，两份研报都没有。

本模块做三件事
--------------
1. `REQUIRED`：定义两份研报的**必需章节与顺序**（唯一事实来源）；
2. `point_omission_digest()`：把点位+遗漏的关键节抽出来，master/forecast 共用，
   不再按行号截断；
3. `validate_text()` / `validate_period()`：校验章节齐不齐、顺序对不对、有没有重复，
   给流水线 4-B 收口用（缺节显式告警，不静默降级）。

用法
----
    python scripts/ops/report_contract.py --period 2026329            # 只报告
    python scripts/ops/report_contract.py --period 2026329 --strict   # 不通过则退出码 1
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
from pathlib import Path

DATA = Path(__file__).resolve().parents[2]
REPORTS = DATA / "storage" / "reports"
OUTPUTS = DATA / "storage" / "outputs"
CACHE = DATA / "storage" / "cache"

# ---------------------------------------------------------------- 契约定义
# key = 产物类型；value = (人工名, [(章节前缀, [该节必须出现的关键词...])...])
REQUIRED: dict[str, tuple[str, list[tuple[str, tuple[str, ...]]]]] = {
    "forecast": (
        "预测研报",
        [
            ("一、一屏摘要", ("融合主推",)),
            ("二、数据与方法", ("组合打分",)),
            ("三、组合打分全表", ()),
            ("四、融合选号", ()),
            ("五、形态维度", ()),
            ("六、源表胆码/杀号/胆尾", ()),
            ("七、回测可信度", ()),
            ("八、2100+ 期形态研究结论", ()),
            ("九、风险与使用建议", ()),
            ("十、融合选号对账台账", ()),
            ("十一、多维明细", ("点位", "分档")),
            ("十二、【点位+遗漏】终极推荐明细", ("五码核心", "两码备防")),
            ("十三、5期点位周期遗留追踪", ()),
        ],
    ),
    "master": (
        "全系统研报",
        [
            ("〇、全系统产物索引", ("全模块预测明细",)),
            ("一、全维度选号实验室", ()),
            ("二、各子系统今日结论", ("点位+遗漏", "数据完整性核对")),
            ("三、使用与风险声明", ()),
        ],
    ),
}

# 5期点位周期遗留只允许出现一次内容块（避免又变成"两处各算一遍"）
# 不允许出现的"数据被砍掉"痕迹
FORBIDDEN: dict[str, list[tuple[str, str]]] = {
    # 2026-12-10 修正：point_omission_digest 实际写的是 ASCII 三点 "（已截断"，
    # 原先只拦 U+2026 版 "…（截断" → 第十二节被截断时契约照样通过（假绿灯）。
    "forecast": [
        ("…（截断", "预测研报不得按字符/行截断数据"),
        ("（已截断", "预测研报不得按字符/行截断数据"),
        ("截断，全文见", "预测研报不得按字符/行截断数据"),
    ],
    "master": [
        ("…（截断", "全系统研报不得截断数据"),
        ("（已截断", "全系统研报不得截断数据"),
    ],
}

# 2026-12-18 修复：e080a0c 起内容块标题改成「点位周期遗留追踪（7期=标准档）与滚动验证」，
# 旧死字符串「5期点位周期遗留追踪与滚动验证」再也匹配不上，契约从 2026337 起天天假红
# （研报里数据其实齐全）。改成结构匹配：同一行内「点位周期遗留追踪 … 与滚动验证」，
# 5期/7期口径变化都能认出来，仍然只认 1 个内容块、多余的照样报重复。
CYCLE5_PAT = re.compile(r"点位周期遗留追踪[^\n]{0,40}与滚动验证")
CYCLE5_MARK = "5期/7期点位周期遗留追踪…与滚动验证"


def _read(path: Path) -> str:
    if not path.is_file():
        return ""
    try:
        return path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return ""


def split_sections(text: str, level: int = 2) -> list[tuple[str, str]]:
    """按第 level 级标题切分，返回 [(标题行, 正文)]，保持顺序。"""
    marks = "#" * level + " "
    out: list[tuple[str, str]] = []
    cur: str | None = None
    buf: list[str] = []
    for line in text.splitlines():
        if line.startswith(marks):
            if cur is not None:
                out.append((cur, "\n".join(buf)))
            cur = line.strip()
            buf = []
        elif cur is not None:
            buf.append(line)
    if cur is not None:
        out.append((cur, "\n".join(buf)))
    return out


def _shift_headings(lines: list[str], up: int = 1) -> list[str]:
    """把 ###/## 标题整体降级（嵌入到更高级章节里时用），代码块内不动。"""
    out: list[str] = []
    in_code = False
    for line in lines:
        if line.lstrip().startswith("```"):
            in_code = not in_code
            out.append(line)
            continue
        if not in_code and line.startswith("#"):
            out.append("#" * up + line)
        else:
            out.append(line)
    return out


def extract_sections(text: str, prefixes: list[str], level: int = 2) -> list[str]:
    """按标题前缀抽取若干节（含标题行），保持原文顺序。"""
    picked: list[str] = []
    for head, body in split_sections(text, level):
        title = head[len("#" * level) + 1:]
        if any(title.startswith(p) for p in prefixes):
            picked.append(head)
            picked.extend(body.splitlines())
            picked.append("")
    return picked


# ------------------------------------------------------- 点位+遗漏 摘要（共用）
PO_DIGEST_SECTIONS = ["二、本期最值得关注的 Top 5", "六、终极推荐清单"]
# 2026-12-10：400 → 1200。用户红线是"数据都要有"，400 行在点位清单变长时仍会截尾；
# 真触发截断时上面的 FORBIDDEN 会判契约不合格（宁可显式失败，也不许静默少数据）。
PO_MAX_LINES = 1200


def point_omission_digest(
    period: str,
    heading: str | None = "## 十二、【点位+遗漏】终极推荐明细（降级状态，仅供参考）",
    shift: int = 1,
) -> list[str]:
    """点位+遗漏的"决策相关"部分：Top5 + 五码核心/两码备防/浓缩。

    不再用 read_text(..., 40) 那种按行硬截断 —— 那会把第 6 节整段砍掉。
    heading=None 时不输出标题行；shift 控制内嵌标题降级层数。
    """
    path = OUTPUTS / "reports" / f"point_omission_report_{period}.md"
    head = [heading, ""] if heading else []
    text = _read(path)
    if not text:
        return head + [f"*(点位+遗漏报告未生成：`{path.relative_to(DATA).as_posix()}`)*", ""]

    picked = extract_sections(text, PO_DIGEST_SECTIONS, level=2)
    if not picked:
        return head + ["*(点位+遗漏报告本章节结构异常，未抽到 Top5/终极推荐)*", ""]

    lines = list(head)
    if len(picked) > PO_MAX_LINES:
        lines.extend(_shift_headings(picked[:PO_MAX_LINES], up=shift))
        lines.append(f"...（已截断，全文见 `{path.relative_to(DATA).as_posix()}`）")
    else:
        lines.extend(_shift_headings(picked, up=shift))
    lines.append("")
    lines.append(
        f"> 风险预警、外样本回测、决策树全文见 `{path.relative_to(DATA).as_posix()}`"
        "（本摘要只保留可下注口径）。"
    )
    lines.append("")
    return lines


def point_omission_brief(
    period: str,
    heading: str | None = "##### 点位+遗漏（摘要 · 降级观察级）",
    shift: int = 1,
) -> list[str]:
    """点位+遗漏的"一句话结论"版，供全系统研报 §二（各子系统摘要）使用。

    §一 已内嵌预测研报全文，里面有 **十二、【点位+遗漏】终极推荐明细** 的完整
    Top5 依据与五码核心/两码备防表；§二 若再整段复制一遍就是同一份内容在同一个
    文件里出现两次（用户观感＝"格式乱"）。所以这里只留：Top5 号码顺序 +
    五码核心/两码备防浓缩 + 指路一句。
    """
    path = OUTPUTS / "reports" / f"point_omission_report_{period}.md"
    out = [heading, ""] if heading else []
    text = _read(path)
    if not text:
        out.append(f"*(点位+遗漏报告未生成：`{path.relative_to(DATA).as_posix()}`)*")
        out.append("")
        return out

    top5: list[str] = []
    condensed: list[str] = []
    for line in text.splitlines():
        s = line.strip()
        m = re.match(r"^#{2,6}\s+(\d{1,2})\s*·\s*综合分\s*([\d.]+)", s)
        if m and len(top5) < 5:
            top5.append(f"{int(m.group(1)):02d}({m.group(2)})")
            continue
        if s.startswith("- **五码核心**") or s.startswith("- **两码备防**"):
            condensed.append(f"- {s[2:]}")
    if top5:
        out.append("Top5（综合分降序）：" + " ".join(top5))
    out.extend(condensed)
    out.append("")
    out.append(
        "> 完整 Top5 依据（热度/遗漏/定位）、场域与对抗门控见 §一 内嵌研报"
        "**十二、【点位+遗漏】终极推荐明细**；本子系统处于降级观察级，不参与下注加权。"
    )
    out.append("")
    return out


# ------------------------------------------------------------------ 校验
def validate_text(key: str, text: str, period: str | None = None) -> list[str]:
    label, spec = REQUIRED[key]
    issues: list[str] = []
    if not text.strip():
        return [f"{label} 为空"]

    secs = split_sections(text, level=2)
    titles = [h[3:] for h, _ in secs]

    pos = -1
    for prefix, keywords in spec:
        hits = [i for i, t in enumerate(titles) if t.startswith(prefix)]
        if not hits:
            issues.append(f"{label} 缺章节「{prefix}」")
            continue
        if len(hits) > 1:
            issues.append(f"{label} 章节「{prefix}」重复 {len(hits)} 次")
        idx = hits[0]
        if idx <= pos:
            issues.append(f"{label} 章节「{prefix}」顺序错乱（应在上一必需章节之后）")
        pos = max(pos, idx)
        if keywords:
            body = secs[idx][1]
            for kw in keywords:
                if kw not in body:
                    issues.append(f"{label}「{prefix}」缺关键内容「{kw}」")

    # 5期/7期点位周期遗留：必须出现，且只出现一次内容块
    c5 = len(CYCLE5_PAT.findall(text))
    if c5 == 0:
        issues.append(f"{label} 缺「{CYCLE5_MARK}」内容块（point_cycle5 详细数据）")
    elif c5 > 1:
        issues.append(f"{label}「{CYCLE5_MARK}」出现 {c5} 次（应只出现 1 次）")

    # 多维明细不允许重复嵌入（2026-12-09 实测 master 里出现了两次）
    md = text.count("、多维明细（")
    if md != 1:
        issues.append(f"{label}「多维明细」出现 {md} 次（应恰好 1 次：forecast 自带，master 不得再追加）")

    # 用户要求"数据都要有，不要缺失"：正文不得出现被砍断的痕迹
    for bad, why in FORBIDDEN.get(key, []):
        if bad in text:
            issues.append(f"{label} 出现截断痕迹「{bad}」：{why}")

    if period and period not in text:
        issues.append(f"{label} 正文未出现目标期 {period}")
    return issues


def validate_period(period: str) -> dict:
    files = {
        "forecast": REPORTS / f"forecast_report_{period}.md",
        "master": REPORTS / f"daily_master_report_{period}.md",
    }
    result: dict = {"period": period, "ok": True, "issues": [], "files": {}}
    for key, path in files.items():
        text = _read(path)
        issues = validate_text(key, text, period) if text else [f"{REQUIRED[key][0]} 未生成: {path.name}"]
        result["files"][key] = {
            "path": path.relative_to(DATA).as_posix(),
            "chars": len(text),
            "sections": [h[3:] for h, _ in split_sections(text, level=2)],
            "issues": issues,
        }
        result["issues"].extend(issues)
    result["ok"] = not result["issues"]
    return result


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--period", required=True)
    ap.add_argument("--strict", action="store_true", help="不通过则退出码 1")
    ap.add_argument("--out", default=None)
    args = ap.parse_args()

    result = validate_period(str(args.period))
    out = Path(args.out) if args.out else CACHE / f"report_contract_{args.period}.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(result, ensure_ascii=False, indent=1), encoding="utf-8")

    if result["ok"]:
        print(f"[OK] 研报格式契约通过：{args.period}（forecast {result['files']['forecast']['chars']} 字 / "
              f"master {result['files']['master']['chars']} 字）")
        return 0
    print(f"[CONTRACT-FAIL] 研报格式契约不通过：{args.period}", file=sys.stderr)
    for it in result["issues"]:
        print(f"  - {it}", file=sys.stderr)
    print(f"  明细: {out}", file=sys.stderr)
    return 1 if args.strict else 0


if __name__ == "__main__":
    raise SystemExit(main())
