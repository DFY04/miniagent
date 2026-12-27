"""GAIA 一键评估工具（MiniAgent 版）。"""
from __future__ import annotations


class GAIAEvaluationTool:
    def __init__(self, data_dir: str = "data/gaia"):
        self.data_dir = data_dir

    def run(self, agent_factory, level: int = 1, max_samples: int = 5):
        from miniagent.eval.gaia import GAIADataset, run_gaia
        items = GAIADataset(data_dir=self.data_dir, level=level).load()
        return run_gaia(items[:max_samples], agent_factory=agent_factory)
