# -*- coding: utf-8 -*-
"""JingleServiceMixin: methods extracted from QuantDataService"""
from __future__ import annotations

import os
import sys
import re
import json
import glob
import math
import logging
import collections
from datetime import datetime
from typing import Dict, List, Any, Optional

from backend.utils.paths import (
    get_cache_dir, get_outputs_dir, get_reports_dir, get_reviews_dir,
    get_project_root, data_path, get_storage_dir, _ensure_project_path,
)

logger = logging.getLogger("k8quant.service")


class JingleServiceMixin:
    def get_jingle_summary(self) -> Dict[str, Any]:
        """获取顺口溜口诀最新预测、触发明细与交叉风控"""
        try:
            from core.formula_jingle.jingle_engine import load_jingle_rules, predict_jingle
            from core.formula_jingle.jingle_cross_validator import cross_validate_jingle
            
            history = self.load_history(limit=50)
            draws = []
            for h in reversed(history):
                nums = sorted(list(h["numbers"]))
                if len(nums) == 20:
                    draws.append((int(h["period"]), h.get("date", ""), nums))
            rules, meta = load_jingle_rules()
            pred = predict_jingle(draws, rules)
            cross = cross_validate_jingle(pred.get("recommended_numbers", []), target_issue=pred.get("target_issue"))
            pred["cross_validation"] = cross
            pred["meta"] = meta
            rec = pred.get("recommended_numbers", [])
            pred["top3_gold"] = rec[:3]
            return pred
        except Exception as e:
            return {"status": "error", "message": str(e), "recommended_numbers": [], "top3_gold": [], "fired_details": []}

    def get_jingle_review(self, n: int = 30) -> Dict[str, Any]:
        """获取近 N 期顺口溜口诀对账复盘流水与分层指标"""
        try:
            from core.formula_jingle.jingle_engine import load_jingle_rules
            from core.formula_jingle.jingle_reviewer import review_jingle
            
            history = self.load_history(limit=n + 15)
            draws = []
            for h in reversed(history):
                nums = sorted(list(h["numbers"]))
                if len(nums) == 20:
                    draws.append((int(h["period"]), h.get("date", ""), nums))
            rules, meta = load_jingle_rules()
            val_end = int(str(meta.get("val_end_period", "2026210")))
            rev = review_jingle(draws, rules, n=n, sel_cut=val_end)
            return rev
        except Exception as e:
            return {"status": "error", "message": str(e), "pairs": [], "metrics": {}}

    def get_jingle_rules(self, kind: Optional[str] = None, keyword: Optional[str] = None) -> Dict[str, Any]:
        """获取 90 条精英口诀规则清单与元数据"""
        try:
            from core.formula_jingle.jingle_engine import load_jingle_rules
            rules, meta = load_jingle_rules()
            filtered = rules
            if kind:
                filtered = [r for r in filtered if r.get("kind") == kind]
            if keyword:
                kw = str(keyword).strip()
                filtered = [
                    r for r in filtered 
                    if kw in str(r.get("trigger", [])) or kw in str(r.get("predict", [])) or kw in str(r.get("rule_id", ""))
                ]
            return {
                "status": "ok",
                "total_count": len(rules),
                "filtered_count": len(filtered),
                "meta": meta,
                "rules": filtered
            }
        except Exception as e:
            return {"status": "error", "message": str(e), "rules": [], "total_count": 0}

    # ── 人工 60 条原文经验口诀（observation 观察轨，与 90 条挖掘轨并列展示）──
    def _load_jingle_draws(self, limit: int = 0) -> List[tuple]:
        """按升序返回 [(期号, 日期, 20码)]，limit=0 取全量（供自检回测）。"""
        rows = self.load_history(limit=limit)
        draws = []
        for h in reversed(rows):
            nums = sorted(list(h["numbers"]))
            if len(nums) == 20:
                draws.append((int(h["period"]), h.get("date", ""), nums))
        return draws

    def get_jingle_human_summary(self) -> Dict[str, Any]:
        """人工 60 条原文口诀：当期触发、推荐码、规则库与全量自检指标"""
        try:
            from core.formula_jingle.jingle_human import load_human_rules, predict_human

            draws = self._load_jingle_draws(0)
            key = (len(draws), draws[-1][0] if draws else 0)
            if getattr(self, "_jingle_human_cache_key", None) == key:
                return self._jingle_human_cache
            rules, path = load_human_rules()
            res = predict_human(draws, rules)
            res["rules"] = rules
            res["rule_path"] = path
            res["track"] = "human60"
            self._jingle_human_cache_key = key
            self._jingle_human_cache = res
            return res
        except Exception as e:
            return {"status": "error", "message": str(e), "rules": [],
                    "fired_details": [], "recommended_numbers": [], "top3": []}

    def get_jingle_human_review(self, n: int = 30) -> Dict[str, Any]:
        """人工 60 条原文口诀近 N 期对账复盘（无未来函数）"""
        try:
            from core.formula_jingle.jingle_human import load_human_rules, review_human

            rules, _ = load_human_rules()
            draws = self._load_jingle_draws(n + 5)
            return review_human(draws, rules, n=n)
        except Exception as e:
            return {"status": "error", "message": str(e), "pairs": [], "metrics": {}}

