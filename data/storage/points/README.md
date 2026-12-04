# data/storage/points — 点位与三高特征库

本目录只保留两份**需要入库**的小体积数据，其余（按日期的中间产物、备份）均被 `.gitignore` 忽略。

| 文件 | 内容 | 来源 |
| --- | --- | --- |
| `tri_high_points.json` | 每期三高特征：`repeat_high`（重复高概率）、`edge_high_left` / `edge_high_right`（边码高概率左右翼）、`cold_high`（冷号高概率） | 线上流水线每天追加当期；历史期由 `data/scripts/ops/merge_tri_high_history.py` 从源文件抽取件回填 |
| `points_from_sources.csv` | 236 份点位图源文件（`data/validation/file/*.xls`，11.7GB）的抽取件：期号、20 码、三高、文件指纹 | `data/scripts/ops/extract_points_from_xls.py` |

## 三高历史回填（2026-12-04）

- 回填前 `tri_high_points.json` 只有 26 期（2026298–2026323），因为流水线每天只写当期。
- 源文件里实际带着 162 期三高；与库重叠 23 期数值 100% 一致。
- 已回填 **129 期，库变为 155 期（2026089–2026324）**。
- 脚本采用**严格口径**：新增期必须「该期点位与 `data/storage/raw/daily_points.txt` 完全一致」才写入 —— 旧文件存在「块首期号 = 文件名期号 + 1」的错位，仅凭期号会把三高挂错一期。本次因此跳过 10 期，重叠但数值不同的 5 期（2026302/304/305/306/317）保留库值并告警。
- 写前自动备份为 `tri_high_points_<时间戳>.bak.json`（本目录，不入库），写后自校验（期数、无重复、字段齐），失败自动回滚。
- 复跑命令：`python data/scripts/ops/merge_tri_high_history.py --dry-run` 先看会补多少期，去掉 `--dry-run` 才落盘。

## 点位数据以谁为准

- 历史点位（每期 20 码）以 `data/storage/raw/daily_points.txt` 为准（360 期，2025316 起，降序最新在前）。
- 抽取件 `points_from_sources.csv` 中 163 期与之一致；另有 23 期是旧文件里「滞后一期」的旧版，仅供对照，**不要**用它覆盖 daily_points。
- 原始 236 份 `.xls` 保持原位不动（用户要求「地址不要动」），只把它们的指纹与抽取结构入库。