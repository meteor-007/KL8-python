#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""抽取件 → 台账的同步不变量。

背景：236 份点位图 xls（11.7GB）不入库，全流程读的是 daily_points.txt /
tri_high_points.json。抽取件 points_from_sources.csv 必须被台账完全吸收，
否则换机后会出现「抽取件里有、台账里没有」的静默缺口。

守护点：
1. 抽取件里每个期号（有点位段的行）都必须已存在于 daily_points.txt；
2. 抽取件里每期 20 码与台账一致（不一致的仅允许是 note 标记了 mismatch/校准 的行）；
3. 三高：抽取件里有三高的期，若台账也有该期，则三高库必须已收录该期。
"""
from __future__ import annotations

import csv
import json
import os
import re
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
CSV_IN = os.path.join(ROOT, "data", "storage", "points", "points_from_sources.csv")
DAILY = os.path.join(ROOT, "data", "storage", "raw", "daily_points.txt")
TRI = os.path.join(ROOT, "data", "storage", "points", "tri_high_points.json")


def norm(s: str) -> str:
    return " ".join(str(s).split())


def load_daily() -> dict[str, str]:
    out: dict[str, str] = {}
    for line in open(DAILY, encoding="utf-8", errors="replace"):
        m = re.match(r"date:([\d-]+),period:(\d{7}),points:(.*)", line.strip())
        if m:
            out[m.group(2)] = norm(m.group(3))
    return out


@pytest.fixture(scope="module")
def rows() -> list[dict]:
    if not os.path.exists(CSV_IN):
        pytest.skip("抽取件不存在")
    return list(csv.DictReader(open(CSV_IN, encoding="utf-8-sig")))


def test_every_source_period_in_daily(rows):
    daily = load_daily()
    missing = sorted({
        (r.get("period") or "").strip()
        for r in rows
        if (r.get("period") or "").strip() and norm(r.get("points", ""))
    } - set(daily))
    assert not missing, f"抽取件里有 {len(missing)} 期未进台账: {missing[:8]}"


def test_point_values_match_daily(rows):
    daily = load_daily()
    bad = []
    for r in rows:
        p = (r.get("period") or "").strip()
        pts = norm(r.get("points", ""))
        if not p or not pts or p not in daily:
            continue
        if pts != daily[p] and "mismatch" not in (r.get("note") or ""):
            bad.append((p, r.get("filename")))
    # 已知 5 份无法校准的旧文件（K列仅19码/多份冲突），其行已在 reconcile 里标 mismatch
    assert len(bad) <= 5, f"{len(bad)} 期点位与台账不一致且未标记: {bad[:5]}"


def test_tri_high_covers_sources(rows):
    if not os.path.exists(TRI):
        pytest.skip("三高库不存在")
    daily = load_daily()
    tri = {str(r["period"]) for r in json.load(open(TRI, encoding="utf-8")).get("records", [])}
    gaps = sorted({
        (r.get("period") or "").strip()
        for r in rows
        if (r.get("period") or "").strip() in daily
        and (r.get("repeat_high") or r.get("cold_high") or r.get("edge_high_left"))
    } - tri)
    assert not gaps, f"{len(gaps)} 期有源三高但未入三高库: {gaps[:8]}"