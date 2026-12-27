"""P22 · Win Rate：两两对比，算 A 相对 B 的胜率。

════════════════════════════════════════════════════════════════════
【和 LLM Judge 的区别】

    LLM Judge：一条答案单独打 1-5 分（绝对分，容易虚高/漂移）。
    Win Rate：同一题给两份答案，让裁判选 A / B / tie（相对比较，更稳）。

【去位置偏差】

    裁判会偏袒"先看到"的那份。所以同一对答案跑两次：
        judge(question, A, B) 和 judge(question, B, A)
    两次结论一致才算数；不一致算 tie。

【指标】

    a_wins / b_wins / ties
    win_rate = a_wins / (a_wins + b_wins)   # tie 不计入分母
    tie_rate = ties / total
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence

from miniagent.core.message import Message

WIN_RATE_PROMPT = """你是严格的评审。同一道题有两个答案 A 和 B，请判断哪个更好。

题目：
{question}

{reference}
答案 A：
{answer_a}

答案 B：
{answer_b}

只输出一个词：A、B 或 TIE（不要解释、不要标点）。"""


def build_prompt(question: str, answer_a: str, answer_b: str,
                 reference: Optional[str] = None) -> str:
    ref = f"参考答案：\n{reference}\n" if reference else ""
    return WIN_RATE_PROMPT.format(question=question, answer_a=answer_a,
                                  answer_b=answer_b, reference=ref)


def parse_choice(text: str) -> str:
    """把裁判输出解析成 'A' / 'B' / 'TIE'；解析不出来按 TIE 处理。"""
    s = (text or "").strip().upper()
    if s in ("A", "B", "TIE"):
        return s
    match = re.search(r"\b(A|B|TIE)\b", s)
    return match.group(1) if match else "TIE"


def pairwise_judge(llm, question: str, answer_a: str, answer_b: str,
                   reference: Optional[str] = None) -> str:
    """单次裁判（不换位）。返回 'A' / 'B' / 'TIE'。"""
    reply = llm.chat([Message.user(
        build_prompt(question, answer_a, answer_b, reference))])
    return parse_choice(reply.content or "")


def compare_pair(llm, question: str, answer_a: str, answer_b: str,
                 reference: Optional[str] = None) -> Dict[str, Any]:
    """换位各评一次，减少位置偏差。

    Returns:
        {"winner": "A"|"B"|"TIE", "raw_ab": ..., "raw_ba": ...}
    """
    first = pairwise_judge(llm, question, answer_a, answer_b, reference)
    # 第二次把 A/B 位置对调；此时裁判说的 "A" 实际是原来的 B
    second = pairwise_judge(llm, question, answer_b, answer_a, reference)
    flipped = {"A": "B", "B": "A", "TIE": "TIE"}[second]
    winner = first if first == flipped else "TIE"
    return {"winner": winner, "raw_ab": first, "raw_ba": second}


def run_win_rate(llm, cases: Sequence[Dict[str, Any]],
                 verbose: bool = True) -> Dict[str, Any]:
    """批量两两对比。

    cases 每项：{"question": str, "answer_a": str, "answer_b": str, "reference"?: str}
    """
    rows = []
    a_wins = b_wins = ties = 0

    for i, case in enumerate(cases, 1):
        verdict = compare_pair(llm, case["question"],
                               case["answer_a"], case["answer_b"],
                               case.get("reference"))
        winner = verdict["winner"]
        if winner == "A":
            a_wins += 1
        elif winner == "B":
            b_wins += 1
        else:
            ties += 1
        rows.append({"index": i, **case, **verdict})
        if verbose:
            print(f"  [{i:>3}] winner={winner}  (ab={verdict['raw_ab']}, ba={verdict['raw_ba']})")

    total = len(rows)
    decided = a_wins + b_wins
    return {
        "total": total,
        "a_wins": a_wins,
        "b_wins": b_wins,
        "ties": ties,
        "win_rate": round(a_wins / decided, 4) if decided else 0.0,
        "tie_rate": round(ties / total, 4) if total else 0.0,
        "rows": rows,
    }


def write_report(result: Dict[str, Any], path: str | Path,
                 *, model: str = "") -> Path:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    lines = [
        "# Win Rate 评估报告（MiniAgent）",
        "",
        f"> 样本 {result['total']} 对　｜　裁判模型 `{model}`",
        "",
        "## 胜率",
        "",
        "| 指标 | 值 |",
        "|---|---|",
        f"| **A 胜率（tie 不计）** | **{result['win_rate']:.2%}** |",
        f"| A 胜 / B 胜 | {result['a_wins']} / {result['b_wins']} |",
        f"| 平局 | {result['ties']}（{result['tie_rate']:.2%}） |",
        "",
        "## 逐条明细（前 10 条）",
        "",
        "| # | 裁判(AB) | 裁判(BA) | 结论 |",
        "|---|---|---|---|",
    ]
    for row in result["rows"][:10]:
        lines.append(f"| {row['index']} | {row['raw_ab']} | {row['raw_ba']} | {row['winner']} |")
    path.write_text("\n".join(lines), encoding="utf-8")
    return path


def main(argv=None) -> int:
    from dotenv import load_dotenv
    load_dotenv()
    from miniagent.llm import LLMClient, build_llm_cfg

    p = argparse.ArgumentParser(description="Win Rate × MiniAgent")
    p.add_argument("--input", required=True,
                   help="JSONL：每行 {question, answer_a, answer_b, reference?}")
    p.add_argument("--model", default="qwen-plus")
    p.add_argument("--provider", default="dashscope", choices=("dashscope", "deepseek"))
    p.add_argument("--report", default="evaluation_reports/win_rate_report.md")
    args = p.parse_args(argv)

    cases = [json.loads(line) for line in Path(args.input).read_text(encoding="utf-8").splitlines() if line.strip()]
    llm = LLMClient(build_llm_cfg(model=args.model, provider=args.provider))
    result = run_win_rate(llm, cases)
    path = write_report(result, args.report, model=args.model)
    print(f"\nA 胜率 {result['win_rate']:.2%}（tie {result['tie_rate']:.2%}）　报告：{path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
