"""Win Rate 工具（MiniAgent 版）。"""
from __future__ import annotations


class WinRateTool:
    def run(self, llm, cases):
        from miniagent.eval.win_rate import run_win_rate
        return run_win_rate(llm, cases)
