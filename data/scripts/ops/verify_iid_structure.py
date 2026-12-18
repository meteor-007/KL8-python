# -*- coding: utf-8 -*-
"""诊断：快乐8 开奖数据是否偏离 i.i.d.（超几何零假设）。

超几何分布描述"随机抽取 k 码时的命中分布"，它本身不含预测信息；
只有当真实数据偏离 i.i.d. 时，任何"因素 X"才可能有效。
本脚本做 5 项结构检验（全部只基于开奖历史）：
  A 单码频率均匀性（卡方 df=79）
  B 序列依赖：本期开出码在下一期再开出的条件概率
  C 热/冷因子：近10期高频 Top10 / 低频 Bottom10 的命中率
  D 相邻期重复号码数（vs 超几何均值 5.0）
  E 尾数分布均匀性（卡方 df=9）
"""
import math
import os
import re
import random
from collections import Counter

DATA = os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))
HIST = os.path.join(DATA, "storage", "raw", "kl8_history_final.txt")


def load():
    draws = {}
    for line in open(HIST, encoding="utf-8", errors="ignore"):
        m = re.search(r"period:(\d+),numbers:([\d-]+)", line)
        if m:
            nums = {int(x) for x in m.group(2).split("-") if x.isdigit()}
            if len(nums) == 20:
                draws[int(m.group(1))] = nums
    return [(p, draws[p]) for p in sorted(draws)]


def chi2_sf(x, df):
    """卡方上尾 p（Wilson–Hilferty 近似）"""
    if x <= 0:
        return 1.0
    z = ((x / df) ** (1 / 3) - (1 - 2 / (9 * df))) / math.sqrt(2 / (9 * df))
    return 0.5 * math.erfc(z / math.sqrt(2))


def ztest(h, n, p0=0.25):
    z = (h - n * p0) / math.sqrt(n * p0 * (1 - p0))
    return z, math.erfc(abs(z) / math.sqrt(2))


def main():
    rows = load()
    draws = [d for _, d in rows]
    N = len(draws)
    print(f"样本：{N} 期（{rows[0][0]}..{rows[-1][0]}），共 {N*20} 个开出号码")

    # A 单码频率
    cnt = Counter(c for d in draws for c in d)
    exp = N * 20 / 80
    x2 = sum((cnt.get(c, 0) - exp) ** 2 / exp for c in range(1, 81))
    pA = chi2_sf(x2, 79)
    mx = max(range(1, 81), key=lambda c: cnt.get(c, 0))
    mn = min(range(1, 81), key=lambda c: cnt.get(c, 0))
    print(f"\n[A] 单码频率均匀性：χ²={x2:.1f} df=79 p={pA:.3f}  期望{exp:.1f}次/码  "
          f"最多 {mx}({cnt[mx]}次) 最少 {mn}({cnt[mn]}次)  (最大值|z|={abs(cnt[mx]-exp)/math.sqrt(exp*(1-0.25)):.2f})")

    # B 序列依赖：本期码→下期再出
    h = n = 0
    for i in range(N - 1):
        cur, nxt = draws[i], draws[i + 1]
        h += len(cur & nxt)
        n += 20
    zB, pB = ztest(h, n)
    print(f"[B] 序列依赖 P(下期再出|本期开出)：{h}/{n} = {h/n:.2%}  (基线25%)  z={zB:.2f} p={pB:.3f}")

    # C 热/冷因子（近10期窗口，T 期只用 T-10..T-1）
    hot_h = hot_n = cold_h = cold_n = 0
    hot_per = []
    for i in range(10, N):
        win = Counter(c for d in draws[i - 10:i] for c in d)
        order = sorted(range(1, 81), key=lambda c: (-win.get(c, 0), c))
        hot = set(order[:10])
        cold = set(order[-10:])
        d = draws[i]
        hh = len(hot & d)
        hot_h += hh
        hot_n += 10
        cold_h += len(cold & d)
        cold_n += 10
        hot_per.append(hh)
    zH, pH = ztest(hot_h, hot_n)
    zC, pC = ztest(cold_h, cold_n)
    print(f"[C] 热号 Top10（近10期频次最高）：{hot_h}/{hot_n} = {hot_h/hot_n:.2%}  z={zH:.2f} p={pH:.3f}")
    print(f"    冷号 Bottom10（近10期频次最低）：{cold_h}/{cold_n} = {cold_h/cold_n:.2%}  z={zC:.2f} p={pC:.3f}")

    # D 相邻期重复数
    reps = [len(draws[i] & draws[i + 1]) for i in range(N - 1)]
    mean_rep = sum(reps) / len(reps)
    print(f"[D] 相邻期重复号码数：均值 {mean_rep:.2f} 码（超几何理论 5.00，5%~95% [1,9]）  分布={dict(sorted(Counter(reps).items()))}")

    # E 尾数分布
    tails = Counter(c % 10 for d in draws for c in d)
    expT = N * 20 / 10
    x2T = sum((tails.get(t, 0) - expT) ** 2 / expT for t in range(10))
    pE = chi2_sf(x2T, 9)
    print(f"[E] 尾数分布：χ²={x2T:.1f} df=9 p={pE:.3f}  " +
          " ".join(f"{t}:{tails.get(t,0)}" for t in range(10)))

    # F 汇总判定
    ps = {"A频率": pA, "B再出": pB, "C热号": pH, "C冷号": pC, "E尾数": pE}
    bad = {k: v for k, v in ps.items() if v < 0.05}
    print("\n[F] 判定：" + ("未发现偏离 i.i.d. 的结构（全部 p>0.05）→ 任何因素 X 都等价于随机选号"
                          if not bad else f"检出偏离项：{bad}（需多重检验校正后再看）"))


if __name__ == "__main__":
    main()
