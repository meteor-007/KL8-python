# -*- coding: utf-8 -*-
"""按「少人选」真实数据出票：10 注选十单式 + 3 注选八胆拖。

数据来源：scripts/ops/collect_selection_heat.py 生成的
storage/outputs/selection_heat_snapshot.json（乐彩网选号热度表+次数表）。
出票规则（确定性，可复跑）：
  单式：把合成最冷 20 码按冷度排序，取 10 个宽度 10 的环形窗口，每条窗口 10 码，
        第 t 条与第 t+10 条互补，20 码全覆盖、每个号码出现 5 次。
  胆拖：A=2胆8拖(28注56元) B=2胆7拖(7注14元) C=3胆6拖(6注12元)，
        胆取最冷，拖顺延，A/B 用完 20 码后 C 接下一档冷号。
用法：python scripts/ops/build_tickets_from_heat.py
"""
import json
import sys
from math import comb
from pathlib import Path

SNAP = Path("storage/outputs/selection_heat_snapshot.json")
OUT_DIR = Path("storage/outputs")


def main():
    if not SNAP.exists():
        print("缺快照，先跑 collect_selection_heat.py", file=sys.stderr)
        return 1
    d = json.loads(SNAP.read_text(encoding="utf-8"))
    pool = d["combined_top"]                     # 合成最冷 20 码（冷→更冷）
    rank = d["heat_rank"]
    rest = sorted([n for n in rank if n not in pool], key=lambda n: -rank[n])

    print(f"期号 {d['period']}  少人选池({len(pool)}): {' '.join(pool)}")

    singles = []
    for t in range(10):
        win = [pool[(t + k) % len(pool)] for k in range(10)]
        singles.append(sorted(win))

    print("\n=== 10 注选十单式（每注 10 码，20 码全覆盖） ===")
    for i, s in enumerate(singles, 1):
        print(f"单式{i:02d}: {' '.join(s)}")

    dantuo = [
        (2, pool[0:2], pool[2:10]),                 # 2胆8拖 → C(8,6)=28 注
        (2, pool[10:12], pool[12:19]),              # 2胆7拖 → C(7,6)=7 注
        (3, pool[19:20] + rest[0:2], rest[2:8]),    # 3胆6拖 → C(6,5)=6 注
    ]
    print("\n=== 3 注选八胆拖 ===")
    total = 0
    for i, (dn, dan, tuo) in enumerate(dantuo, 1):
        if len(tuo) < 8 - dn:
            print(f"胆拖{i}: 拖码不足，跳过", file=sys.stderr)
            return 1
        n = comb(len(tuo), 8 - dn)
        total += n
        print(f"胆拖{i}: 胆 {' '.join(dan)} + 拖 {' '.join(tuo)}  => {n}注, {n*2}元")
    print(f"\n合计 {total} 注，{total*2} 元")

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    out = OUT_DIR / f"unpopular_picks_{d['period']}.json"
    out.write_text(json.dumps({
        "period": d["period"],
        "source": "17500 选号热度表 + 选号次数表（模拟大数据）",
        "pool_cold20": pool,
        "singles": singles,
        "dantuo": [{"dan": a, "tuo": b, "notes": comb(len(b), 8 - n)} for n, a, b in dantuo],
        "total_notes": total,
    }, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"已存: {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())