# -*- coding: utf-8 -*-
"""2026328期 少人选(冷门)号码出票：10注选十单式 + 3注选八胆拖。
冷门池口径（玩家选号心理学，公开统计口径）：
  A. 含4号（4被视为不吉利，整体被系统性回避）：4,14,24,34,40-49,74
  B. 大号区 62-80（超出31的生日区间，选的人骤减）
  C. 13（西方忌讳叠加，部分玩家回避）
  排除项：尾6/尾8/尾9 的吉利尾号（被超选），不进冷门池。
池内再按历史遗漏期数（越冷越优先）排序取号。
"""
import random, json, re
from pathlib import Path

hist = Path("storage/raw/kl8_history_final.txt")
rows = []
for line in hist.read_text(encoding="utf-8").splitlines():  # 无表头，首行即最新期
    m = re.match(r"date:([\d-]+),period:(\d+),numbers:(.+)", line)
    if m:
        nums = [int(x) for x in m.group(3).split("-")]
        rows.append((int(m.group(2)), nums))
rows.sort(key=lambda r: r[0])          # 旧 -> 新
latest_period = rows[-1][0]
target_period = latest_period + 1      # 2026328
recent = [n for _, ns in rows for n in ns]

# 遗漏期数：从最新一期往回数，每个号上次出现距今多少期
last_seen = {}
for i, (_, ns) in enumerate(reversed(rows)):
    for n in ns:
        last_seen.setdefault(n, i)     # i=0 最新期
miss = {n: last_seen.get(n, len(rows)) for n in range(1, 81)}

with4 = {4,14,24,34,40,41,42,43,44,45,46,47,48,49,74}
big   = set(range(62, 81))
pool = sorted((with4 | big | {13}) - {n for n in (with4 | big | {13}) if n % 10 in (6, 8, 9)})
pool_cold = sorted(pool, key=lambda n: (-miss[n], n))
top_cold = [n for n in pool_cold if miss[n] > 0]
extra_cold_all80 = sorted(range(1, 81), key=lambda n: (-miss[n], n))[:15]

print(f"最新期: {latest_period}, 目标期: {target_period}")
print(f"冷门池({len(pool)}个): {pool}")
print(f"池内遗漏Top20: {[(n, miss[n]) for n in pool_cold[:20]]}")
print(f"全库最冷15: {[(n, miss[n]) for n in extra_cold_all80]}")

random.seed(2026328)
singles = []
used = {}
# 8注纯冷门池票（遗漏加权抽取），2注掺全库最冷号做平衡
pool_weights = {n: miss[n] + 1 for n in pool}
for t in range(10):
    if t < 8:
        cand = list(pool)
        w = [pool_weights[n] for n in cand]
        picked = set()
        while len(picked) < 10:
            picked.add(random.choices(cand, weights=w, k=1)[0])
        picked = sorted(picked)
    else:
        base = random.sample(top_cold[:15], 7)
        extra = random.sample([n for n in extra_cold_all80 if n not in base and n not in pool], 3)
        picked = sorted(base + extra)
    for n in picked:
        used[n] = used.get(n, 0) + 1
    singles.append(picked)

print("\n=== 10注选十单式 ===")
for i, s in enumerate(singles, 1):
    print(f"单式{i:02d}: {' '.join(f'{n:02d}' for n in s)}")

# 3注选八胆拖：胆=池内最冷，拖=次冷，注数=C(拖数,8-胆数)
from math import comb
dantuo = [
    (2, pool_cold[0:2], pool_cold[2:10]),    # 2胆8拖 = C(8,6)=28注
    (2, pool_cold[10:12], pool_cold[12:19]), # 2胆7拖 = C(7,6)=7注
    (3, pool_cold[16:19], pool_cold[19:25]), # 3胆6拖 = C(6,5)=6注
]
print("\n=== 3注选八胆拖 ===")
for i, (d, dans, tuos) in enumerate(dantuo, 1):
    combos = comb(len(tuos), 8 - d)
    print(f"胆拖{i}: 胆{' '.join(f'{n:02d}' for n in dans)} + 拖{' '.join(f'{n:02d}' for n in tuos)}  => {combos}注, {combos*2}元")

out = {
    "target_period": target_period,
    "base_period": latest_period,
    "pool": pool,
    "miss_top_pool": [[n, miss[n]] for n in pool_cold[:20]],
    "singles": singles,
    "dantuo": [{"dan": d, "tuo": t} for _, d, t in dantuo],
}
Path("storage/outputs").mkdir(parents=True, exist_ok=True)
Path(f"storage/outputs/unpopular_picks_{target_period}.json").write_text(
    json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8")
print(f"\n已存: data/storage/outputs/unpopular_picks_{target_period}.json")  # 相对 data/ 即 storage/outputs
