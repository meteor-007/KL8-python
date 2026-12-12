# -*- coding: utf-8 -*-
"""快乐8 LSTM 序列扫描（walk-forward）：用最近12期80维出现向量预测下一期。"""
import json, time
import numpy as np
import torch
import torch.nn as nn
from sklearn.metrics import roc_auc_score, log_loss

DATA = 'D:/project/Python-Project/data/storage/raw/kl8_history_final.txt'
OUT = 'D:/project/Python-Project/data/research/kl8_correspondence/out/lstm_scan.json'


def load():
    draws = []
    with open(DATA, encoding='utf-8') as f:
        for line in f:
            if 'numbers:' not in line:
                continue
            arr = sorted(int(x) for x in line.split('numbers:')[1].replace(' ', '').split('-') if x)
            if len(arr) == 20:
                draws.append(arr)
    return np.array(draws, dtype=np.int32)


class Net(nn.Module):
    def __init__(self):
        super().__init__()
        self.lstm = nn.LSTM(80, 96, batch_first=True)
        self.fc = nn.Linear(96, 80)

    def forward(self, x):
        o, _ = self.lstm(x)
        return self.fc(o[:, -1])


def seq_batch(Y, idx, W):
    X = np.stack([Y[i - W:i] for i in idx]).astype(np.float32)
    return torch.from_numpy(X)


def main():
    y = load()
    n = len(y)
    Y = np.zeros((n, 80), dtype=np.float32)
    for i, d in enumerate(y):
        Y[i, d - 1] = 1
    W = 12
    torch.manual_seed(0)
    start, step = 1500, 100
    test_ts = list(range(start, n - 1))
    aucs, recs, lls = [], [], []
    t0 = time.time()
    for i, t in enumerate(test_ts):
        if i % step == 0:
            tr_idx = list(range(W, t))  # 预测第 s 期
            Xtr = seq_batch(Y, tr_idx, W)
            Ytr = torch.from_numpy(Y[tr_idx])
            net = Net()
            opt = torch.optim.Adam(net.parameters(), lr=1e-3)
            lossf = nn.BCEWithLogitsLoss()
            net.train()
            for ep in range(12):
                perm = torch.randperm(len(tr_idx))
                for b in range(0, len(perm), 256):
                    j = perm[b:b + 256]
                    opt.zero_grad()
                    loss = lossf(net(Xtr[j]), Ytr[j])
                    loss.backward()
                    opt.step()
            print('retrained at t=%d (%.0fs)' % (t, time.time() - t0), flush=True)
        net.eval()
        with torch.no_grad():
            x = torch.from_numpy(Y[t - W + 1:t + 1][None]).float()
            p = torch.sigmoid(net(x)).numpy().ravel()
        actual = Y[t + 1]
        aucs.append(roc_auc_score(actual, p))
        recs.append(int(actual[np.argsort(-p)[:20]].sum()))
        lls.append(log_loss(actual, np.clip(p, 1e-6, 1 - 1e-6), labels=[0, 1]))
    out = {'model': 'LSTM(80->96, W=12)', 'test_draws': len(test_ts),
           'auc_mean': float(np.mean(aucs)), 'auc_std': float(np.std(aucs)),
           'top20_recall_mean': float(np.mean(recs)), 'top20_lift_vs_random': float(np.mean(recs) / 5.0),
           'logloss_mean': float(np.mean(lls)),
           'random': {'auc': 0.5, 'top20_recall': 5.0}}
    print(json.dumps(out, ensure_ascii=False, indent=2), flush=True)
    json.dump(out, open(OUT, 'w', encoding='utf-8'), ensure_ascii=False, indent=2)


if __name__ == '__main__':
    main()