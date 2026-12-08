# -*- coding: utf-8 -*-
"""一次性补丁：task4b 末尾加多维明细 JSON 源数据自检。"""
from pathlib import Path

P = Path(__file__).resolve().parent / "backend" / "pipeline" / "run_full_pipeline.py"
raw = P.read_bytes().decode("utf-8")
nl = "\r\n" if "\r\n" in raw else "\n"

if "4-B.1 多维明细 JSON 自检" in raw:
    raise SystemExit("already patched")

anchor = nl.join([
    "            warn(f'{_title} 缺「十一、多维明细」—— 检查 multidim_report.py 与 quality 产物')",
    "    return target",
])
block = nl.join([
    "            warn(f'{_title} 缺「十一、多维明细」—— 检查 multidim_report.py 与 quality 产物')",
    "",
    "    # 4-B.1 多维明细 JSON 自检：5 项源数据（点位/三高/胆码/融合/分档）齐不齐一眼可见；",
    "    # 胆尾源表本就无该列，不计入缺项（会出现在 degraded 里供参考）。",
    "    _mj = os.path.join(PROJ, 'storage', 'points', f'multidim_{target}.json')",
    "    if not os.path.exists(_mj):",
    "        warn(f'多维明细 JSON 未落盘: {_mj}')",
    "    else:",
    "        try:",
    "            with open(_mj, encoding='utf-8') as _fh:",
    "                _mp = json.load(_fh)",
    "            _bad = [k for k, v in (_mp.get('source_ok') or {}).items() if not v]",
    "            if _bad:",
    "                warn(f'多维明细源数据缺项: {\", \".join(_bad)}（降级原因: {\"; \".join(_mp.get(\"degraded\") or [])}）')",
    "            else:",
    "                ok('多维明细 5 项源数据齐全（点位/三高/胆码/融合/分档）')",
    "        except Exception as e:",
    "            warn(f'多维明细 JSON 读取失败: {e}')",
    "    return target",
])
if anchor not in raw:
    raise SystemExit("anchor not found")
P.write_bytes(raw.replace(anchor, block, 1).encode("utf-8"))
print("[OK] patched")