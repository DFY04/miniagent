"""P23 · 人工验证：把待检样本逐条打印，人工打分并记录。

════════════════════════════════════════════════════════════════════
【为什么需要人工验证】

    LLM Judge / Win Rate 也是模型判的，可能一起犯错（自偏好、盲区）。
    抽样人工复核是最便宜、最可信的兜底：20~30 条就能看出"模型判分靠不靠谱"。

【和原文 Gradio 界面的区别】

    原文用 Gradio 做网页界面；MiniAgent 没有 Web UI（设计上就不做）。
    这里用**终端交互**：打印一条 → 输入 1-5 分（q 退出）→ 记录到 JSONL + 报告。
    自动化测试时注入 input_fn，不需要真人敲键盘。
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Sequence

DEFAULT_REPORT = "evaluation_reports/human_review_report.md"


def review_items(items: Sequence[Dict[str, Any]],
                 input_fn: Callable[[str], str] = input,
                 output_fn: Callable[[str], None] = print,
                 limit: Optional[int] = None) -> Dict[str, Any]:
    """逐条人工打分。

    items 每项：{"question": ..., "answer": ..., "reference"?: ...}

    Returns:
        {"rows": [...], "avg_score": float, "reviewed": int, "skipped": int}
    """
    chosen = list(items)[:limit] if limit else list(items)
    rows: List[Dict[str, Any]] = []
    skipped = 0

    output_fn("\n" + "=" * 60)
    output_fn("人工验证（1-5 分，q 退出，s 跳过）")
    output_fn("=" * 60)

    for i, item in enumerate(chosen, 1):
        output_fn(f"\n[{i}/{len(chosen)}] 题目：{item.get('question', '')}")
        if item.get("reference"):
            output_fn(f"参考答案：{item['reference']}")
        output_fn(f"待评答案：{item.get('answer', '')}")

        raw = input_fn("评分 1-5（q=退出，s=跳过）：").strip().lower()
        if raw == "q":
            break
        if raw in ("s", ""):
            skipped += 1
            continue
        try:
            score = int(raw)
        except ValueError:
            output_fn("  ⚠️ 不是整数，记为跳过")
            skipped += 1
            continue
        if not 1 <= score <= 5:
            output_fn("  ⚠️ 超出 1-5，记为跳过")
            skipped += 1
            continue

        note = input_fn("备注（可空）：").strip()
        rows.append({"index": i, **item, "score": score, "note": note})
        output_fn(f"  ✅ 已记录：{score} 分")

    avg = round(sum(r["score"] for r in rows) / len(rows), 3) if rows else 0.0
    return {"rows": rows, "avg_score": avg,
            "reviewed": len(rows), "skipped": skipped}


def save_review(result: Dict[str, Any],
                jsonl_path: str | Path,
                report_path: str | Path = DEFAULT_REPORT) -> tuple[Path, Path]:
    jsonl_path = Path(jsonl_path)
    jsonl_path.parent.mkdir(parents=True, exist_ok=True)
    with jsonl_path.open("w", encoding="utf-8") as f:
        for row in result["rows"]:
            f.write(json.dumps(row, ensure_ascii=False) + "\n")

    report_path = Path(report_path)
    report_path.parent.mkdir(parents=True, exist_ok=True)
    lines = [
        "# 人工验证报告（MiniAgent）",
        "",
        f"> 已评 {result['reviewed']} 条　｜　跳过 {result['skipped']} 条",
        "",
        f"**平均分（1-5）**：{result['avg_score']:.2f}",
        "",
        "## 明细",
        "",
        "| # | 问题 | 分数 | 备注 |",
        "|---|---|---|---|",
    ]
    for row in result["rows"]:
        q = str(row.get("question", ""))[:50].replace("|", "/")
        note = str(row.get("note", "")).replace("|", "/")[:40]
        lines.append(f"| {row['index']} | {q} | {row['score']} | {note} |")
    report_path.write_text("\n".join(lines), encoding="utf-8")
    return jsonl_path, report_path


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description="人工验证 × MiniAgent")
    p.add_argument("--input", required=True,
                   help="JSONL：每行 {question, answer, reference?}")
    p.add_argument("--limit", type=int, default=None)
    p.add_argument("--output", default="evaluation_reports/human_review.jsonl")
    p.add_argument("--report", default=DEFAULT_REPORT)
    args = p.parse_args(argv)

    items = [json.loads(line) for line in
             Path(args.input).read_text(encoding="utf-8").splitlines() if line.strip()]
    result = review_items(items, limit=args.limit)
    jsonl_path, report_path = save_review(result, args.output, args.report)

    print(f"\n已评 {result['reviewed']} 条，跳过 {result['skipped']} 条，"
          f"平均分 {result['avg_score']:.2f}")
    print(f"明细：{jsonl_path}\n报告：{report_path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
