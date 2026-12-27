"""P20 · GAIA 评测（数据集 + 准精确匹配 + 分级指标）。

════════════════════════════════════════════════════════════════════
【GAIA 是什么】

    Meta AI + HuggingFace 的通用助手基准：466 个真实问题，分 Level 1/2/3。
    它考的不是"调不调函数"，而是"能不能把多步推理、网页浏览、文件处理
    组合起来给出一个短答案"。

    数据是 Gated 的：必须先在 HuggingFace 上申请访问，再用 token 下载。
    下载后本地结构（官方）：

        data/gaia/2023/validation/metadata.jsonl   # 165 条
        data/gaia/2023/test/metadata.jsonl         # 301 条
        data/gaia/2023/validation/*.png|pdf|xlsx    # 附件

【判分：准精确匹配 QEM】

    不要求字符串完全一样，先归一化再比：
      · 数字：去逗号、去 $ / % 等单位 → "1,234.56" → "1234.56"
      · 字符串：小写、去冠词、合并空格、去末尾标点
      · 列表：按逗号切、逐项归一化、排序后重连

【指标】

    exact_match_rate       总体准确率
    by_level               每个 Level 的准确率
    drop_rate_1_2 / 2_3    难度递进下降率
"""
from __future__ import annotations

import argparse
import json
import re
import sys
import time
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Sequence

from miniagent.core.message import Message

#: GAIA 官方 system prompt（原文来自 GAIA 论文，要求 FINAL ANSWER 模板）
GAIA_SYSTEM_PROMPT = """You are a general AI assistant. I will ask you a question. Report your thoughts, and finish your answer with the following template: FINAL ANSWER: [YOUR FINAL ANSWER].

YOUR FINAL ANSWER should be a number OR as few words as possible OR a comma separated list of numbers and/or strings.

If you are asked for a number, don't use comma to write your number neither use units such as $ or percent sign unless specified otherwise.

If you are asked for a string, don't use articles, neither abbreviations (e.g. for cities), and write the digits in plain text unless specified otherwise.

If you are asked for a comma separated list, apply the above rules depending of whether the element to be put in the list is a number or a string."""

HERE = Path(__file__).resolve().parent
DEFAULT_REPORT_DIR = HERE.parent.parent / "evaluation_reports"

_ARTICLES = {"a", "an", "the"}
_TRAILING_PUNCT = ".,;:!?\"'"
_FINAL_RE = re.compile(r"FINAL ANSWER\s*[:：]\s*(.+)", re.IGNORECASE | re.DOTALL)


# ============================================================================
#  ① 数据集
# ============================================================================

def _read_parquet(path: Path) -> List[Dict[str, Any]]:
    """读官方仓库的 metadata.*.parquet（GAIA 现在发的是 parquet，不是 jsonl）。"""
    try:
        import pandas as pd
    except ImportError as exc:  # pragma: no cover - pandas 由 datasets 带入
        raise RuntimeError(
            "读 GAIA parquet 需要 pandas/pyarrow：pip install pandas pyarrow"
        ) from exc
    df = pd.read_parquet(path)
    return df.to_dict(orient="records")


def load_gaia(data_dir: str | Path,
              split: str = "validation",
              level: Optional[int] = None) -> List[Dict[str, Any]]:
    """加载本地 GAIA 数据集（支持 jsonl 和官方 parquet）。

    Args:
        data_dir: 下载目录（应包含 2023/<split>/metadata.jsonl 或 metadata*.parquet）
        split:    validation / test
        level:    1 / 2 / 3；None = 全部

    Returns:
        原始 metadata 列表（字段：task_id / Question / Level / Final answer / ...）
    """
    root = Path(data_dir)
    base = root / "2023" / split
    metadata = base / "metadata.jsonl"

    if metadata.is_file():
        items = []
        for line in metadata.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if line:
                items.append(json.loads(line))
    else:
        # 官方仓库现在是 parquet：metadata.parquet 或 metadata.level1.parquet
        parquet_candidates = []
        if level is not None:
            parquet_candidates.append(base / f"metadata.level{level}.parquet")
        parquet_candidates.append(base / "metadata.parquet")
        parquet = next((p for p in parquet_candidates if p.is_file()), None)
        if parquet is None:
            raise FileNotFoundError(
                f"找不到 GAIA 数据：{metadata} 或 {base}/metadata*.parquet\n"
                f"GAIA 是受限数据集，先申请访问，用 HF_TOKEN 下载：\n"
                f"  huggingface-cli download gaia-benchmark/GAIA --repo-type dataset "
                f"--local-dir {root}"
            )
        items = _read_parquet(parquet)

    return [item for item in items
            if level is None or int(item.get("Level", 0)) == level]


def statistics(items: Sequence[Dict[str, Any]]) -> Dict[str, Any]:
    levels: Dict[int, int] = {}
    for item in items:
        lv = int(item.get("Level", 0))
        levels[lv] = levels.get(lv, 0) + 1
    return {"total": len(items), "levels": dict(sorted(levels.items()))}


class GAIADataset:
    """HelloAgents `GAIADataset` 的 MiniAgent 兼容包装。

        dataset = GAIADataset(data_dir="data/gaia", split="validation", level=1)
        items = dataset.load()          # 53 条

    参数 dataset_name 保留只是为了兼容原文写法；数据目录以 data_dir 为准。
    """

    def __init__(self,
                 data_dir: str | Path = "data/gaia",
                 dataset_name: str = "gaia-benchmark/GAIA",
                 split: str = "validation",
                 level: Optional[int] = None):
        self.data_dir = Path(data_dir)
        self.dataset_name = dataset_name
        self.split = split
        self.level = level
        self.data: List[Dict[str, Any]] = []

    def load(self) -> List[Dict[str, Any]]:
        self.data = load_gaia(self.data_dir, self.split, self.level)
        return self.data

    def get_statistics(self) -> Dict[str, Any]:
        return statistics(self.data)


# ============================================================================
#  ② 归一化 + 准精确匹配
# ============================================================================

def _normalize_scalar(text: str) -> str:
    """字符串归一化：小写、去冠词、合并空格、去末尾标点。"""
    s = str(text).strip().lower()
    # 去掉 markdown 强调符号（模型常输出 **17**）
    s = s.replace("**", "").replace("*", "").replace("`", "")
    # 去掉货币符号和百分号（GAIA 要求数字答案不带这些）
    s = s.replace("$", "").replace("%", "").replace("€", "").replace("£", "")
    # 去冠词（按整词，避免把 "theater" 里的 the 去掉）
    words = [w for w in s.split() if w not in _ARTICLES]
    s = " ".join(words)
    s = re.sub(r"\s+", " ", s).strip()
    s = s.strip(_TRAILING_PUNCT)
    return s


def _normalize_number(text: str) -> Optional[str]:
    """把数字字符串规范化；不是数字返回 None。"""
    s = text.replace(",", "").replace("$", "").replace("%", "").strip()
    try:
        value = float(s)
    except (TypeError, ValueError):
        return None
    if value.is_integer():
        return str(int(value))
    return f"{value:.10f}".rstrip("0").rstrip(".")


def normalize_answer(text: str) -> str:
    """GAIA 答案归一化：数字、列表、字符串三种规则。"""
    raw = str(text or "").strip()
    if not raw:
        return ""

    # 列表：原串里有逗号，且不是 "1,234" 这种纯数字千分位
    if "," in raw and not re.fullmatch(r"[\s\d,.\-+$%€£]+", raw):
        parts = [_normalize_scalar(p) for p in raw.split(",")]
        parts = [p for p in parts if p]
        return ",".join(sorted(parts))

    # 单个数字（含千分位 / 货币符号）
    number = _normalize_number(raw)
    if number is not None:
        return number

    return _normalize_scalar(raw)


def quasi_exact_match(pred: str, true: str) -> bool:
    """准精确匹配：归一化后相等。"""
    return normalize_answer(pred) == normalize_answer(true)


def partial_match(pred: str, true: str) -> bool:
    """宽松的部分匹配：归一化后一方包含另一方（仅用于报告参考）。"""
    p, t = normalize_answer(pred), normalize_answer(true)
    if not p or not t:
        return False
    return p in t or t in p


# ============================================================================
#  ③ 从回复里抽 FINAL ANSWER
# ============================================================================

def extract_final_answer(text: str) -> str:
    """优先取 `FINAL ANSWER: ...` 后面的内容；没有就取最后一行非空文本。"""
    if not text:
        return ""
    match = _FINAL_RE.search(text)
    if match:
        answer = match.group(1).strip()
        # 只取第一行（后面可能是解释）
        return answer.splitlines()[0].strip()
    lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
    return lines[-1] if lines else ""


# ============================================================================
#  ④ 跑评测
# ============================================================================

@dataclass
class GAIAResult:
    total: int = 0
    correct: int = 0
    exact_match_rate: float = 0.0
    partial_match_rate: float = 0.0
    avg_latency: float = 0.0
    by_level: Dict[int, Dict[str, float]] = field(default_factory=dict)
    drop_rate_1_2: Optional[float] = None
    drop_rate_2_3: Optional[float] = None
    failures: List[Dict[str, Any]] = field(default_factory=list)
    rows: List[Dict[str, Any]] = field(default_factory=list)
    started_at: str = ""


def _run_one(agent, agent_factory, item: Dict[str, Any],
             system_prompt: str) -> tuple[str, float, str]:
    """跑一条 GAIA：返回 (模型原始回复, 耗时, 错误信息)。"""
    question = item.get("Question", "")
    messages = [Message.system(system_prompt), Message.user(question)]
    t0 = time.time()

    try:
        if agent is not None:
            produced = list(agent.run(messages))
        else:
            produced = list(agent_factory().run(messages))
    except Exception as exc:                                  # noqa: BLE001
        return "", round(time.time() - t0, 4), f'{type(exc).__name__}: {exc}'

    elapsed = round(time.time() - t0, 4)
    answer = ""
    for m in reversed(produced):
        if m.role == "assistant" and m.content:
            answer = m.content
            break
    return answer, elapsed, ""


def run_gaia(items: Sequence[Dict[str, Any]],
             agent=None,
             *,
             agent_factory: Optional[Callable[[], Any]] = None,
             system_prompt: str = GAIA_SYSTEM_PROMPT,
             verbose: bool = True) -> GAIAResult:
    """对 GAIA items 跑评测。agent 与 agent_factory 二选一。"""
    if agent is None and agent_factory is None:
        raise ValueError("agent 和 agent_factory 至少给一个")

    result = GAIAResult(started_at=datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                        total=len(items))
    latencies: List[float] = []
    level_stats: Dict[int, Dict[str, int]] = {}

    for i, item in enumerate(items, 1):
        raw_answer, elapsed, error = _run_one(agent, agent_factory, item, system_prompt)
        pred = extract_final_answer(raw_answer)
        expected = item.get("Final answer", "")
        ok = (not error) and quasi_exact_match(pred, expected)
        partial = partial_match(pred, expected)
        level = int(item.get("Level", 0))

        result.correct += int(ok)
        latencies.append(elapsed)
        stat = level_stats.setdefault(level, {"correct": 0, "total": 0})
        stat["total"] += 1
        stat["correct"] += int(ok)

        row = {
            "index": i,
            "task_id": item.get("task_id", ""),
            "level": level,
            "question": item.get("Question", ""),
            "expected": expected,
            "raw": raw_answer,
            "predicted": pred,
            "ok": ok,
            "partial": partial,
            "latency": elapsed,
            "error": error,
        }
        result.rows.append(row)
        if not ok:
            result.failures.append(row)
        if verbose:
            mark = "ok  " if ok else "FAIL"
            print(f"  [{mark}] {i:>3}. L{level} {item.get('task_id', ''):<16} "
                  f"{elapsed:>5.2f}s  pred={pred!r}  expected={expected!r}"
                  f"{'  error=' + error[:60] if error else ''}")

    result.exact_match_rate = round(result.correct / result.total, 4) if result.total else 0.0
    result.partial_match_rate = round(
        sum(1 for r in result.rows if r["partial"]) / result.total, 4) if result.total else 0.0
    result.avg_latency = round(sum(latencies) / len(latencies), 4) if latencies else 0.0

    for level, stat in sorted(level_stats.items()):
        result.by_level[level] = {
            "correct": stat["correct"],
            "total": stat["total"],
            "accuracy": round(stat["correct"] / stat["total"], 4) if stat["total"] else 0.0,
        }

    def _acc(level: int) -> Optional[float]:
        return result.by_level.get(level, {}).get("accuracy")

    a1, a2, a3 = _acc(1), _acc(2), _acc(3)
    if a1 and a2 is not None:
        result.drop_rate_1_2 = round((a1 - a2) / a1, 4)
    if a2 and a3 is not None:
        result.drop_rate_2_3 = round((a2 - a3) / a2, 4)
    return result


# ============================================================================
#  ⑤ 报告
# ============================================================================

def write_report(result: GAIAResult,
                 path: str | Path | None = None,
                 *, model: str = "") -> Path:
    path = Path(path) if path else (
        DEFAULT_REPORT_DIR / f"gaia_report_{datetime.now():%Y%m%d_%H%M%S}.md")
    path.parent.mkdir(parents=True, exist_ok=True)

    lines = [
        "# GAIA 评测报告（MiniAgent）",
        "",
        f"> 生成时间：{result.started_at}　｜　样本 {result.total} 条　｜　模型 `{model}`",
        "",
        "## 总体指标",
        "",
        "| 指标 | 值 |",
        "|---|---|",
        f"| **准精确匹配率** | **{result.exact_match_rate:.2%}** "
        f"({result.correct}/{result.total}) |",
        f"| 部分匹配率（参考） | {result.partial_match_rate:.2%} |",
        f"| 平均延迟 | {result.avg_latency}s |",
        "",
        "## 分级准确率",
        "",
        "| Level | 正确/总数 | 准确率 |",
        "|---|---|---|",
    ]
    for level, stat in result.by_level.items():
        lines.append(f"| Level {level} | {stat['correct']}/{stat['total']} | "
                     f"{stat['accuracy']:.2%} |")
    if result.drop_rate_1_2 is not None:
        lines.append(f"\n- Level 1→2 下降率：{result.drop_rate_1_2:.2%}")
    if result.drop_rate_2_3 is not None:
        lines.append(f"- Level 2→3 下降率：{result.drop_rate_2_3:.2%}")

    lines += ["", "## 失败明细（前 10 条）", ""]
    if result.failures:
        lines += ["| task_id | Level | 预测 | 标准答案 |", "|---|---|---|---|"]
        for r in result.failures[:10]:
            pred = str(r["predicted"])[:40].replace("|", "/")
            exp = str(r["expected"])[:40].replace("|", "/")
            lines.append(f"| {r['task_id']} | {r['level']} | `{pred}` | `{exp}` |")
    else:
        lines.append("全部通过。")

    lines += ["", "---", "",
              "## 局限", "",
              "- 只做了答案比对，不检查推理步骤；",
              "- 附件文件（PDF/图片/表格）需要 Agent 自己读取，本适配器只把问题传进去；",
              "- 每题只跑一次，LLM 有随机性。"]
    path.write_text("\n".join(lines), encoding="utf-8")
    return path


# ============================================================================
#  ⑥ CLI
# ============================================================================

def main(argv=None) -> int:
    from dotenv import load_dotenv
    load_dotenv()

    from miniagent.core.agent import Agent
    from miniagent.llm import LLMClient, build_llm_cfg

    p = argparse.ArgumentParser(description="GAIA × MiniAgent")
    p.add_argument("--data-dir", default="data/gaia", help="GAIA 下载目录")
    p.add_argument("--split", default="validation", choices=("validation", "test"))
    p.add_argument("--level", type=int, default=None, choices=(1, 2, 3))
    p.add_argument("--limit", type=int, default=None)
    p.add_argument("--model", default="qwen-plus")
    p.add_argument("--provider", default="dashscope", choices=("dashscope", "deepseek"))
    p.add_argument("--timeout", type=float, default=300.0, help="单次 LLM 调用超时秒数")
    p.add_argument("--tools", default="web_search",
                   help="挂哪些工具（逗号分隔；默认 web_search，空字符串=不挂）")
    p.add_argument("--max-steps", type=int, default=12, help="Agent 最多循环几步")
    p.add_argument("--search-results", type=int, default=3, help="web_search 返回几条")
    p.add_argument("--report", default=None)
    p.add_argument("--selftest", action="store_true", help="只跑判分器自检")
    args = p.parse_args(argv)

    if args.selftest:
        selftest()
        return 0

    items = load_gaia(args.data_dir, args.split, args.level)
    if args.limit:
        items = items[:args.limit]
    print(f"加载 {len(items)} 条 GAIA（{args.split}, level={args.level}）")

    llm = LLMClient(build_llm_cfg(model=args.model, provider=args.provider))
    llm.timeout = args.timeout

    tool_names = [t.strip() for t in args.tools.split(',') if t.strip()]
    from miniagent.tools import web_tools  # noqa: F401  import 即注册 web_search

    tool_specs = []
    for name in tool_names:
        if name == "web_search":
            tool_specs.append({"name": "web_search",
                               "max_results": args.search_results})
        else:
            tool_specs.append(name)

    system_prompt = GAIA_SYSTEM_PROMPT
    if "web_search" in tool_names:
        system_prompt += ("\n\nYou can call the `web_search` tool to look up facts "
                          "on the internet when you are not sure.")

    result = run_gaia(
        items,
        agent_factory=lambda: Agent(llm=llm, tools=tool_specs,
                                    max_steps=args.max_steps),
        system_prompt=system_prompt,
    )
    path = write_report(result, args.report, model=args.model)
    print(f"\n准精确匹配率 {result.exact_match_rate:.2%} "
          f"({result.correct}/{result.total})")
    print(f"报告已写入：{path}")
    return 0


def selftest() -> None:
    """QEM 归一化自检（不联网）。"""
    cases = [
        ("$1,234.56", "1234.56", True),
        ("1234.56", "$1,234.56", True),
        ("The United States", "united states", True),
        ("Paris, London, Berlin", "berlin, london, paris", True),
        ("hello.", "hello", True),
        ("42", "43", False),
        ("the apple", "orange", False),
    ]
    for pred, true, expected in cases:
        got = quasi_exact_match(pred, true)
        assert got is expected, f"{pred!r} vs {true!r}: 期望 {expected}，实际 {got}"
    print(f"✅ GAIA selftest：{len(cases)} 条 QEM 用例通过")


if __name__ == "__main__":
    sys.exit(main())
