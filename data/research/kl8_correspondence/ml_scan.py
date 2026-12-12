# -*- coding: utf-8 -*-
"""快乐8 全量 ML/序列模型扫描（walk-forward）
目标：对每期 t，用 t 及之前的历史预测第 t+1 期 80 个号码是否出现（20/80）。
基线：随机 0.25、近 50 期频率；模型：LGBM、逻辑回归、LSTM。
评估：每期 AUC、Top20 命中（20 个真实号里有几个进模型 Top20，随机期望 5）、LogLoss。
"""
import json, math, time, os
import scipy.stats as st
import numpy as np
from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import roc_auc_score, log_loss

HERE = os.path.dirname(os.path.abspath(__file__))
DATA = HERE.rsplit('/', 2)[0] + '/../storage/raw/kl8_history_final.txt'
DATA = 'D:/project/Python-Project/data/storage/raw/kl8_history_final.txt'


def load():
    draws = []
    with open(DATA, encoding='utf-8') as f:
        for line in f:
            line = line.strip()
            if not line or 'numbers' not in line:
                continue
            nums = line.split('numbers:')[1]
            arr = sorted(int(x) for x in nums.replace(' ', '').split('-') if x)
            if len(arr) == 20:
                draws.append(arr)
    return np.array(draws, dtype=np.int32)


def build_features(Y):
    """Y: (n,80) bool. 返回 (rows, feats) 对齐：第 t 行块预测第 t+1 期，t 从 9 到 n-2."""
    n = len(Y)
    Yf = Y.astype(np.float32)
    csum = np.vstack([np.zeros(80), np.cumsum(Yf, axis=0)])  # csum[i]=前 i 期计数
    rows, feats = [], []
    tails = np.arange(1, 81) % 10
    roads = np.arange(1, 81) % 3
    for t in range(9, n - 1):
        hist = Yf[:t + 1]
        f = []
        # 每号特征
        per = np.zeros((80, 8), dtype=np.float32)
        per[:, 0] = np.arange(1, 81) / 80.0
        for wi, w in enumerate((5, 10, 20, 50, 100)):
            per[:, 1 + wi] = (csum[t + 1] - csum[max(0, t + 1 - w)]) / float(w)
        # gap = t - 最近出现期
        last_idx = np.full(80, -100, dtype=np.int64)
        for i in range(t, -1, -1):
            m = hist[i] > 0
            last_idx[m & (last_idx < 0)] = i
            if (last_idx >= 0).all():
                break
        per[:, 6] = np.clip((t - last_idx) / 100.0, 0, 1)
        per[:, 7] = hist.sum(0) / float(t + 1)
        rows.extend([t] * 80)
        feats.append(per)
    # 全局/上下文特征按 t 块拼进去
    out = np.vstack(feats)
    glob = np.zeros((len(feats), 80, 6), dtype=np.float32)
    for bi, t in enumerate(range(9, n - 1)):
        last = Y[t]
        s = float(np.where(last, np.arange(1, 81), 0).sum())
        cnt = int(last.sum())
        span = float(np.where(last, np.arange(1, 81), 0).max() - np.where(last, np.arange(1, 81), 0)[last].min()) if cnt else 0.0
        tail_big = sum(1 for v in np.where(last)[0] + 1 if v % 10 >= 5)
        odd = sum(1 for v in np.where(last)[0] + 1 if v % 2)
        rep = int((last & Y[t - 1]).sum()) if t >= 1 else 0
        ctx = np.array([s / 810.0, span / 80.0, tail_big / 20.0, odd / 20.0, rep / 20.0, cnt / 20.0], dtype=np.float32)
        glob[bi][:, :] = ctx
    out = np.hstack([out, glob.reshape(-1, 6)])
    # 上下文交互：涉及上期号码的特征（同尾、邻近、在上期）
    inter = np.zeros((out.shape[0], 5), dtype=np.float32)
    ci = 0
    for bi, t in enumerate(range(9, n - 1)):
        last_tail = np.array([1 if (j + 1) % 10 in set((np.where(Y[t])[0] + 1) % 10) else 0 for j in range(80)], dtype=np.float32)
        last_near = np.array([sum(1 for m in np.where(Y[t])[0] + 1 if abs(m - (j + 1)) <= 3) / 6.0 for j in range(80)], dtype=np.float32)
        last_road = np.array([1 if (j + 1) % 3 in set((np.where(Y[t])[0] + 1) % 3) else 0 for j in range(80)], dtype=np.float32)
        same_tail = np.array([sum(1 for m in np.where(Y[t])[0] + 1 if m % 10 == (j + 1) % 10) / 2.0 for j in range(80)], dtype=np.float32)
        in_last = Y[t].astype(np.float32)
        for j in range(80):
            inter[ci + j] = [last_tail[j], last_near[j], last_road[j], same_tail[j], in_last[j]]
        ci += 80
    out = np.hstack([out, inter])
    return np.array(rows), out


def topk_recall(score, actual, k=20):
    order = np.argsort(-score)[:k]
    return int(actual[order].sum())


def main():
    y = load()
    n = len(y)
    print('draws', n, 'period first/last', flush=True)
    Y = np.zeros((n, 80), dtype=bool)
    for i, d in enumerate(y):
        Y[i, d - 1] = True
    t0 = time.time()
    rows, F = build_features(Y)
    print('features', F.shape, '%.1fs' % (time.time() - t0), flush=True)
    # 行索引 t -> 该 t 行块预测 t+1
    block = {t: slice(i * 80, (i + 1) * 80) for i, t in enumerate(range(9, n - 1))}
    start, step = 1500, 25
    test_ts = list(range(start, n - 1))
    res = {m: {'auc': [], 'rec': [], 'll': []} for m in ('lgb', 'logit', 'freq')}
    base_ll, base_rec = [], []
    t0 = time.time()
    for i, t in enumerate(test_ts):
        if i % step == 0 or i == 0:
            tr_ts = [s for s in range(9, t)]
            tr_rows = np.concatenate([np.arange(block[s].start, block[s].stop) for s in tr_ts])
            tr_y = np.concatenate([Y[s + 1] for s in tr_ts])
            Xtr = F[tr_rows]
            models = {}
            models['lgb'] = HistGradientBoostingClassifier(max_iter=120, learning_rate=0.05, max_depth=6,
                                                           min_samples_leaf=200, random_state=0, early_stopping=False)
            models['lgb'].fit(Xtr, tr_y.astype(int))
            models['logit'] = LogisticRegression(max_iter=200)
            models['logit'].fit(Xtr, tr_y.astype(int))
        te_rows = np.arange(block[t].start, block[t].stop)
        Xte = F[te_rows]
        actual = Y[t + 1]
        freq = Xte[:, 6]  # 近50期频率(索引1+4)
        scores = {'lgb': models['lgb'].predict_proba(Xte)[:, 1],
                  'logit': models['logit'].predict_proba(Xte)[:, 1],
                  'freq': Xte[:, 6]}
        for m, sc in scores.items():
            res[m]['auc'].append(roc_auc_score(actual, sc))
            res[m]['rec'].append(topk_recall(sc, actual.astype(int)))
            p = np.clip(sc, 1e-6, 1 - 1e-6)
            res[m]['ll'].append(log_loss(actual, p, labels=[0, 1]))
        base_ll.append(log_loss(actual, np.full(80, 0.25), labels=[0, 1]))
        if (i + 1) % 100 == 0:
            print('tested', i + 1, '%.0fs' % (time.time() - t0), flush=True)
    out = {'n_draws': int(n), 'test_draws': len(test_ts), 'test_periods': [int(test_ts[0]), int(test_ts[-1])],
           'random_baseline': {'auc': 0.5, 'top20_recall': 5.0, 'logloss': float(np.mean(base_ll))}}
    for m in res:
        out[m] = {'auc_mean': float(np.mean(res[m]['auc'])), 'auc_std': float(np.std(res[m]['auc'])),
                  'top20_recall_mean': float(np.mean(res[m]['rec'])), 'top20_lift_vs_random': float(np.mean(res[m]['rec']) / 5.0),
                  'logloss_mean': float(np.mean(res[m]['ll']))}
    for m in res:
        t_auc, p_auc = st.ttest_1samp(res[m]['auc'], 0.5)
        t_rec, p_rec = st.ttest_1samp(res[m]['rec'], 5.0)
        out[m]['auc_ttest_vs_random'] = [float(t_auc), float(p_auc)]
        out[m]['rec_ttest_vs_random'] = [float(t_rec), float(p_rec)]
    d = np.array(res['lgb']['rec']) - np.array(res['freq']['rec'])
    t_d, p_d = st.ttest_1samp(d, 0.0)
    out['lgb_minus_freq'] = {'mean': float(d.mean()), 't': float(t_d), 'p': float(p_d)}
    print(json.dumps(out, ensure_ascii=False, indent=2), flush=True)
    json.dump(out, open(HERE + '/out/ml_scan.json', 'w', encoding='utf-8'), ensure_ascii=False, indent=2)


if __name__ == '__main__':
    main()