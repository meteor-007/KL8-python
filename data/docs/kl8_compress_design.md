# KL8 复式大底极限减码器 · 技术方案与落地记录

## 1. 需求
用户目标（原话要点）：输入最多 15 码复式大底与目标码数（如 15 压 8），用「贝叶斯收缩 + 二阶马尔可夫 + 关联规则」三模型综合排序杀号；提供 10 种杀号规则；每次压缩自动附 walk-forward 回测与随机杀号对照；结果可复制或导入缩水器。

## 2. 结论先行
- 压缩只改变覆盖结构，不改变每个号码 25% 的开出概率；工具价值在于「给定覆盖预算时，尽量让保留码覆盖多种结构」，不是提高单号概率。
- 回测中「保留码至少中 1」在高保留比下天然很高（如 15 压 8 时随机基准约 92%），因此页面同时给出随机基准与 edge，避免把 90% 命中率误读为优势。

## 3. 架构
| 层 | 文件 | 职责 |
|---|---|---|
| 引擎 | data/backend/modules/kl8_compress/engine.py | 指标计算、10 规则打分、walk-forward 回测、Wilson 区间 |
| 服务 | data/backend/modules/kl8_compress/service.py | 读历史、参数校验、10 分钟进程内缓存 |
| 路由 | data/backend/modules/kl8_compress/routes.py | GET /api/kl8-compress/catalog、POST /api/kl8-compress/compress |
| 挂载 | data/backend/api/api_server.py | 加入系统级路由元组（始终挂载，不走 module_gate） |
| 前端 | data/frontend/static/js/pages/kl8_compress.js + modules/hub_pick_assist/kl8_compress/view.html | 页面状态、请求、复制、TPRD 联动 |
| 菜单 | data/frontend/static/js/menu_registry.js | 新增「选号辅助大区」→ 极限减码器 |
| 路由 | data/frontend/static/js/app.js | #/kl8-compress 直达与浏览器前进后退 |
| 装配 | data/scripts/build_web.py | ORDERED_VIEWS + script 标签，重建 index.html |

## 4. 算法口径
记池 P（2~15 码）、保留 K、第 t 期（0-based，时间升序）开奖集合 D_t。

1) 贝叶斯收缩
   - 近 W=200 期命中 h，窗口有效长度 w。
   - p_bayes = (h + α) / (w + α + β)，α=2、β=6（先验均值 0.25、强度 8）。
2) 二阶马尔可夫
   - 状态 s = (n∈D_{t-1}) + 2·(n∈D_{t-2})，4 态。
   - 用 t' < t 的全部转移统计 (c0, c1)，p_markov = (c1+1)/(c0+c1+2)。
3) 关联规则
   - 近 100 期窗口，对池内 i：p_i = mean_{j≠i} (co(i,j) + 0.25·4) / (cnt(j) + 4)。
4) 融合
   - 在池内对 p_bayes / p_markov / p_assoc 分别做 z 分数，等权平均得综合分。
   - 综合分升序排列，前 (|P|-K) 个杀出；同分按号码升序，结果完全可复现。
5) 单因子规则
   - hot10/hot30/hot50：窗口频次升序杀；
   - cold：遗漏降序杀；
   - repeat：上期已开优先杀；
   - adjacent：与上期号相邻（n±1）优先杀。

## 5. 回测（walk-forward）
- 第 t 期只用 0..t-1 期数据训练，池固定为当前输入池，逐期滑动。
- 命中定义：保留码与实际开奖交集 ≥ 1。
- 随机对照：同一期、同一池、同 K 下随机留码至少中 1 的精确超几何概率，逐期取均值。
- 置信区间：Wilson 95%。
- 单元测试用「用前 T 期算出的当期结果 == 用 T+1 期回测时第 T 期的记录」验证无前视。

## 6. API
GET /api/kl8-compress/catalog → 目标期、上期号码、近 5 期、规则目录、默认值与上限。
POST /api/kl8-compress/compress
    body: { pool: int[], keep: int, rule: string, backtest_periods: int }
    返回：kept/killed、80 码逐号指标、backtest（含最近 20 期 rows）、rule_backtests（10 规则同条件对照）。

## 7. 前端
- 菜单：选号辅助大区 → KL8 复式大底极限减码器（badge NEW）。
- hash：#/kl8-compress 可直达；openTab 时会同步/清理 hash，支持浏览器前进后退。
- 交互：输入解析（空格/逗号/换行）、快捷填上期前 15 / 近 3 期并集 / TPRD 池前 15、保留码数与回测期数切换、规则点击即时重算、一键复制、导入 TPRD（window.__kl8cHandoff）。
- TPRD 联动：本页可拉 TPRD 三池取前 15 码；TPRD 页顶部显示最近一次交接的保留码并可直接复制。

## 8. 验证
- pytest data/tests/test_kl8_compress_engine.py：7 用例（池校验、Wilson、超几何边界、10 规则切分与确定性、无前视、keep 约束、80 码载荷）。
- 真实历史 2150 期，12 码压 8 码实测约 0.06s（进程内缓存后更快）。
- 前端：python data/scripts/build_web.py 重建后访问 #/kl8-compress（2026-12-10 起该直达与菜单入口已下线，见第 10 节）。

## 9. 已知边界
- 池子必须由用户给定；本工具不做全 80 码选池。
- 历史文件更新后缓存按 10 分钟 TTL 失效，最新一期开奖若刚写入需等 TTL 或重启服务。
- 关联规则为池内两两，池子越小时条件概率噪声越大，已用 4 期先验收缩。

## 10. 复盘（2026-12-10）：无正优势，入口下线
用 100 期 Walk-forward（池=最新期前 15 码）扫 10 规则 × 保留 4/5/6/8 四档，z =（实际命中率 − 随机基准）/ 二项标准误：

| 保留数 | 最强规则 | 最弱规则 | ensemble |
| --- | --- | --- | --- |
| 4 | assoc +0.75 | cold −1.43 | −0.56 |
| 5 | adjacent +1.00 | ensemble −0.68 | −0.68 |
| 6 | adjacent +1.09 | ensemble −0.55 | −0.55 |
| 8 | hot10 +0.39 | repeat/bayes/markov −1.81 | −0.35 |

合计 40 个组合 |z| ≤ 1.81、均值 −0.31，没有任何规则在任一档位稳定跑赢随机；keep=8 的贝叶斯/马尔可夫/重号反而显著偏弱（|z|≈1.8）。更早 20 期小样本扫描同样 |z|≤1.35。

用户据此判定「命中率太低可以放弃了」。处置：下线菜单分组 hub_pick_assist 与 #/kl8-compress 直达（menu_registry.js、app.js），保留后端 engine/service/routes、页面源码与回测接口作为实验台；不删除 API，重建 index 后页面不可达。
恢复方式：menu_registry.js 加回 hub_pick_assist 分组、app.js 加回 HASH_TAB_MAP 与 hashchange 监听（见 git 历史 933243b），重跑 python data/scripts/build_web.py。
