"""LLM Judge 工具（MiniAgent 版）。"""
from __future__ import annotations


class LLMJudgeTool:
    def run(self, llm, cases):
        from miniagent.eval.judge import run_judge
        return run_judge(llm, cases)
