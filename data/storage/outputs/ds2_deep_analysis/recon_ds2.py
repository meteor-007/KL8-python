# -*- coding: utf-8 -*-
"""数据源2 侦察脚本：搞清数据结构、码数、命中定义、期数覆盖"""
import os, sys, collections, json

_PROJ = r"C:\D-pan\Dpanqianyi\Python-Project\data"
_BACKEND = os.path.join(_PROJ, "backend")
for p in (_BACKEND, _PROJ):
    if p not in sys.path:
        sys.path.insert(0, p)

from core.excel_deep_mining_v2 import load_excel_full
from utils.history_loader import load_history

# 输出直写 UTF-8 文件, 绕开 PowerShell 重定向的 UTF-16 问题
_OUT_DIR = os.path.dirname(os.path.abspath(__file__))
_FH = open(os.path.join(_OUT_DIR, "recon_out.txt"), "w", encoding="utf-8")


class _Tee:
    def write(self, s):
        _FH.write(s)

    def flush(self):
        _FH.flush()


sys.stdout = _Tee()

print("=" * 78)
print("① 加载 Excel 全量记录 ...")
recs = load_excel_full()
print(f"   记录总数: {len(recs)}")
if recs:
    print(f"   单条样例: {recs[0]}")

print("\n" + "=" * 78)
print("② 字段分布")
if recs:
    for k in recs[0].keys():
        vals = collections.Counter(r.get(k) for r in recs)
        if len(vals) <= 12:
            print(f"   {k:12s}: {dict(vals)}")
        else:
            numv = [v for v in vals if isinstance(v, (int, float)) and not isinstance(v, bool)]
            rng = f" min={min(numv)} max={max(numv)}" if numv else ""
            print(f"   {k:12s}: {len(vals)} 个不同值{rng}")

print("\n" + "=" * 78)
print("③ 按期号 × dtype 统计")
by_iss = collections.defaultdict(lambda: collections.defaultdict(list))
for r in recs:
    by_iss[r["issue"]][r["dtype"]].append(r)

issues = sorted(by_iss.keys(), key=lambda x: int(x))
print(f"   期号数: {len(issues)}   范围: {issues[0]} ~ {issues[-1]}")

n1 = [len(by_iss[i][1]) for i in issues if by_iss[i].get(1)]
n2 = [len(by_iss[i][2]) for i in issues if by_iss[i].get(2)]
print(f"   dtype=1 每期记录数: n={len(n1)} min={min(n1)} max={max(n1)} mean={sum(n1)/len(n1):.1f}")
print(f"   dtype=2 每期记录数: n={len(n2)} min={min(n2)} max={max(n2)} mean={sum(n2)/len(n2):.1f}")

print("\n   最近 8 期 dtype=2 的明细:")
for i in issues[-8:]:
    d2 = by_iss[i].get(2, [])
    nums = sorted(set(r["num"] for r in d2))
    wins = sorted(set(r["num"] for r in d2 if r["is_win"]))
    blocks = collections.Counter(r["block"] for r in d2)
    print(f"     {i}: 记录={len(d2):3d} 去重号={len(nums):3d} 命中号={len(wins):3d} "
          f"block分布={dict(sorted(blocks.items()))}")
    print(f"            号码: {nums}")
    if wins:
        print(f"            命中: {wins}")

print("\n" + "=" * 78)
print("④ 开奖历史库")
hist = load_history()
print(f"   期数: {len(hist)}")
if hist:
    print(f"   最新: {hist[0]['issue']}  号码({len(hist[0]['numbers'])}): {sorted(hist[0]['numbers'])}")
    print(f"   最老: {hist[-1]['issue']}  号码: {sorted(hist[-1]['numbers'])}")
    hist_iss = set(h["issue"] for h in hist)
    print(f"   与 Excel 期号交集: {len(set(issues) & hist_iss)}")
    only_excel = sorted(set(issues) - hist_iss, key=int)
    print(f"   仅Excel有(无开奖): {len(only_excel)} -> {only_excel[:10]}{'...' if len(only_excel)>10 else ''}")

print("\n" + "=" * 78)
print("⑤ 单期完整结构样例 (最新一期, dtype=2, 前 20 条)")
if issues:
    d2 = by_iss[issues[-1]].get(2, [])
    for r in d2[:20]:
        print(f"   block={r['block']} side={r['side']:5s} row={r.get('row')} col={r.get('col')} "
              f"num={r['num']:2d} win={r['is_win']} point={r['is_point']} star={r['is_star']}")

print("\n" + "=" * 78)
print("⑥ 落盘结构化数据供后续分析")
out_dir = _OUT_DIR
with open(os.path.join(out_dir, "raw_records.json"), "w", encoding="utf-8") as f:
    json.dump(recs, f, ensure_ascii=False)
print(f"   -> {os.path.join(out_dir, 'raw_records.json')}")
_FH.flush()
_FH.close()
