#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""KL8 每日研报邮件发送器。

用法:
    python scripts/ops/send_daily_mail.py --date 2026-12-22 [--dry-run]

配置来源(优先级): 环境变量 > data/storage/cache/mail_config.json > data/.env
必需键: KL8_SMTP_HOST / KL8_SMTP_PORT / KL8_SMTP_USER / KL8_SMTP_PASS / KL8_MAIL_TO
可选键: KL8_MAIL_FROM(默认=SMTP_USER) / KL8_SMTP_TLS(默认 ssl)

退出码: 0 发送成功(或 dry-run 完成) 1 配置缺失 2 文件缺失 3 发送失败
"""
from __future__ import annotations

import argparse
import json
import os
import smtplib
import ssl
import sys
from datetime import date
from email import encoders
from email.mime.base import MIMEBase
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from pathlib import Path

DATA = Path(__file__).resolve().parents[2]
REPORTS = DATA / "storage" / "reports"
LOGS = DATA / "storage" / "logs"
CACHE = DATA / "storage" / "cache"


def load_env() -> dict:
    cfg: dict = {}
    for p in (CACHE / "mail_config.json", DATA / ".env"):
        if not p.exists():
            continue
        for line in p.read_text(encoding="utf-8", errors="ignore").splitlines():
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            k, v = line.split("=", 1)
            cfg.setdefault(k.strip(), v.strip().strip('"').strip("'"))
    return cfg


def get(cfg: dict, key: str, default: str = "") -> str:
    return os.environ.get(key) or cfg.get(key) or default


def read_head(path: Path, limit: int = 4000) -> str:
    if not path.exists():
        return ""
    return path.read_text(encoding="utf-8", errors="ignore")[:limit]


def build_html(period: str, prev: str, date_str: str) -> str:
    pred = read_head(REPORTS / f"全模块预测明细_{period}.md", 2600)
    review = read_head(REPORTS / f"复盘明细_{prev}.md", 1800)
    dash = read_head(REPORTS / f"significance_dashboard_{period}.md", 800)

    def block(title: str, body: str) -> str:
        return (
            f"<h3 style='margin:18px 0 6px'>{title}</h3>"
            f"<pre style='background:#f6f8fa;padding:12px;border-radius:6px;"
            f"white-space:pre-wrap;font-size:13px;line-height:1.6'>{body}</pre>"
        )

    return (
        "<div style='font-family:-apple-system,Segoe UI,Microsoft YaHei,sans-serif'>"
        f"<h2 style='margin:0 0 4px'>快乐8 每日研报 · {date_str}</h2>"
        f"<p style='color:#888;margin:0 0 8px'>目标期 {period} ｜ 复盘 {prev} ｜ 自动生成</p>"
        + block("预测汇总", pred)
        + block("昨日复盘", review)
        + block("显著性看板", dash)
        + "<p style='color:#999;font-size:12px'>附件含完整研报与 Excel；未过 BH-FDR 的模块仅作观察记录，不构成下注依据。</p>"
        "</div>"
    )


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--date", default=date.today().isoformat())
    ap.add_argument("--period", default="")
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()

    period = args.period
    if not period:
        targets = sorted(
            p for p in REPORTS.glob("全模块预测明细_*.md")
            if p.stem.split("_")[-1].isdigit()
        )
        if not targets:
            print("❌ 找不到任何预测明细")
            return 2
        period = targets[-1].stem.split("_")[-1]
    prev = str(int(period) - 1)

    cfg = load_env()
    host = get(cfg, "KL8_SMTP_HOST")
    port = int(get(cfg, "KL8_SMTP_PORT", "465"))
    user = get(cfg, "KL8_SMTP_USER")
    pwd = get(cfg, "KL8_SMTP_PASS")
    to = [x.strip() for x in get(cfg, "KL8_MAIL_TO").replace(";", ",").split(",") if x.strip()]
    frm = get(cfg, "KL8_MAIL_FROM", user)
    tls = get(cfg, "KL8_SMTP_TLS", "ssl").lower()
    if not (host and user and pwd and to):
        print("❌ SMTP 配置缺失：需要 KL8_SMTP_HOST/PORT/USER/PASS/MAIL_TO（写在 data/.env）")
        return 1

    files = [
        REPORTS / f"全模块预测明细_{period}.md",
        REPORTS / f"daily_master_report_{period}.md",
        REPORTS / f"forecast_report_{period}.md",
        REPORTS / f"复盘明细_{prev}.md",
        REPORTS / f"significance_dashboard_{period}.md",
        REPORTS / "sixteen_excel_window_"f"{period}.xlsx",
    ]
    files = [f for f in files if f.exists()]

    msg = MIMEMultipart()
    msg["From"] = frm
    msg["To"] = ", ".join(to)
    msg["Subject"] = f"【快乐8】{args.date} 目标期 {period} 研报 + 复盘 {prev}"
    msg.attach(MIMEText(build_html(period, prev, args.date), "html", "utf-8"))
    total = 0
    for f in files:
        part = MIMEBase("application", "octet-stream")
        part.set_payload(f.read_bytes())
        encoders.encode_base64(part)
        part.add_header("Content-Disposition", "attachment", filename=f.name)
        msg.attach(part)
        total += f.stat().st_size
    print(f"📎 附件 {len(files)} 个，共 {total/1024:.0f} KB ｜ 收件人 {to}")

    if args.dry_run:
        print("✅ dry-run：未发送")
        return 0

    try:
        if tls == "starttls":
            with smtplib.SMTP(host, port, timeout=30) as s:
                s.starttls(context=ssl.create_default_context())
                s.login(user, pwd)
                s.sendmail(frm, to, msg.as_string())
        else:
            with smtplib.SMTP_SSL(host, port, timeout=30, context=ssl.create_default_context()) as s:
                s.login(user, pwd)
                s.sendmail(frm, to, msg.as_string())
    except Exception as e:  # noqa: BLE001
        print(f"❌ 发送失败: {e}")
        LOGS.mkdir(parents=True, exist_ok=True)
        (LOGS / f"mail_{args.date}.log").write_text(f"FAIL {e}\n", encoding="utf-8")
        return 3

    LOGS.mkdir(parents=True, exist_ok=True)
    (LOGS / f"mail_{args.date}.log").write_text(
        f"OK period={period} to={to} files={len(files)} bytes={total}\n", encoding="utf-8"
    )
    (CACHE / "mail_state.json").write_text(
        json.dumps({"date": args.date, "period": period, "to": to, "status": "sent"},
                   ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print(f"✅ 已发送 → {', '.join(to)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
