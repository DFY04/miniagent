"""P21 · LLM Judge：用 LLM 当裁判给答案打分（1-5 分）。

════════════════════════════════════════════════════════════════════
【适用场景】

    没有唯一标准答案时（开放式问答、生成质量），没法用 QEM/准确率判。
    做法：把"题目 + 待评答案（+ 参考答案）"交给一个裁判模型，
    让它按固定维度打 1-5 分，最后取平均。

【三个维度】（可改）

    correctness   正确性：事实对不对
    completeness  完整性：该说的有没有说
    clarity       清晰度：结构、表达

【稳定性】

    · 温度用 0（MiniAgent 的 LLMClient 默认 0）；
    · 判分要求只输出 JSON，解析失败会重试一次；
    · 单条判分有随机性，报告里给出平均值 + 分布，而不是只看一条。
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence

from miniagent.core.message import Message

JUDGE_PROMPT = """你是严格的评审。请给下面这个答案打分。

评分维度（每项 1-5 分，5 最好）：
- correctness：事实/结论是否正确
- completeness：是否覆盖了问题的关键点
- clarity：结构是否清晰、表达是否易读

题目：
{question}

{reference}
待评答案：
{answer}

只输出一个 JSON 对象，不要解释、不要 markdown 围栏：
{{"correctness": 1-5, "completeness": 1-5, "clarity": 1-5, "reason": "一句话理由"}}"""

DIMENSIONS = ("correctness", "completeness", "clarity")


def build_prompt(question: str, answer: str, reference: Optional[str] = None) -> str:
    ref = f"参考答案：\n{reference}\n" if reference else ""
    return JUDGE_PROMPT.format(question=question, answer=answer, reference=ref)


def extract_json(text: str) -> Optional[Dict[str, Any]]:
    """从可能带解释/围栏的文本里抠出第一个 JSON 对象。"""
    if not text:
        return None
    fence = re.search(r"```(?:json)?\s*(.*?)```", text, re.DOTALL)
    if fence:
        text = fence.group(1)
    lo, hi = text.find("{"), text.rfind("}")
    if lo == -1 or hi <= lo:
        return None
    try:
        data = json.loads(text[lo:hi + 1])
    except json.JSONDecodeError:
        return None
    return data if isinstance(data, dict) else None


def parse_scores(data: Dict[str, Any]) -> Dict[str, Any]:
    """把裁判输出规范成 {维度: 分数, 'reason': ...}；缺维度用 0 表示。"""
    out: Dict[str, Any] = {}
    for dim in DIMENSIONS:
        try:
            value = float(data.get(dim, 0))
        except (TypeError, ValueError):
            value = 0.0
        out[dim] = max(0.0, min(5.0, value))
    out["reason"] = str(data.get("reason", ""))
    valid = [out[d] for d in DIMENSIONS]
    out["average"] = round(sum(valid) / len(valid), 3)
    return out


def judge_answer(llm, question: str, answer: str,
                 reference: Optional[str] = None,
                 retries: int = 1) -> Dict[str, Any]:
    """让裁判模型给一条答案打分。llm 只要有 chat(messages) 就行。"""
    prompt = build_prompt(question, answer, reference)
    last_text = ""
    for _ in range(retries + 1):
        reply = llm.chat([Message.user(prompt)])
        last_text = reply.content or ""
        data = extract_json(last_text)
        if data is not None:
            scores = parse_scores(data)
            scores["raw"] = last_text
            return scores
    return {"correctness": 0.0, "completeness": 0.0, "clarity": 0.0,
            "average": 0.0, "reason": "裁判输出不是合法 JSON",
            "raw": last_text}


def run_judge(llm, cases: Sequence[Dict[str, Any]],
              verbose: bool = True) -> Dict[str, Any]:
    """批量判分。

    cases 每项：{"question": str, "answer": str, "reference": str | None}
    """
    rows = []
    for i, case in enumerate(cases, 1):
        scores = judge_answer(llm, case["question"], case["answer"],
                              case.get("reference"))
        rows.append({"index": i, **case, "scores": scores})
        if verbose:
            print(f"  [{i:>3}] avg={scores['average']:.2f}  {scores['reason'][:60]}")

    n = len(rows)
    summary = {
        "total": n,
        "avg_average": round(sum(r["scores"]["average"] for r in rows) / n, 3) if n else 0.0,
        "by_dimension": {
            d: round(sum(r["scores"][d] for r in rows) / n, 3) if n else 0.0
            for d in DIMENSIONS
        },
        "rows": rows,
    }
    # 分数分布（1-5 取整）
    dist = {str(k): 0 for k in range(1, 6)}
    for r in rows:
        bucket = str(max(1, min(5, round(r["scores"]["average"]))))
        dist[bucket] += 1
    summary["distribution"] = dist
    return summary


def write_report(result: Dict[str, Any], path: str | Path,
                 *, model: str = "") -> Path:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    lines = [
        "# LLM Judge 评估报告（MiniAgent）",
        "",
        f"> 样本 {result['total']} 条　｜　裁判模型 `{model}`",
        "",
        "## 总体评分",
        "",
        "| 指标 | 值 |",
        "|---|---|",
        f"| **平均分（1-5）** | **{result['avg_average']:.2f}** |",
    ]
    for dim, value in result["by_dimension"].items():
        lines.append(f"| {dim} | {value:.2f} |")
    lines += ["", "## 分数分布", "", "| 分数 | 条数 |", "|---|---|"]
    for score, count in result["distribution"].items():
        lines.append(f"| {score} | {count} |")
    lines += ["", "## 逐条明细（前 10 条）", ""]
    for row in result["rows"][:10]:
        lines += [
            f"### #{row['index']}",
            "",
            f"- 题目：{row['question'][:80]}",
            f"- 平均分：{row['scores']['average']:.2f}",
            f"- 理由：{row['scores']['reason']}",
            "",
        ]
    path.write_text("\n".join(lines), encoding="utf-8")
    return path


def main(argv=None) -> int:
    from dotenv import load_dotenv
    load_dotenv()
    from miniagent.llm import LLMClient, build_llm_cfg

    p = argparse.ArgumentParser(description="LLM Judge × MiniAgent")
    p.add_argument("--input", required=True, help="JSONL：每行 {question, answer, reference?}")
    p.add_argument("--model", default="qwen-plus")
    p.add_argument("--provider", default="dashscope", choices=("dashscope", "deepseek"))
    p.add_argument("--report", default="evaluation_reports/judge_report.md")
    args = p.parse_args(argv)

    cases = [json.loads(line) for line in Path(args.input).read_text(encoding="utf-8").splitlines() if line.strip()]
    llm = LLMClient(build_llm_cfg(model=args.model, provider=args.provider))
    result = run_judge(llm, cases)
    path = write_report(result, args.report, model=args.model)
    print(f"\n平均分 {result['avg_average']:.2f}　报告：{path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
