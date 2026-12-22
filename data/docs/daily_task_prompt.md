# 快乐8 每日研报 · 定时任务配置（2026-12-22）

## 两个定时任务

| # | 任务 | 载体 | 时间 | 作用 |
|---|------|------|------|------|
| 1 | KL8-数据就绪监测 | Windows 任务计划程序 | 18:00–21:00 每 20 分钟 | 检测当期点位文件 → 自动跑全流程 → 发研报邮件；同一天同一期只跑一次 |
| 2 | 快乐8每日研报AI复核与邮件发出 | DSH 定时任务 | 每天 19:00 | 幂等复核：同步/复盘/补跑/纠错/命中率摘要/确认邮件 |

任务 1 是纯脚本（`scripts/ops/watch_daily.ps1` → `scripts/ops/daily_watch.py`），不消耗模型 Token；
任务 2 是 AI 复核层，只在任务 1 缺失或失败时补跑，正常情况下只输出摘要。

## 脚本

- `scripts/ops/daily_watch.py`：就绪判定（`data/validation/file` 中目标期 xls + `daily_points.txt` 头部=目标期）、锁、幂等状态 `storage/cache/daily_auto_state.json`
- `scripts/ops/send_daily_mail.py`：研报邮件（HTML 摘要 + 6 个附件）
- `scripts/import_daily_excel.py`：点位导入（WPS COM 失败自动切 xlrd 兜底）

## SMTP 配置（data/.env，已 gitignore）

```ini
KL8_SMTP_HOST=smtp.qq.com
KL8_SMTP_PORT=587          # 465 被运营商/防火墙 reset，必须用 587 + STARTTLS
KL8_SMTP_TLS=starttls
KL8_SMTP_USER=youbebe@qq.com
KL8_SMTP_PASS=<QQ邮箱授权码>
KL8_MAIL_TO=youbebe@qq.com
```

手动测试：`python scripts/ops/send_daily_mail.py --date 2026-12-22 --period 2026342 --dry-run`

## 优化后的每日任务提示词（任务 2 使用）

```
每日快乐8研报任务（幂等：同一天只完整跑一次）
【0 幂等检查】读 storage/cache/daily_auto_state.json：今日已 pipeline_ok 且 mail_ok → 只做复盘+命中率摘要，结束。
【1 同步】git 拉取推送；fetch_kl8_history.py 抓最新开奖，确认历史首行期号。
【2 点位】目标期=最新+1；import_daily_excel.py --period 目标期（COM 失败自动走 xlrd）；确认 daily_points 头部。
【3 复盘】复盘明细_<上期>.md：总览（票数/命中/命中率/Lift）+ 最佳3/最差3 + 滚动口径 top5。
【4 全流程】后台 run_full_pipeline（约10分钟），核对契约/多维明细/完整性检查。
【5 纠错】出现 ❌/契约失败 → 指出问题→修复→提交→复跑，不静默跳过。
【6 命中率】显著性看板+前瞻账：池化命中率/Lift/过 BH-FDR 数；无显著→"不调整"。
【7 邮件】send_daily_mail.py --date 今天 --period 目标期；失败重试一次并贴错误。
【8 汇报】表格：票王/共识/30码/16期中热/三高/定金选2/选1-10、复盘、命中率结论、邮件状态、文件名。
```

## 调整方式

- 时段：任务 1 触发时间在任务计划程序里改（`/RI 20 /DU 03:00`）；脚本内部同时限制 13–21 点。
- 频率：`/RI` 改为 10 或 30 分钟。
- 邮件开关：清空 `KL8_MAIL_TO` 即停发；`--dry-run` 只预览不发。
- 隐私：`.env` 不入库；授权码泄露时在 QQ 邮箱「设置-账户」重置即可。
