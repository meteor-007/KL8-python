#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""热码统计去重：按内容签名判定冗余，冗余/损坏文件移入隔离区（可逆），并输出清单。
用法: python dedupe_hot_xlsx.py [--apply]
"""
import os, re, sys, glob, shutil, hashlib, zipfile, collections, csv, time

APPLY = "--apply" in sys.argv
PROJ = os.path.dirname(os.path.abspath(__file__))
os.chdir(PROJ)

QDIR = os.path.join("data", "archive", "_dedupe_quarantine_20261204")

# (目录, 优先级, 策略)  策略 keep=只动损坏; pruner=动损坏+冗余
ROOTS = [
    ("data/archive/historical_stats", 1, "keep"),
    ("data/archive/backup/hot_numbers", 2, "keep"),
    ("data/archive/storage_legacy/backup/hot_numbers", 3, "pruner"),
    ("data/archive/storage_legacy/raw/热码统计", 4, "pruner"),
    ("data/backend/archive/historical_stats", 5, "pruner"),
    ("data/validation/file", 6, "never"),
]


def rowsig(p):
    z = zipfile.ZipFile(p)
    shared = []
    try:
        ss = z.read('xl/sharedStrings.xml').decode('utf8', 'ignore')
        shared = [''.join(re.findall(r'<t[^>]*>(.*?)</t>', si, flags=re.S))
                  for si in re.findall(r'<si>(.*?)</si>', ss, flags=re.S)]
    except KeyError:
        pass
    h = hashlib.md5()
    for n in sorted(x for x in z.namelist() if x.startswith('xl/worksheets/')):
        xml = z.read(n).decode('utf8', 'ignore')
        for r in re.findall(r'<row[^>]*>(.*?)</row>', xml, flags=re.S):
            vals = []
            for c in re.findall(r'<c[^>]*?(?:/>|>.*?</c>)', r, flags=re.S):
                t = re.search(r't="([^"]+)"', c)
                v = re.search(r'<v>(.*?)</v>', c, flags=re.S)
                val = v.group(1) if v else ''
                if t and t.group(1) == 's' and val != '':
                    try:
                        val = shared[int(val)]
                    except Exception:
                        pass
                vals.append(val)
            h.update(('|'.join(vals) + '\n').encode('utf8'))
    return h.hexdigest()


def period_of(name):
    m = re.search(r'-(\d{7})期', name)
    return m.group(1) if m else None


files = []          # (path, dirIdx, priority, policy, period, sig|CORRUPT)
for idx, (d, prio, pol) in enumerate(ROOTS):
    for f in sorted(glob.glob(os.path.join(d, "*.xlsx"))):
        name = os.path.basename(f)
        per = period_of(name)
        try:
            sig = rowsig(f)
        except Exception:
            sig = "CORRUPT"
        files.append((f, idx, prio, pol, per, sig))

# 权威内容：每个期号按优先级取第一个有效版本，并记住该版本的持有文件（持有者永不移动）
canonical = {}
for f, idx, prio, pol, per, sig in sorted(files, key=lambda x: x[2]):
    if not per or sig == "CORRUPT" or pol == "never":
        continue
    canonical.setdefault(per, (sig, f))

plan_move, plan_keep, version_diff = [], [], []
corrupt_by_period = collections.defaultdict(list)
for f, idx, prio, pol, per, sig in files:
    if pol == "never":
        continue
    size = os.path.getsize(f)
    if sig == "CORRUPT":
        corrupt_by_period[per].append(f)
        plan_move.append((f, "CORRUPT", size))
    elif pol == "keep":
        plan_keep.append((f, "权威/备份保留", size))
    elif per and per in canonical and f == canonical[per][1]:
        plan_keep.append((f, "该期唯一有效副本，必须保留", size))
    elif per and per in canonical and sig == canonical[per][0]:
        plan_move.append((f, "冗余(与权威期同内容)", size))
    elif per and per in canonical and sig != canonical[per][0]:
        version_diff.append((f, per, size))
    else:
        plan_keep.append((f, "唯一内容保留", size))

# 损坏期号是否还有有效副本
no_valid = {p: fs for p, fs in corrupt_by_period.items()
            if not any(sig != "CORRUPT" and per == p for *_x, per, sig in files for _ in [0])}

# 重新准确计算
valid_periods = collections.Counter(per for f, idx, prio, pol, per, sig in files if sig != "CORRUPT" and per)
no_valid = {p: fs for p, fs in corrupt_by_period.items() if valid_periods[p] == 0}

print("=" * 70)
print(f"模式: {'执行(移动)' if APPLY else '预览(不改动)'}")
print(f"扫描 xlsx: {len(files)}  期号: {len(set(p for *_x, p, _s in [(a,b,c,d,e,g) for a,b,c,d,e,g in files]))}")
for idx, (d, prio, pol) in enumerate(ROOTS):
    sub = [x for x in files if x[1] == idx]
    mv = [x for x in sub if x[0] in {m[0] for m in plan_move}]
    print(f"  P{prio} {d}: 共{len(sub)} 移出{len(mv)} 保留{len(sub)-len(mv)}")
print(f"\n计划移出: {len(plan_move)} 个, {sum(s for *_x, s in plan_move)/1024/1024:.2f} MB")
print(f"其中损坏: {sum(1 for *_x, r, s in [(a,b,c) for a,b,c in plan_move] if r == 'CORRUPT')} 个")
print("\n损坏文件清单:")
for f, r, s in plan_move:
    if r == "CORRUPT":
        print("   ", f)
if no_valid:
    print("\n⚠ 这些期号在全库已无任何有效文件:")
    for p, fs in sorted(no_valid.items()):
        print(f"    {p}期  损坏副本{len(fs)}份")
if version_diff:
    print("\n保留但内容与权威不同（同期限多版本）:")
    for f, p, s in version_diff:
        print(f"    {p}期 {f}")
print("\n保留(唯一内容)样例:")
for f, r, s in plan_keep:
    if r.startswith("唯一"):
        print("   ", f)

if APPLY:
    os.makedirs(QDIR, exist_ok=True)
    ts = time.strftime("%Y%m%d_%H%M%S")
    man = os.path.join(QDIR, f"_manifest_{ts}.csv")
    with open(man, "w", newline="", encoding="utf-8-sig") as fh:
        w = csv.writer(fh)
        w.writerow(["原路径", "移出原因", "字节", "隔离后路径"])
        for f, reason, size in plan_move:
            dst = os.path.join(QDIR, f.replace("\\", "/"))
            os.makedirs(os.path.dirname(dst), exist_ok=True)
            shutil.move(f, dst)
            w.writerow([f, reason, size, dst])
    print(f"\n✅ 已移动 {len(plan_move)} 个文件到 {QDIR}")
    print(f"清单: {man}")
    print("确认无误后可整目录删除以释放空间。")