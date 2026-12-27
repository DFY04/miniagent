"""MiniAgent 评估包（对应 hello_agents/evaluation 的目录结构）。

真正的实现在 miniagent/eval/；这里按「基准 → 数据集/评估器/指标」的目录结构
做薄封装，方便照第十二章的顺序阅读，不重复实现。
"""
from .benchmarks.bfcl import BFCLDataset, BFCLEvaluator, BFCLMetrics
from .benchmarks.gaia import GAIADataset, run_gaia
from .benchmarks.data_generation import run_judge, run_win_rate

__all__ = [
    "BFCLDataset", "BFCLEvaluator", "BFCLMetrics",
    "GAIADataset", "run_gaia",
    "run_judge", "run_win_rate",
]
