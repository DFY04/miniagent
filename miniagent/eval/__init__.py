"""P12 · 评测（eval）—— 跑用例 → 打分 → 出报告。

    load_cases(path)                  读 .jsonl 用例
    score(answer, expected, scorer)   判一道题对错
    run_eval(agent_factory, cases)    跑全部用例，收指标
    write_report(result, path)        出 report.md

    BFCLEvaluationTool                BFCL 一键评估（MiniAgent 版）
    gaia                               GAIA：QEM + 分级指标
    judge                              LLM Judge：1-5 分
    win_rate                           Win Rate：两两对比
    human_review                       人工验证（终端交互）

★ 这个包只负责"量"，不负责"改"。改是 P13 的事。
"""
from miniagent.eval.harness import load_cases, run_eval, score, write_report
from miniagent.eval.bfcl_tool import BFCLEvaluationTool

# 子模块（gaia / judge / win_rate / human_review）不在这里 import：
# 否则 `python -m miniagent.eval.gaia` 会触发 runpy 的 "already imported" 警告。
# 用的时候直接 `from miniagent.eval import gaia` 即可（Python 会按需加载）。

__all__ = ['load_cases', 'score', 'run_eval', 'write_report',
           'BFCLEvaluationTool']
