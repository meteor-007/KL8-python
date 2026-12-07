# data/storage/points — 点位与三高特征库

本目录只保留**需要入库**的小体积数据，其余（按日期的中间产物、备份）均被 `.gitignore` 忽略。

| 文件 | 内容 | 来源 |
| --- | --- | --- |
| `tri_high_points.json` | 每期三高特征：`repeat_high`（重复高概率）、`edge_high_left` / `edge_high_right`（边码高概率左右翼）、`cold_high`（冷号高概率）。**降序，最新在前**（与 `tri_high_engine` 一致） | 线上流水线每天追加当期；历史期由 `data/scripts/ops/merge_tri_high_history.py` 从源文件抽取件回填 |
| `points_from_sources.csv` | 239 份点位图源文件（`data/validation/file/*.xls`，11.7GB）的抽取件：期号、20 码、三高、文件指纹、校准备注 | `data/scripts/ops/extract_points_from_xls.py` |
| `sources_reconcile.csv` | 抽取件与权威台账 `daily_points.txt` 的逐期对账（match / mismatch / no_points_block） | `data/scripts/ops/reconcile_points_sources.py` |
| `other_numbers.json` | 2026325–2026327 找胆图源文件里的额外号码集：初级版 20 码、复盘 20 码、思静胆组（3 码组）、杀号组（2 码组）、围大底命中数；有开奖的期附命中统计 | `data/scripts/ops/parse_other_numbers.py` |

## 三高历史回填（2026-12-04）

- 回填前 `tri_high_points.json` 只有 26 期（2026298–2026323），因为流水线每天只写当期。
- 源文件里实际带着 169 期三高；与库重叠的 26 期数值全部一致。
- 已回填 **147 期，库变为 173 期（2026089–2026324，含缺期）**；2026-12-07 补 2026325–2026326 后为 175 期，再补 2026327 为 **176 期（2026089–2026327）**。
- 脚本校验口径：新增期的「该期 20 码必须与 `data/storage/raw/daily_points.txt` 完全一致」才写入，作为期号识别正确的证据；写前自动备份 `tri_high_points_<时间戳>.bak.json`（本目录，不入库），写后自校验（期数、无重复、字段齐、降序），失败自动回滚。
- 复跑命令：`python data/scripts/ops/merge_tri_high_history.py --dry-run` 先看会补多少期，去掉 `--dry-run` 才落盘。

## 期号错位与抽取校准（重要）

旧点位图文件普遍存在「A 列最新期号 = 文件名期号 + 1」的错位（236 份里 168 份），若直接按 A 列取期号，点位与三高会整体挂到下一期。

- 抽取器现在的做法：先按 A 列取块，**再用抽到的 20 码去 `daily_points.txt` 反查唯一匹配期号**，命中即校准并在 `note` 里记录 `期号按点位校准 X->Y`。
- 校准后 181 个「期号」里 176 个点位与台账一致，仅 5 份无法校准（`2026114/2026244/2026295/2026307/2026318`，均为 `K列仅19码` 或多份文件内容冲突），保留原期号并标 `mismatch` 供人工复核。
- 点位数据以 `daily_points.txt` 为准（360 期，2025316 起，降序最新在前）；抽取件中 `mismatch` 行**只能对照，不要覆盖台账**。
- 原始 236 份 `.xls` 保持原位不动（用户要求「地址不要动」），只把指纹与抽取结构入库。