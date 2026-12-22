#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""KL8 数据就绪监测器：检测当日点位文件 → 就绪则跑全流程 → 发邮件。

由 Windows 计划任务每 20 分钟调用一次（脚本内部做时段/幂等/锁判断，可全天挂着）。

用法:
    python scripts/ops/daily_watch.py            # 正常巡检
    python scripts/ops/daily_watch.py --check   # 只检查，不执行

就绪判定: data/validation/file 中存在 目标期(开奖库最新+1) 的点位图/统计图，且
          daily_points.txt 头部 == 目标期（未导入时自动调用 import_daily_excel.py）。
幂等: storage/cache/daily_auto_state.json 记录 date+period，同一天同一期只跑一次。
锁:   storage/cache/daily_watch.lock，防止并发。
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
from datetime import datetime
from pathlib import Path

DATA = Path(__file__).resolve().parents[2]
HIST = DATA / "storage" / "raw" / "kl8_history_final.txt"
POINTS = DATA / "storage" / "raw" / "daily_points.txt"
VALID = DATA / "validation" / "file"
STATE = DATA / "storage" / "cache" / "daily_auto_state.json"
LOCK = DATA / "storage" / "cache" / "daily_watch.lock"
LOGS = DATA / "storage" / "logs"


def latest_period() -> str:
    """历史文件行格式: date:2026-12-21,period:2026341,numbers:34-76-..."""
    import re

    text = HIST.read_text(encoding="utf-8", errors="ignore")
    periods = re.findall(r"period:(\d{7})", text)
    if not periods:
        periods = re.findall(r"^\s*(\d{7})[,\s]", text, flags=re.M)
    if not periods:
        raise SystemExit(f"历史文件无可解析期号: {HIST}")
    return periods[0]


def points_head() -> str:
    """daily_points.txt 行格式: date:2026-12-22,period:2026342,points:05 11 ..."""
    import re

    for line in POINTS.read_text(encoding="utf-8", errors="ignore").splitlines():
        m = re.search(r"period:(\d{7})", line)
        if m:
            return m.group(1)
    return ""


def find_inputs(target: str) -> list[Path]:
    if not VALID.exists():
        return []
    return [p for p in VALID.glob(f"*{target}*") if p.suffix.lower() in {".xls", ".xlsx"}]


def log(msg: str) -> None:
    LOGS.mkdir(parents=True, exist_ok=True)
    line = f"[{datetime.now():%Y-%m-%d %H:%M:%S}] {msg}"
    print(line)
    with (LOGS / "daily_watch.log").open("a", encoding="utf-8") as f:
        f.write(line + "\n")


def read_state() -> dict:
    try:
        return json.loads(STATE.read_text(encoding="utf-8"))
    except Exception:  # noqa: BLE001
        return {}


def write_state(**kw) -> None:
    st = read_state()
    st.update(kw)
    STATE.write_text(json.dumps(st, ensure_ascii=False, indent=2), encoding="utf-8")


def run(cmd: list[str], logfile: Path) -> int:
    log("▶ " + " ".join(cmd))
    with logfile.open("a", encoding="utf-8", errors="ignore") as f:
        proc = subprocess.run(cmd, cwd=DATA, stdout=f, stderr=subprocess.STDOUT, text=True)
    log(f"■ exit={proc.returncode}")
    return proc.returncode


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--check", action="store_true")
    args = ap.parse_args()

    today = datetime.now().strftime("%Y-%m-%d")
    if not (13 <= datetime.now().hour <= 21) and not args.check:
        return 0

    target = str(int(latest_period()) + 1)
    st = read_state()
    if st.get("date") == today and st.get("period") == target and st.get("pipeline_ok"):
        log(f"今日 {target} 已执行过，跳过")
        return 0

    inputs = find_inputs(target)
    if not inputs:
        log(f"目标期 {target} 点位文件未就绪（{VALID}）")
        return 0
    log(f"目标期 {target} 就绪：{[p.name for p in inputs]}")

    if args.check:
        print(f"CHECK OK target={target} points_head={points_head()}")
        return 0

    try:
        LOCK.write_text(f"{datetime.now():%Y-%m-%d %H:%M:%S} pid={__import__('os').getpid()}", encoding="utf-8")
    except Exception:  # noqa: BLE001
        pass

    try:
        if points_head() != target:
            rc = run([sys.executable, "scripts/import_daily_excel.py", "--period", target],
                     LOGS / f"daily_import_{target}.log")
            if rc != 0 or points_head() != target:
                log(f"❌ 点位导入失败 rc={rc} head={points_head()}")
                write_state(date=today, period=target, pipeline_ok=False, error="import")
                return 1

        rc = run([sys.executable, "-m", "backend.pipeline.run_full_pipeline"],
                 LOGS / f"daily_pipeline_{target}.log")
        write_state(date=today, period=target, pipeline_ok=(rc == 0), pipeline_rc=rc,
                    finished_at=datetime.now().isoformat(timespec="seconds"))
        if rc != 0:
            log(f"❌ 流水线失败 rc={rc}")
            return 1

        rc = run([sys.executable, "scripts/ops/send_daily_mail.py", "--date", today, "--period", target],
                 LOGS / f"daily_mail_{target}.log")
        write_state(date=today, period=target, mail_ok=(rc == 0))
        log("✅ 巡检完成" if rc == 0 else f"⚠️ 研报已生成但邮件失败 rc={rc}")
        return 0 if rc == 0 else 2
    finally:
        LOCK.unlink(missing_ok=True)


if __name__ == "__main__":
    sys.exit(main())
