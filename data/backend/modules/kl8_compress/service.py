# -*- coding: utf-8 -*-
"""KL8 复式大底极限减码器 · 服务层
读全站历史开奖 -> 调 engine 打分 -> 进程内短缓存（同一参数 10 分钟内复用）。
"""
from __future__ import annotations

import re
import threading
import time
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence

from backend.utils.paths import get_project_root
from backend.modules.kl8_compress import engine

_HISTORY_REL = Path("storage") / "raw" / "kl8_history_final.txt"
_CACHE_TTL_SECONDS = 600
_CACHE_MAX = 48

_lock = threading.Lock()
_draw_cache: Dict[str, Any] = {"key": None, "draws": []}
_result_cache: Dict[str, Dict[str, Any]] = {}


def history_path() -> Path:
    return Path(get_project_root()) / _HISTORY_REL


def load_draws(force: bool = False) -> List[Dict[str, Any]]:
    """按时间升序返回 [{period,date,numbers}]；文件未变则复用解析结果。"""
    path = history_path()
    try:
        st = path.stat()
    except FileNotFoundError:
        raise ValueError(f"历史开奖文件不存在: {path}")
    key = f"{st.st_mtime_ns}:{st.st_size}"
    with _lock:
        if not force and _draw_cache["key"] == key and _draw_cache["draws"]:
            return _draw_cache["draws"]
    draws: List[Dict[str, Any]] = []
    with path.open("r", encoding="utf-8", errors="ignore") as f:
        for line in f:
            m = re.search(r"date:([^,]+),period:(\d+),numbers:([0-9-]+)", line.strip())
            if not m:
                continue
            try:
                nums = sorted({int(x) for x in m.group(3).split("-") if x.strip()})
            except ValueError:
                continue
            if len(nums) != 20:
                continue
            draws.append({"period": m.group(2), "date": m.group(1), "numbers": nums})
    draws.sort(key=lambda d: int(d["period"]))
    with _lock:
        _draw_cache["key"] = key
        _draw_cache["draws"] = draws
    return draws


def _latest_info(draws: Sequence[Dict[str, Any]]) -> Dict[str, Any]:
    last = draws[-1]
    try:
        target = str(int(last["period"]) + 1)
    except ValueError:
        target = ""
    return {
        "latest_period": last["period"],
        "latest_date": last.get("date", ""),
        "latest_numbers": sorted(int(x) for x in last["numbers"]),
        "period": target,
        "history_periods": len(draws),
    }


def catalog() -> Dict[str, Any]:
    draws = load_draws()
    if not draws:
        raise ValueError("历史开奖为空，无法初始化减码器")
    info = _latest_info(draws)
    recent = []
    for d in draws[-5:]:
        recent.append({"period": d["period"], "date": d.get("date", ""),
                       "numbers": sorted(int(x) for x in d["numbers"])})
    recent.reverse()
    return {
        "status": "ok",
        **info,
        "rules": engine.rule_catalog(),
        "recent_draws": recent,
        "defaults": {"keep": 8, "rule": engine.DEFAULT_RULE,
                     "backtest_periods": engine.DEFAULT_BACKTEST_PERIODS},
        "limits": {"min_pool": engine.MIN_POOL, "max_pool": engine.MAX_POOL,
                   "min_keep": 1, "max_backtest_periods": engine.MAX_BACKTEST_PERIODS},
        "notes": [
            "大底 2~15 码；保留码数必须小于大底码数。",
            "所有指标只用该期之前的历史，逐期滚动回测，不偷看未来。",
            "压缩只改变覆盖结构，不改变每个号码 25% 的开出概率。",
        ],
    }


def _cache_key(info: Dict[str, Any], pool: Sequence[int], keep: int, rule: str,
               backtest_periods: int) -> str:
    return "|".join([str(info["latest_period"]), ",".join(str(n) for n in pool),
                     str(keep), rule, str(backtest_periods)])


def compress(pool: Sequence[Any], keep: int, rule: str = engine.DEFAULT_RULE,
             backtest_periods: int = engine.DEFAULT_BACKTEST_PERIODS) -> Dict[str, Any]:
    draws = load_draws()
    info = _latest_info(draws)
    normalized = engine.normalize_pool(pool)
    key = _cache_key(info, normalized, int(keep), rule, int(backtest_periods))
    now = time.time()
    with _lock:
        hit = _result_cache.get(key)
        if hit and now - hit["at"] < _CACHE_TTL_SECONDS:
            out = dict(hit["value"])
            out["cached"] = True
            return out
    result = engine.compute(draws, normalized, int(keep), rule, int(backtest_periods))
    result["cached"] = False
    with _lock:
        if len(_result_cache) >= _CACHE_MAX:
            oldest = min(_result_cache.items(), key=lambda kv: kv[1]["at"])[0]
            _result_cache.pop(oldest, None)
        _result_cache[key] = {"at": now, "value": result}
    return result
