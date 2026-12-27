"""BFCL 指标：准确率 / 失败分类。"""
from __future__ import annotations

from typing import Any, Dict, List


class BFCLMetrics:
    def __init__(self, rows: List[Dict[str, Any]]):
        self.rows = rows

    def compute_metrics(self) -> Dict[str, Any]:
        total = len(self.rows)
        passed = sum(1 for r in self.rows if r.get("ok"))
        failures: Dict[str, int] = {}
        for r in self.rows:
            if not r.get("ok"):
                key = r.get("reason", "unknown")
                failures[key] = failures.get(key, 0) + 1
        return {
            "accuracy": round(passed / total, 4) if total else 0.0,
            "correct": passed,
            "total": total,
            "failures": failures,
        }
