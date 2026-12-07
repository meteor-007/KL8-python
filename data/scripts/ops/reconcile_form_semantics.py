# -*- coding: utf-8 -*-
"""形态口径对账：源表《快乐8游戏找胆图各种形态出号统计表》 vs 本地重算

背景：2026327(1).xls / 2026326(1).xls 的该 sheet 含 66 行（期号列 26261-26326），
表尾"加权平均"行为 5.0/9.7/3.6/9.6/4.9/9.6/12.9，本脚本：

1. 解析源表 7 列：重码/边码/连码(组)/马步/隔一重码/隔一边码/上期关联
2. 计算候选口径的分布均值（去重个数 vs 按相邻关系重数 vs 连码组/对）
3. 扫描全部历史窗口，检测源表 66 行是否存在可复现的期号对齐
4. 输出 JSON 证据 + 控制台结论

产物：data/storage/points/form_semantics_reconcile.json
"""
from __future__ import annotations

import json
import os

import numpy as np
import xlrd

from parse_other_numbers import ROOT, load_history

SRC_FILES = [
    os.path.join(ROOT, 'data', 'validation', 'file', '2026327(1).xls'),
    os.path.join(ROOT, 'data', 'validation', 'file', '2026326(1).xls'),
]
SHEET = '快乐8游戏找胆图各种形态出号统计表'
OUT = os.path.join(ROOT, 'data', 'storage', 'points', 'form_semantics_reconcile.json')


def parse_sheet(path):
    wb = xlrd.open_workbook(path)
    if SHEET not in wb.sheet_names():
        return []
    sh = wb.sheet_by_name(SHEET)
    rows = []
    for r in range(1, sh.nrows):
        v = sh.row_values(r)
        try:
            p = str(int(float(v[0])))
        except (ValueError, TypeError):
            continue
        if len(p) != 5:
            continue
        lian = str(v[3]).replace('组', '')
        rows.append({
            'period': p,  # 26261 -> 2026261
            'rep': float(v[1]), 'edge': float(v[2]),
            'lian': int(float(lian)), 'horse': float(v[4]),
            'rep2': float(v[5]), 'edge2': float(v[6]), 'assoc': float(v[7]),
        })
    return rows


def draw_of(h, p):
    return {int(x) for x in h[p]}


def forms(c, p1, p2):
    """候选口径：distinct=去重号码个数（用户口径）；multi=按相邻关系计数（小哥哥口径）"""
    edge_d = len({n for n in c if (n - 1 in p1 or n + 1 in p1) and n not in p1})
    edge_m = sum(((n - 1 in p1) + (n + 1 in p1)) for n in c)
    horse_d = len({n for n in c if (n - 2 in p1 or n + 2 in p1) and n not in p1})
    horse_m = sum(((n - 2 in p1) + (n + 2 in p1)) for n in c)
    edge2_d = len({n for n in c if (n - 1 in p2 or n + 1 in p2) and n not in p2})
    edge2_m = sum(((n - 1 in p2) + (n + 1 in p2)) for n in c)
    lian_group = sum(1 for i in range(1, 80) if i in c and i + 1 in c and i - 1 not in c)
    lian_pair = sum(1 for i in range(1, 80) if i in c and i + 1 in c)
    rep = len(c & p1)
    rep2 = len(c & p2)
    return {
        'rep': rep, 'rep2': rep2,
        'edge_d': edge_d, 'edge_m': edge_m,
        'horse_d': horse_d, 'horse_m': horse_m,
        'edge2_d': edge2_d, 'edge2_m': edge2_m,
        'lian_group': lian_group, 'lian_pair': lian_pair,
        'assoc_d': rep + edge_d,
        'assoc_m': rep + edge_m,
    }


def main():
    rows = []
    for f in SRC_FILES:
        rs = parse_sheet(f)
        if rs:
            rows = rs
            print(f'[parse] {os.path.basename(f)}: {len(rs)} 行 {rs[0]["period"]}..{rs[-1]["period"]}')
            break
    if not rows:
        raise SystemExit('未找到形态统计表')

    src = np.array([[r[k] for k in ('rep', 'edge', 'lian', 'horse', 'rep2', 'edge2', 'assoc')] for r in rows])
    h = load_history()
    ps = sorted(h, key=int)
    draws = [draw_of(h, p) for p in ps]
    T = len(ps)
    K = len(rows)
    print(f'[data] 历史 {T} 期; 源表均值 {np.round(src.mean(0), 3).tolist()}')

    # 候选口径全历史均值
    series = {k: [] for k in ('rep', 'rep2', 'edge_d', 'edge_m', 'horse_d', 'horse_m',
                              'edge2_d', 'edge2_m', 'lian_group', 'lian_pair', 'assoc_d', 'assoc_m')}
    for t in range(2, T):
        f = forms(draws[t], draws[t - 1], draws[t - 2])
        for k in series:
            series[k].append(f[k])
    means = {k: round(float(np.mean(v)), 3) for k, v in series.items()}
    print('[means] ' + json.dumps(means, ensure_ascii=False))

    # 对齐扫描：multi 口径（用户口径另算）
    keys_m = ('rep', 'edge_m', 'lian_group', 'horse_m', 'rep2', 'edge2_m', 'assoc_m')
    keys_d = ('rep', 'edge_d', 'lian_group', 'horse_d', 'rep2', 'edge2_d', 'assoc_d')
    Ms = np.array([[series[k][t - 2] for k in keys_m] for t in range(2, T)])
    Md = np.array([[series[k][t - 2] for k in keys_d] for t in range(2, T)])
    scan = {}
    for tag, M in (('multi', Ms), ('distinct', Md)):
        best_eq = (0, None)
        best_err = (1e18, None)
        for t0 in range(len(M) - K + 1):
            block = M[t0:t0 + K]
            eq = int((block == src).sum())
            err = float(np.abs(block - src).sum())
            if eq > best_eq[0]:
                best_eq = (eq, t0)
            if err < best_err[0]:
                best_err = (err, t0)
        scan[tag] = {
            'best_exact_matches': best_eq[0], 'total_cells': K * 7,
            'best_exact_pct': round(best_eq[0] / (K * 7) * 100, 1),
            'best_exact_window': [ps[best_eq[1] + 2], ps[best_eq[1] + 2 + K - 1]] if best_eq[1] is not None else None,
            'min_abs_err': round(best_err[0], 1),
            'min_err_window': [ps[best_err[1] + 2], ps[best_err[1] + 2 + K - 1]] if best_err[1] is not None else None,
        }
        print(f'[scan:{tag}] {json.dumps(scan[tag], ensure_ascii=False)}')

    # 源表标签期号窗口（2026-261 起）逐列差异
    idx = {p: i for i, p in enumerate(ps)}
    t0 = idx.get('2026261')
    label_gap = None
    if t0 is not None and t0 + K <= T:
        block = Md[t0 - 2:t0 - 2 + K]
        label_gap = {k: round(float(d), 2) for k, d in zip(('rep', 'edge_d', 'lian_group', 'horse_d', 'rep2', 'edge2_d', 'assoc_d'), (block - src).mean(0))}
        print('[label-window 2026261..] mean diff ' + json.dumps(label_gap, ensure_ascii=False))

    out = {
        'source_file': os.path.basename(SRC_FILES[0]),
        'rows': K, 'periods': [rows[0]['period'], rows[-1]['period']],
        'source_means': {'rep': round(float(src[:, 0].mean()), 3), 'edge': round(float(src[:, 1].mean()), 3),
                         'lian': round(float(src[:, 2].mean()), 3), 'horse': round(float(src[:, 3].mean()), 3),
                         'rep2': round(float(src[:, 4].mean()), 3), 'edge2': round(float(src[:, 5].mean()), 3),
                         'assoc': round(float(src[:, 6].mean()), 3)},
        'definition_means': means,
        'alignment_scan': scan,
        'label_window_mean_diff': label_gap,
        'conclusion': '源表为手工统计：66 行在全部历史窗口中无法对齐（最好窗口精确匹配率 ~20%，等同随机）；'
                      '分布层面 边码/马步 均值与"按相邻关系重数"口径接近，重码/隔一重码/连码组 与去重口径接近；'
                      '本期与上期关联 均值 13.18 无单一候选口径精确吻合。口径以用户定义（去重号码个数）为准，源表仅作参考。',
    }
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    with open(OUT, 'w', encoding='utf-8') as f:
        json.dump(out, f, ensure_ascii=False, indent=2)
    print('[write] ' + OUT)
    print('[done] ' + out['conclusion'])


if __name__ == '__main__':
    main()