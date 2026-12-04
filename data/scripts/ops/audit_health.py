# -*- coding: utf-8 -*-
"""数据健康审计 v2：同期多副本、模块级路径常量、派生数据新鲜度。只读。"""
import os, re, sys, glob, hashlib, collections

ROOT = r"C:\D-pan\Dpanqianyi\Python-Project\data"
SKIP_DIRS = {"__pycache__", ".git", "node_modules", ".pytest_cache", "obsidian_note"}
PERIOD_RE = re.compile(r"-(\d{7})期-")
DATE_RE = re.compile(r"^(20\d{6})-")


def md5(p):
    h = hashlib.md5()
    with open(p, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


period_files = collections.defaultdict(list)
for dp, dn, fn in os.walk(ROOT):
    dn[:] = [d for d in dn if d not in SKIP_DIRS]
    for f in fn:
        if f.endswith(".xlsx"):
            m = PERIOD_RE.search(f)
            if m:
                period_files[m.group(1)].append(os.path.join(dp, f))

conflict = {}
for p, files in period_files.items():
    sigs = collections.defaultdict(list)
    for f in files:
        try:
            sigs[md5(f)].append(os.path.relpath(f, ROOT))
        except OSError:
            pass
    if len(sigs) > 1:
        conflict[p] = sigs

print("== A 同期多副本（期号相同、内容不同） ==")
print(f"xlsx 期间总数 {len(period_files)}，存在内容冲突的期号 {len(conflict)}")
by_pair = collections.Counter()
for p, sigs in conflict.items():
    dirs = tuple(sorted({os.path.dirname(v[0]).replace("\\", "/") for v in sigs.values()}))
    by_pair[dirs] += 1
for dirs, n in by_pair.most_common():
    print(f"  {n:3d} 期  {' VS '.join(dirs)}")
for p in sorted(conflict)[:6]:
    detail = " | ".join(f"{len(v)}份@{os.path.dirname(v[0])}" for v in conflict[p].values())
    print(f"    例 {p}: {detail}")

print("\n== B 模块级路径常量（data_path 解析后不存在） ==")
sys.path.insert(0, ROOT)
sys.path.insert(1, os.path.join(ROOT, "backend"))
from utils.paths import data_path  # noqa: E402
pat = re.compile(r"^([A-Z][A-Z0-9_]*)\s*=\s*os\.path\.join\((.+)$")
missing = []
for dp, dn, fn in os.walk(os.path.join(ROOT, "backend")):
    dn[:] = [d for d in dn if d not in SKIP_DIRS and d != "legacy"]
    for f in fn:
        if not f.endswith(".py"):
            continue
        path = os.path.join(dp, f)
        for i, line in enumerate(open(path, encoding="utf-8", errors="ignore").read().splitlines(), 1):
            m = pat.match(line.strip())
            if not m:
                continue
            lit = re.findall(r"['\"]([^'\"]+)['\"]", m.group(2))
            if not lit:
                continue
            name = lit[-1]
            if not re.search(r"[\u4e00-\u9fff]", name) or "/" in name or "\\" in name:
                continue
            resolved = data_path(name)
            if not os.path.exists(resolved):
                missing.append(f"{os.path.relpath(path, ROOT)}:{i} {m.group(1)}={name!r} -> {resolved}")
print(f"不存在 {len(missing)} 条")
for b in missing:
    print("  " + b)

print("\n== C 新鲜度 ==")
hist = os.path.join(ROOT, "storage", "raw", "kl8_history_final.txt")
if os.path.exists(hist):
    lines = [l for l in open(hist, encoding="utf-8", errors="ignore").read().splitlines() if l.strip()]
    allp = sorted(set(re.findall(r"(20\d{2})0?(\d{3})", " ".join(lines[-2000:]))))
    print(f"history 行数 {len(lines)}，首行: {lines[0][:40]}")
    print(f"history 末行: {lines[-1][:40]}")
    nums = [m for l in lines[-5:] for m in [PERIOD_RE.search(l)]]
    print(f"末5行含 -期- 格式 {len(nums)} 个")


def maxp(d):
    ps = [PERIOD_RE.search(os.path.basename(f)).group(1)
          for f in glob.glob(os.path.join(d, "*.xlsx")) if PERIOD_RE.search(os.path.basename(f))]
    return (min(ps), max(ps), len(ps)) if ps else None


for d in ["archive/historical_stats", "archive/backup/hot_numbers", "backend/archive/historical_stats"]:
    full = os.path.join(ROOT, d)
    if os.path.isdir(full):
        print(f"  {d}: {maxp(full)}")
import time
for f in ["storage/raw/daily_points.txt", "storage/cache/daily_points.txt"]:
    p = os.path.join(ROOT, f)
    if os.path.exists(p):
        print(f"  {f}: mtime={time.strftime('%Y-%m-%d %H:%M', time.localtime(os.path.getmtime(p)))} size={os.path.getsize(p)}")