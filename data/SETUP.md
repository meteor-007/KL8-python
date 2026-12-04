# 换机器 / 新环境部署清单

本文件是「新电脑 clone 后怎么把全流程跑起来」的最小步骤，2026-12-04 已在一台干净 clone 上实测通过（见文末验证记录）。

## 一、环境

```bat
:: 1. Python 3.11（3.12 缺 numpy/pandas 轮子，实测 ModuleNotFoundError）
python -V

:: 2. 装依赖（清单已含 scipy/scikit-learn/xlrd/lightgbm）
cd data
pip install -r requirements.txt
```

torch 只在 `backend/modules/legacy/models/lstm/*`（legacy LSTM）用到，日常流水线不需要。

## 二、跑全流程

```bat
cd data
set PYTHONPATH=.
python -m backend.pipeline.run_full_pipeline
```

- `data/run_daily_complete.bat` 与 `data/scripts/run_daily_complete.py` 均已废弃，执行时只会转交上面这条主流水线。
- 全程约 17 分钟（32 个任务），产物落在 `data/storage/reports/`（今日日报 `daily_analysis_report_YYYYMMDD.md`）与 `data/storage/outputs/`。
- 关闭收尾的自动提交推送：`set AUTO_GIT_SYNC=0`（只提交不推送用 `AUTO_GIT_PUSH=0`）。开着就必须先配好 git 凭据。

## 三、仓库里没有、但换机后最好一起带过去的东西

| 内容 | 位置 | 不带会怎样 |
| --- | --- | --- |
| 每日点位图源文件（手工投放） | `data/validation/file/*.xls` | 点位/三高导入环节提示「未检测到 Excel」后跳过；历史点位已在 `data/storage/raw/daily_points.txt`，推演不受影响 |
| 自学习状态、前瞻账 | `data/storage/cache/`（约 7.6MB） | 复盘显示「无历史预测记录」，全模块水位全是「— 无前瞻账」 |
| 逐模块复盘与收割记录 | `data/storage/reviews/`（约 2.6MB）、`data/storage/stats/`、`data/storage/evolution/` | 同上，统计类模块从零开始 |
| 历史热码统计 | `data/archive/historical_stats/`（已入库 137 份）；更老的期在 `data/archive/backup/hot_numbers/` | 缺的期由生成器 `--fill-missing` 现算补齐 |

上述被 `.gitignore` 排除的目录，换机最省事的做法是从旧机整体拷贝。

## 四、验证记录（2026-12-04）

- `git clone` 后体积 182MB（版本库跟踪内容 28MB / 2066 个文件）。
- `pytest tests/test_data_paths_resolve.py` → 3 passed。
- 全流程实测：`AUTO_GIT_SYNC=0` 下 1033.6s 跑完，退出码 0，生成 `daily_analysis_report_20261204.md`（22,750 bytes）与 `20261204-2026324期-热码统计.xlsx`。
- 已知告警（不影响出报告）：无点位 xls 时跳过导入；自学习状态缺失时复盘段为空；统一对账因无历史快照而 skip。

## 五、坑

- 多个 `.bat` 把 Python 路径写死成 `C:\Users\zhiwei.chen\AppData\Local\Programs\Python\Python311\python.exe`（`data/run_daily_complete.bat` 里写的又是 `C:\Users\Administrator\...`）。换机后要么改这些 bat，要么直接用上面的 `python -m` 命令。
- `task7_auto_git_sync` 会自动 `git commit` + `git push` 当日变更，失败只告警不阻断；新机没配凭据时会停在「已提交但未推送」。
- 抓取开奖需要外网（`fetch_kl8_history.py` 优先 500.com 双源），断网时该步抛错并中断流水线。