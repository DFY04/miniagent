"""GAIA 指标：QEM / 分级准确率 / 难度下降率。"""
from __future__ import annotations

from typing import Any, Dict


class GAIAMetrics:
    def __init__(self, result):
        self.result = result

    def compute_metrics(self) -> Dict[str, Any]:
        r = self.result
        return {
            "exact_match_rate": r.exact_match_rate,
            "partial_match_rate": r.partial_match_rate,
            "by_level": r.by_level,
            "drop_rate_1_2": r.drop_rate_1_2,
            "drop_rate_2_3": r.drop_rate_2_3,
            "total": r.total,
            "correct": r.correct,
        }
