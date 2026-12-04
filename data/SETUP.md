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

## 三、换机需要什么（2026-12-04 起：除日志与密钥外全部随仓库走）

| 内容 | 状态 |
| --- | --- |
| 历史点位 / 三高台账 / 抽取件 | ✅ 入库（`data/storage/raw`、`data/storage/points`） |
| 自学习状态、前瞻账 | ✅ 入库（`cache/self_learning_state.json`、`cache/paper_trading_modules.jsonl`） |
| 复盘存档 / 统计 / 进化账本 | ✅ 入库（`reviews`、`stats`、`evolution`，约 4MB） |
| 历史日报与运行产物 | ✅ 入库（`reports` 49MB / 676 文件、`outputs` 58MB / 1861 文件） |
| 历史热码统计 | ✅ 入库 137 份，缺期由 `generate_hot_excel --fill-missing` 现算 |
| 每日点位图源文件 | ⬅ 仍需每天手工投放 `data/validation/file/*.xls`（唯一外部输入；历史已在台账） |
| `.env`（访问口令 / AI Key） | ⬅ 不入库（含密钥），按 `data/.env.example` 新建 |
| `logs/`、`**/*.log`、`*.bak*`、`__pycache__` | 不入库（无迁移价值） |

### 环境变量（只影响 Web 服务与 AI 功能）

```bat
copy data\.env.example data\.env
:: 填 WEB_PASSCODE / WEB_SESSION_SECRET / AI_BASE_URL / AI_API_KEY / AI_MODEL
```

全流程推演不读 `.env`；只有 `backend/api/api_server.py`（Web/API 服务）与 `gemini_service` 需要它。

## 四、验证记录（2026-12-04）

**A. 早期验证（仅代码+真相源入库时代）**
- `git clone` 后 182MB，跟踪 2066 文件；`pytest tests/test_data_paths_resolve.py` → 3 passed。
- 全流程 1033.6s、退出码 0；但出现三条「缺失」告警（无点位 xls / 无历史预测记录 / 无前瞻账）。

**B. 全量放行后（提交 `9789bdf`，深度 1 克隆，5029 文件）**

| 目录 | 落位 |
| --- | --- |
| `storage/reports` | 676 文件 / 49M |
| `storage/outputs` | 1861 文件 / 58M |
| `storage/cache` | 107 文件 / 5.4M |
| `storage/reviews` | 209 文件 / 2.6M |
| `storage/stats` | 71 文件 / 1.1M |
| `storage/evolution` | 2 文件 / 272K |
| `storage/memory` | 6 文件 / 132K |

- 全流程实测（`AUTO_GIT_SYNC=0`）：**637.4s 跑完，退出码 0**，生成 `daily_analysis_report_20261204.md`（19,469 bytes）。
- 上述三条告警**全部消失**：点位步骤显示「台账已按最新 Excel 对齐」并自动执行 `1.15-B 抽取件补齐台账`；复盘出对账表；水位有 Lift 数字。
- 克隆里 `git status --ignored` 只剩 `__pycache__` 与自建日志——没有别的被漏掉的运行必需文件。

## 五、坑

- 多个 `.bat` 把 Python 路径写死成 `C:\Users\zhiwei.chen\AppData\Local\Programs\Python\Python311\python.exe`（`data/run_daily_complete.bat` 里写的又是 `C:\Users\Administrator\...`）。换机后要么改这些 bat，要么直接用上面的 `python -m` 命令。
- `task7_auto_git_sync` 会自动 `git commit` + `git push` 当日变更，失败只告警不阻断；新机没配凭据时会停在「已提交但未推送」。
- 抓取开奖需要外网（`fetch_kl8_history.py` 优先 500.com 双源），断网时该步抛错并中断流水线。