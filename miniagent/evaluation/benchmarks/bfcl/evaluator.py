"""BFCL 评估器：用 MiniAgent 的 Agent 跑题并判分。"""
from __future__ import annotations

from typing import Any, Optional


class BFCLEvaluator:
    """HelloAgents `BFCLEvaluator` 的 MiniAgent 版本。

        evaluator = BFCLEvaluator(category="simple_python")
        results = evaluator.evaluate(agent_factory=lambda: Agent(llm=llm), max_samples=10)
    """

    def __init__(self, dataset=None, category: str = "simple_python",
                 evaluation_mode: str = "ast"):
        self.dataset = dataset
        self.category = category
        self.evaluation_mode = evaluation_mode

    def evaluate(self, agent=None, max_samples: Optional[int] = None,
                 *, agent_factory=None) -> dict:
        from miniagent.eval.bfcl_tool import BFCLEvaluationTool
        tool = BFCLEvaluationTool()
        return tool.run(agent=agent, agent_factory=agent_factory,
                        category=self.category,
                        max_samples=max_samples or 0,
                        run_official_eval=False)
