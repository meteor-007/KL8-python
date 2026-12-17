"""把「全模块预测明细_<期>.md」里可下注的票面抽成 Excel（选1-10 / 30码 / 汇总 / 微信分桶）。

用法: python scripts/ops/make_ticket_excel.py --period 2026337
输出: storage/outputs/reports/实战票面_<期>.xlsx
"""
import argparse
import re
from pathlib import Path

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

DATA = Path(__file__).resolve().parents[2]
REPORTS = DATA / "storage" / "reports"
OUT = DATA / "storage" / "outputs" / "reports"

HEAD_FILL = PatternFill("solid", fgColor="1F4E79")
HEAD_FONT = Font(color="FFFFFF", bold=True, size=11)
BOLD = Font(bold=True)


def _code_block(text: str, anchor: str) -> str:
    i = text.find(anchor)
    if i < 0:
        return ""
    j = text.find("```text", i)
    if j < 0:
        return ""
    k = text.find("```", j + 7)
    return text[j + 7:k].strip("\n")


def parse(period: str) -> dict:
    md = REPORTS / f"全模块预测明细_{period}.md"
    text = md.read_text(encoding="utf-8")

    sel: list[tuple[int, str]] = []
    for m in re.finditer(r"•\s*选\s*(\d+):\s*([\d ]+)", text):
        sel.append((int(m.group(1)), m.group(2).strip()))

    b30 = ""
    mb = re.search(r"💎 30码大底全集[^:：]*[:：]\s*([\d ]+)", text)
    if mb:
        b30 = mb.group(1).strip()
    tiers: list[tuple[str, str]] = []
    for lbl in ("核心梯队", "中坚梯队", "尾部梯队"):
        mt = re.search(lbl + r"[^:：]*[:：]\s*([\d ]+)", text)
        if mt:
            tiers.append((lbl, mt.group(1).strip()))

    summary = _code_block(text, "全系统汇总")
    wechat = _code_block(text, "微信分桶原文")

    gaps = []
    for line in text.splitlines():
        if line.startswith("- ⚠️"):
            gaps.append(line[2:].strip())

    return {"sel": sel, "b30": b30, "tiers": tiers, "summary": summary,
            "wechat": wechat, "gaps": gaps}


def _head(ws, row: int, cols: list[str]) -> None:
    for c, name in enumerate(cols, 1):
        cell = ws.cell(row=row, column=c, value=name)
        cell.fill = HEAD_FILL
        cell.font = HEAD_FONT
        cell.alignment = Alignment(horizontal="center", vertical="center")


def build(period: str) -> Path:
    d = parse(period)
    wb = Workbook()

    ws = wb.active
    ws.title = "实战票面"
    ws["A1"] = f"快乐8 第 {period} 期 · 实战票面（全系统汇总现算）"
    ws["A1"].font = Font(bold=True, size=14)
    ws["A2"] = "口径：各模块口径不同、票数≠概率；未过 BH-FDR 者仅观察级参考。"
    ws["A2"].font = Font(italic=True, color="C00000")
    _head(ws, 4, ["玩法", "号码", "码数"])
    r = 5
    for k, nums in d["sel"]:
        ws.cell(row=r, column=1, value=f"选{k}")
        ws.cell(row=r, column=2, value=nums).font = BOLD
        ws.cell(row=r, column=3, value=len(nums.split()))
        r += 1
    r += 1
    ws.cell(row=r, column=1, value="30码黄金大底").font = BOLD
    ws.cell(row=r, column=2, value=d["b30"])
    ws.cell(row=r, column=3, value=len(d["b30"].split()))
    for i, w in enumerate((12, 60, 8), 1):
        ws.column_dimensions[get_column_letter(i)].width = w

    ws2 = wb.create_sheet("30码大底")
    ws2["A1"] = f"第 {period} 期 30 码黄金实战大底（冲 11+ 特供）"
    ws2["A1"].font = Font(bold=True, size=13)
    ws2["A2"] = "期望命中 7.50 码；随机基线 ≥11 码 5.6%；1000 期 OOF 实测 ≥11 码 7.0%（BH-q≈0.31，未过门槛，覆盖型参考）"
    ws2["A2"].font = Font(italic=True, color="C00000")
    _head(ws2, 4, ["梯队", "号码", "码数"])
    r = 5
    for lbl, nums in d["tiers"]:
        ws2.cell(row=r, column=1, value=lbl)
        ws2.cell(row=r, column=2, value=nums)
        ws2.cell(row=r, column=3, value=len(nums.split()))
        r += 1
    ws2.cell(row=r, column=1, value="全集(升序)").font = BOLD
    ws2.cell(row=r, column=2, value=d["b30"])
    ws2.cell(row=r, column=3, value=len(d["b30"].split()))
    for i, w in enumerate((14, 60, 8), 1):
        ws2.column_dimensions[get_column_letter(i)].width = w

    ws3 = wb.create_sheet("全系统汇总")
    ws3["A1"] = "全系统汇总原文（可直接发群）"
    ws3["A1"].font = Font(bold=True, size=13)
    for i, line in enumerate(d["summary"].splitlines(), 3):
        ws3.cell(row=i, column=1, value=line)
    ws3.column_dimensions["A"].width = 100

    ws4 = wb.create_sheet("微信分桶原文")
    ws4["A1"] = "微信分桶原文（一键复制）"
    ws4["A1"].font = Font(bold=True, size=13)
    for i, line in enumerate(d["wechat"].splitlines(), 3):
        ws4.cell(row=i, column=1, value=line)
    ws4.column_dimensions["A"].width = 100

    ws5 = wb.create_sheet("数据缺口")
    ws5["A1"] = "当期产物缺口（数据诚信自证）"
    ws5["A1"].font = Font(bold=True, size=13)
    for i, line in enumerate(d["gaps"] or ["（无缺口）"], 3):
        ws5.cell(row=i, column=1, value=line)
    ws5.column_dimensions["A"].width = 110

    OUT.mkdir(parents=True, exist_ok=True)
    path = OUT / f"实战票面_{period}.xlsx"
    wb.save(path)
    return path


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--period", required=True)
    a = ap.parse_args()
    p = build(a.period)
    print(f"[OK] 已生成 {p} ({p.stat().st_size} bytes)")


if __name__ == "__main__":
    main()
