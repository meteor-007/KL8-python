# 每日点位图投放目录

## 命名规范（2026-12-04 整理）

| 文件名 | 含义 |
| --- | --- |
| `{期号}-点位图.xls` | 含「快乐8点位图」Sheet，导入器实际使用的点位源 |
| `{期号}-胆图.xls` | 只有「快乐8找胆图」Sheet |
| `{期号}-统计图.xls` | 只有图表/统计类 Sheet |
| `{期号}-热码统计.xlsx` | 热码统计工作簿 |
| `{期号}-点位图-2.xls` | 同一期同类型的第二份副本 |

- 期号取**文件名中的 7 位期号**，不是 Sheet 内点位块的表头期号。
- 含点位 Sheet 的文件一律归为「点位图」，即使它同时也含胆图/图表（原来 70MB 的“综合包”）。
- 同名同类型多份才加 `-2`、`-3`，不是所有文件都加。

## 本次整理结果

- 共 219 个文件：点位图 182（覆盖 172 个期号，10 期各有 2 份）、胆图 20、统计图 15、热码统计 2。
- 原名 → 新名、类型、文件名期号、点位块表头期号、点位块是否有效：见 [`_manifest_rename.csv`](_manifest_rename.csv)。
- 缺失期号清单（按文件名期号，共 64 期）：见 [`_missing_periods.md`](_missing_periods.md)。

## 导入

```bash
python data/scripts/import_daily_excel.py
```

导入器按文件名中的期号取最新（其次按修改时间），逐个探测前 5 个候选是否含「快乐8点位图」Sheet；没有点位文件时平稳降级，不阻断流水线。

## 自动规范命名（2026-12-08 起）

浏览器重复下载会留下 `2026328(1).xls`、`2026328(5).xls` 这类带括号副本名。现在主流水线
`run_full_pipeline.py` 的任务 1.15-A 会在导入前对**最近 3 个期号**幂等执行一次
`organize_daily_excels.py`，把副本名改回 `{期号}-{类型}.xls`。手工补跑：

```bash
python data/scripts/organize_daily_excels.py --period 2026328 --apply
```

## 每日归档（三份 Excel）

```bash
python data/scripts/organize_daily_excels.py            # 预览最新一期
python data/scripts/organize_daily_excels.py --apply    # 执行改名/归档
```

按 Sheet 自动识别「点位图 / 胆图 / 统计图」，改成 `{期号}-{类型}.xls`；同尺寸重复文件移入 `_archive/`；已规范命名的文件不再处理。

> 注意：目录里 182 个点位文件中，155 个点位块的号码与 `daily_points` 上一期相同，存在“表头超前、内容滞后”现象；最近几期导入前建议先人工核对。
## 入库策略（2026-12-04）

- 原始点位文件单份 60~80MB、全目录约 12GB，**二进制不入库**（`.gitignore` 已排除 `*.xls/*.xlsx/*.xlsm`）。
- 入库的是清单：`_manifest_fingerprint.csv`（期号/文件名/字节/mtime/md5/重复指向）、`_manifest_rename.csv`、`_missing_periods.md`。
- 清单生成/刷新：

  ```bash
  python data/scripts/ops/manifest_validation_sources.py           # 重新生成
  python data/scripts/ops/manifest_validation_sources.py --check   # 只校验不写
  ```

- 需要核对「某期用的是哪份文件、内容是否被替换」时，比对清单里的 md5 即可。
