# -*- coding: utf-8 -*-
"""研报格式契约回归测试（2026-12-09 用户反馈：「每天输出的格式都不一样 /
5期点位遗漏的预测详细数据又没了」）。

测的是"结构"而不是"数字"：
  * 章节切分与顺序校验能不能真的抓到缺节/乱序/重复；
  * 点位+遗漏摘要不再按行截断（必须有五码核心/两码备防）；
  * point_cycle5 的详细块必须在场且只出现一次；
  * 线上最新一期两份研报如果存在，必须过契约（防止生成器回退）。
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

import pytest

DATA = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(DATA / "scripts" / "ops"))

import report_contract as rc  # noqa: E402


def _mk_forecast(period: str = "2026329") -> str:
    """按契约生成一份最小但完整的预测研报。"""
    lines = [f"# 快乐8 · 第 {period} 期全维度选号研报", ""]
    for prefix, _kws in rc.REQUIRED["forecast"][1]:
        lines.append(f"## {prefix}（测试）")
        lines.append("")
        if prefix.startswith("一、一屏摘要"):
            lines.append("- 融合主推 20 码：`01 02 03`")
        elif prefix.startswith("二、数据与方法"):
            lines.append("- 组合打分：点位 1 分")
        elif prefix.startswith("十一、多维明细"):
            lines.append("- 点位 20 码；分档表见下")
        elif prefix.startswith("十二、【点位+遗漏】"):
            lines.append("#### 6.1 五码核心：`01 02 03 04 05`")
            lines.append("#### 6.2 两码备防：`06 07`")
        elif prefix.startswith("十三、5期点位周期遗留追踪"):
            lines.append("### 点位周期遗留追踪（7期=标准档）与滚动验证（point_cycle5）—— 测试")
            lines.append("- **📦 遗留展开去重号码池 (2码)**：`01 02`")
        lines.append("")
    return "\n".join(lines)


def test_split_sections_keeps_order():
    text = "## 一、A\n正文\n## 二、B\n正文\n"
    assert [h for h, _ in rc.split_sections(text)] == ["## 一、A", "## 二、B"]


def test_full_forecast_passes():
    assert rc.validate_text("forecast", _mk_forecast(), "2026329") == []


def test_missing_section_is_flagged():
    issues = rc.validate_text("forecast", _mk_forecast().replace("## 九、风险与使用建议（测试）", ""), "2026329")
    assert any("缺章节" in i and "九、风险与使用建议" in i for i in issues)


def test_out_of_order_is_flagged():
    txt = _mk_forecast()
    a = "## 三、组合打分全表（测试）\n\n"
    b = "## 四、融合选号（测试）\n\n"
    txt = txt.replace(a + b, b + a) if (a + b) in txt else txt.replace(b, "").replace(a, b + a)
    issues = rc.validate_text("forecast", txt, "2026329")
    assert any("顺序错乱" in i for i in issues)


def test_duplicate_multidim_is_flagged():
    txt = _mk_forecast() + "\n## 十一、多维明细（重复追加）\n\n点位 分档\n"
    issues = rc.validate_text("forecast", txt, "2026329")
    assert any("多维明细」出现 2 次" in i for i in issues)


def test_missing_cycle5_is_flagged():
    txt = _mk_forecast().replace("### 点位周期遗留追踪（7期=标准档）与滚动验证（point_cycle5）—— 测试", "")
    issues = rc.validate_text("forecast", txt, "2026329")
    assert any("点位周期遗留追踪" in i for i in issues)


def test_point_omission_digest_keeps_recommendation():
    """回归点：旧实现 read_text(path, 40) 会把「六、最终推荐清单」整段切掉。"""
    period = "2026329"
    src = DATA / "storage" / "outputs" / "reports" / f"point_omission_report_{period}.md"
    if not src.is_file():
        pytest.skip(f"无 {src.name}，跳过线上产物断言")
    body = "\n".join(rc.point_omission_digest(period))
    assert "五码核心" in body and "两码备防" in body


def test_point_omission_brief_is_compact():
    """全系统研报 §二 用 brief：只留一句话结论，不重复内嵌研报里的整表。"""
    period = "2026329"
    src = DATA / "storage" / "outputs" / "reports" / f"point_omission_report_{period}.md"
    if not src.is_file():
        pytest.skip(f"无 {src.name}，跳过线上产物断言")
    lines = rc.point_omission_brief(period, heading=None)
    body = "\n".join(lines)
    assert "五码核心" in body and "两码备防" in body
    assert re.search(r"Top5（综合分降序）：\d{2}\([\d.]+\) \d{2}\(", body), f"Top5 行缺失或格式不对：{body[:200]}"
    assert len(lines) <= 12, f"brief 过长（{len(lines)} 行），失去了摘要意义"
    # 摘要不应再重复完整表格的表头行
    assert "| 号 | 场域 | 关注理由 |" not in body


def test_truncation_marker_is_forbidden():
    """用户 2026-12-09 要求「数据都要有，不要缺失」：正文出现截断痕迹必须判不合格。"""
    txt = _mk_forecast() + "\n…（截断，见原文件）\n"
    issues = rc.validate_text("forecast", txt, "2026329")
    assert any("截断" in i for i in issues), issues


def test_latest_reports_pass_contract():
    """线上最新一期两份研报必须过契约（生成器回退时这里会红）。"""
    reports = DATA / "storage" / "reports"
    periods = sorted(p.stem.rsplit("_", 1)[-1] for p in reports.glob("daily_master_report_*.md"))
    if not periods:
        pytest.skip("reports 目录下没有全系统研报")
    period = periods[-1]
    result = rc.validate_period(period)
    assert result["ok"], f"{period} 研报契约不通过: {result['issues']}"
