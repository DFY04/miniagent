"""P19 · BFCLEvaluationTool —— HelloAgents 同名工具的 MiniAgent 版。

════════════════════════════════════════════════════════════════════
【它和 `miniagent/eval/bfcl.py` 的分工】

    bfcl.py        —— 底层零件：读数据、转 schema、跑一条、判分、导出、报告
    bfcl_tool.py   —— 一键封装：检查数据 → 跑评估 → 导出官方格式 → 调 bfcl → 出报告

对应原文（HelloAgents）的 `BFCLEvaluationTool`，区别只有一个：

    HelloAgents 的 Agent 用文本工具调用（[TOOL_CALL:...]），一个 Agent 可以
    带着固定工具跑所有题；MiniAgent 用原生 function calling，**每道题的函数
    定义都不一样**，所以评估时要把该题的 tool schema 临时挂到 Agent 上。

════════════════════════════════════════════════════════════════════
【用法】

    from miniagent.core.agent import Agent
    from miniagent.llm import LLMClient, build_llm_cfg
    from miniagent.eval.bfcl_tool import BFCLEvaluationTool

    llm = LLMClient(build_llm_cfg(provider="dashscope", model="qwen-plus"))
    tool = BFCLEvaluationTool()

    results = tool.run(
        agent_factory=lambda: Agent(llm=llm),   # 每题一个干净 Agent
        category="simple_python",
        max_samples=5,_
        run_official_eval=False,
    )
    print(results["overall_accuracy"])

也可以传一个现成的 Agent（工具表会被临时替换、跑完还原）：

    results = tool.run(agent=my_agent, category="multiple", max_samples=10)
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Sequence

from miniagent.eval.bfcl import (
    CATEGORY_FILES,
    DATA_DIR,
    build_tools,
    check_case,
    export_official,
    load_cases,
)

#: 官方评估用的模型标签：必须是 bfcl_eval.MODEL_CONFIG_MAPPING 里注册过的名字。
#  选它的原因：API handler + is_fc_model=True + underscore_to_dot=False
#  （不会把 math.factorial 改成 math_factorial，和 MiniAgent 的输出格式一致）。
DEFAULT_OFFICIAL_MODEL = "qwen3-235b-a22b-instruct-2507-FC"


class BFCLEvaluationTool:
    """BFCL 一键评估（MiniAgent 版）。

    Args:
        data_dir:      BFCL 数据目录（默认 miniagent/datasets/bfcl）
        project_root:  项目根（默认当前目录；result/、score/ 都放它下面）
        export_dir:    官方格式导出的目录（默认 <root>/evaluation_results/bfcl_official）
    """

    def __init__(self,
                 data_dir: str | Path | None = None,
                 project_root: str | Path | None = None,
                 export_dir: str | Path | None = None):
        self.project_root = Path(project_root or Path.cwd()).resolve()
        self.data_dir = Path(data_dir) if data_dir else DATA_DIR
        self.export_dir = (Path(export_dir) if export_dir
                           else self.project_root / "evaluation_results" / "bfcl_official")
        self.last_result: Dict[str, Any] = {}
        self.last_report_path: Optional[Path] = None

    # ------------------------------------------------------------------
    #  对外入口：等价于 HelloAgents 的 bfcl_tool.run(...)
    # ------------------------------------------------------------------
    def run(self,
            agent: Any = None,
            *,
            agent_factory: Optional[Callable[[], Any]] = None,
            category: str = "simple_python",
            max_samples: int = 5,
            run_official_eval: bool = True,
            model_name: Optional[str] = None,
            report_path: Optional[str | Path] = None,
            case_ids: Optional[Sequence[str]] = None,
            verbose: bool = True) -> Dict[str, Any]:
        """跑一轮 BFCL 评估。

        Args:
            agent:          现成 Agent（可选；与 agent_factory 二选一）
            agent_factory:  零参函数，每题返回一个干净 Agent（推荐）
            category:       simple_python / multiple / parallel / ...
            max_samples:    样本数；0 或 None 表示全部
            run_official_eval: 是否调 `bfcl evaluate`
            model_name:     官方评估的模型标签（默认 DEFAULT_OFFICIAL_MODEL）
            report_path:    报告输出路径（默认 evaluation_reports/bfcl_report_<ts>.md）
            case_ids:       只跑这些 id（回归复测用；None = 不限）。
                            给了它就先按 id 过滤，再应用 max_samples。

        Returns:
            {
              "overall_accuracy", "correct_samples", "total_samples",
              "category_metrics", "detailed_results", "failures",
              "avg_latency", "official", "export_file", "report_path",
            }
        """
        if category not in CATEGORY_FILES:
            raise ValueError(f"不支持的类别 {category!r}。可选：{list(CATEGORY_FILES)}")
        if agent is None and agent_factory is None:
            raise ValueError("agent 和 agent_factory 至少给一个")

        data_file, answer_file = self._resolve_paths(category)
        if not data_file.is_file():
            return self._error_result(
                f"BFCL 数据不存在：{data_file}\n"
                f"请先下载（见 eval/bfcl.py 文档头）：{CATEGORY_FILES[category][0]}"
            )

        cases = load_cases(category, data_file, answer_file)
        if case_ids is not None:
            wanted = set(case_ids)
            if not wanted:
                raise ValueError("case_ids 为空，没有可以复测的样本")
            missing = wanted - {c["id"] for c in cases}
            if missing:
                raise ValueError(f"这些 id 不在 {category} 里：{sorted(missing)[:5]}")
            cases = [c for c in cases if c["id"] in wanted]
        if max_samples and max_samples > 0:
            cases = cases[:max_samples]

        if verbose:
            print(f"\n{'=' * 60}\nBFCL 一键评估（MiniAgent）\n{'=' * 60}")
            print(f"类别：{category}　样本：{len(cases)}　"
                  f"数据：{data_file}")

        rows: List[Dict[str, Any]] = []
        latencies: List[float] = []
        failures: Dict[str, int] = {}

        for i, case in enumerate(cases, 1):
            produced, elapsed = self._run_one(agent, agent_factory, case)
            calls = [fc for m in produced
                     if m.role == "assistant" for fc in m.calls]
            ok, reason, args = check_case(calls, case["ground_truth"])

            latencies.append(elapsed)
            if not ok:
                failures[reason] = failures.get(reason, 0) + 1

            rows.append({
                "index": i,
                "id": case["id"],
                "question": case["messages"][0].content if case["messages"] else "",
                "calls": calls,
                "args": args,
                "expected": case["ground_truth"],
                "ok": ok,
                "reason": reason,
                "latency": elapsed,
            })
            if verbose:
                mark = "ok  " if ok else "FAIL"
                names = [c.name for c in calls]
                print(f"  [{mark}] {i:>3}. {case['id']:<20} {elapsed:>5.2f}s  "
                      f"pred={names}  reason={reason}")

        passed = sum(1 for r in rows if r["ok"])
        accuracy = round(passed / len(rows), 4) if rows else 0.0
        avg_latency = round(sum(latencies) / len(latencies), 4) if latencies else 0.0

        result: Dict[str, Any] = {
            "agent_name": self._agent_name(agent, agent_factory),
            "category": category,
            "overall_accuracy": accuracy,
            "correct_samples": passed,
            "total_samples": len(rows),
            "category_metrics": {
                category: {"accuracy": accuracy, "correct": passed, "total": len(rows)}
            },
            "failures": failures,
            "avg_latency": avg_latency,
            "detailed_results": rows,
        }

        # ---- 导出官方格式（无论跑不跑官方评估，都留一份）----
        export_file = self.export_dir / f"BFCL_v4_{category}_result.json"
        export_official(rows, export_file, category)
        result["export_file"] = str(export_file)

        # ---- 可选：调官方 checker ----
        if run_official_eval:
            official = self._run_official(export_file,
                                          model_name or DEFAULT_OFFICIAL_MODEL,
                                          category)
            result["official"] = official
            if official.get("status") == "ok":
                print(f"\n官方评估：{official['accuracy']:.2%} "
                      f"({official['correct']}/{official['total']})")
            else:
                print(f"\n官方评估未完成：{official.get('error', official.get('status'))}")

        # ---- 报告 ----
        report = self.generate_report(result, report_path)
        result["report_path"] = str(self.last_report_path)
        self.last_result = result
        return result

    # ------------------------------------------------------------------
    #  跑一道题：临时给 Agent 挂该题的 tool schema
    # ------------------------------------------------------------------
    def _run_one(self, agent, agent_factory, case) -> tuple[list, float]:
        tools = {t.name: t for t in build_tools(case["functions"])}
        messages = list(case["messages"])
        t0 = time.time()

        if agent is not None:
            # 现成 Agent：借它的 llm，临时换工具表和步数，跑完还原
            old_tools = getattr(agent, "tool_map", None)
            old_steps = getattr(agent, "max_steps", None)
            agent.tool_map = tools
            agent.max_steps = 1
            try:
                produced = list(agent.run(messages))
            finally:
                if old_tools is not None:
                    agent.tool_map = old_tools
                if old_steps is not None:
                    agent.max_steps = old_steps
        else:
            fresh = agent_factory()
            fresh.tool_map = tools
            fresh.max_steps = 1
            produced = list(fresh.run(messages))

        return produced, round(time.time() - t0, 4)

    # ------------------------------------------------------------------
    #  路径 / 错误
    # ------------------------------------------------------------------
    def _resolve_paths(self, category: str) -> tuple[Path, Optional[Path]]:
        data_name, answer_name = CATEGORY_FILES[category]
        data = self.data_dir / data_name
        answer = self.data_dir / answer_name if answer_name else None
        return data, answer

    @staticmethod
    def _agent_name(agent, factory) -> str:
        if agent is not None:
            return getattr(agent, "name", type(agent).__name__)
        return getattr(factory, "__name__", "agent_factory")

    def _error_result(self, message: str) -> Dict[str, Any]:
        return {
            "error": message,
            "overall_accuracy": 0.0,
            "correct_samples": 0,
            "total_samples": 0,
            "category_metrics": {},
            "detailed_results": [],
        }

    # ------------------------------------------------------------------
    #  官方评估：复制结果 → 调 bfcl → 读 score 文件
    # ------------------------------------------------------------------
    def _find_bfcl(self) -> Optional[str]:
        """找 bfcl 可执行文件。

        Windows 上 venv 里同时有 `bfcl.exe` 和 `bfcl`（后者是给 bash 的
        脚本，不是 Win32 程序）。subprocess 直接执行 `bfcl` 会报
        WinError 193，所以必须优先 `.exe`。
        """
        names = ("bfcl.exe", "bfcl")
        bases = [self.project_root, Path(__file__).resolve().parents[2]]
        for name in names:
            for base in bases:
                for sub in ("Scripts", "bin"):
                    candidate = Path(base) / ".venv" / sub / name
                    if candidate.is_file():
                        return str(candidate)
            for folder in (Path(sys.executable).parent,
                           Path(sys.prefix) / "Scripts",
                           Path(sys.prefix) / "bin"):
                candidate = folder / name
                if candidate.is_file():
                    return str(candidate)
        for name in names:
            found = shutil.which(name)
            if found:
                return found
        return None

    def _run_official(self, export_file: Path, model_name: str,
                      category: str) -> Dict[str, Any]:
        safe = model_name.replace("/", "_")
        result_dir = self.project_root / "result" / safe
        result_dir.mkdir(parents=True, exist_ok=True)
        target = result_dir / f"BFCL_v4_{category}_result.json"
        shutil.copy2(export_file, target)

        exe = self._find_bfcl()
        if not exe:
            return {
                "status": "missing",
                "error": "未找到 bfcl 命令；先 pip install bfcl-eval",
                "result_file": str(target),
            }

        env = dict(os.environ)
        env.update({
            "BFCL_PROJECT_ROOT": str(self.project_root),
            "PYTHONIOENCODING": "utf-8",
            "PYTHONUTF8": "1",
        })
        # 官方 handler 构造要一个非空 key；评估阶段不会真的调模型
        env.setdefault("QWEN_API_KEY", "dummy")
        env.setdefault("OPENAI_API_KEY", "dummy")

        cmd = [exe, "evaluate", "--model", model_name,
               "--test-category", category, "--partial-eval"]

        # Windows 上如果只找到无扩展名的 `bfcl` 脚本，用同目录 python 跑它
        if os.name == "nt" and not exe.lower().endswith(".exe"):
            py = Path(exe).with_name("python.exe")
            if py.is_file():
                cmd = [str(py), exe, "evaluate", "--model", model_name,
                       "--test-category", category, "--partial-eval"]

        try:
            proc = subprocess.run(cmd, cwd=str(self.project_root),
                                  capture_output=True, text=True,
                                  encoding="utf-8", env=env)
        except OSError as exc:
            return {
                "status": "error",
                "error": f"无法执行 bfcl：{type(exc).__name__}: {exc}",
                "cmd": cmd,
                "result_file": str(target),
            }

        score_file = (self.project_root / "score" / safe / "non_live"
                      / f"BFCL_v4_{category}_score.json")
        official: Dict[str, Any] = {
            "status": "error",
            "returncode": proc.returncode,
            "cmd": cmd,
            "stdout_tail": (proc.stdout or "")[-1500:],
            "stderr_tail": (proc.stderr or "")[-1500:],
            "result_file": str(target),
        }
        if score_file.is_file():
            first = score_file.read_text(encoding="utf-8").splitlines()[0]
            summary = json.loads(first)
            official.update({
                "status": "ok",
                "accuracy": summary.get("accuracy", 0.0),
                "correct": summary.get("correct_count", 0),
                "total": summary.get("total_count", 0),
                "score_file": str(score_file),
            })
        elif proc.returncode != 0:
            official["error"] = "bfcl evaluate 失败，且没有生成 score 文件"
        return official

    # ------------------------------------------------------------------
    #  报告（格式对齐 HelloAgents 版：概览 / 分类 / 样本 / 可视化 / 建议）
    # ------------------------------------------------------------------
    def generate_report(self, results: Dict[str, Any],
                        output_file: Optional[str | Path] = None) -> str:
        timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        acc = results.get("overall_accuracy", 0.0)

        lines = [
            "# BFCL 评估报告（MiniAgent）",
            "",
            f"**生成时间**：{timestamp}",
            "",
            "## 评估概览",
            "",
            f"- **智能体**：{results.get('agent_name', 'Unknown')}",
            f"- **评估类别**：{results.get('category', 'Unknown')}",
            f"- **简化判分准确率**：{acc:.2%}",
            f"- **正确数**：{results.get('correct_samples', 0)}/{results.get('total_samples', 0)}",
            f"- **平均延迟**：{results.get('avg_latency', 0)}s",
        ]
        official = results.get("official")
        if official and official.get("status") == "ok":
            lines += [
                f"- **官方判分准确率**：{official['accuracy']:.2%}",
                f"- **官方正确数**：{official['correct']}/{official['total']}",
            ]
        elif official:
            lines.append(f"- **官方判分**：未完成（{official.get('status')}）")

        lines += ["", "## 分类指标", ""]
        for cat, m in results.get("category_metrics", {}).items():
            lines.append(f"- **{cat}**：{m['accuracy']:.2%} "
                         f"({m['correct']}/{m['total']})")

        failures = results.get("failures") or {}
        lines += ["", "## 失败分类", ""]
        if failures:
            lines += ["| 类型 | 条数 |", "|---|---|"]
            for k, v in sorted(failures.items(), key=lambda kv: -kv[1]):
                lines.append(f"| `{k}` | {v} |")
        else:
            lines.append("全部通过。")

        rows = results.get("detailed_results") or []
        lines += ["", "## 样本详情（前 10 条）", "",
                  "| ID | 问题 | 预测 | 结果 | 原因 |",
                  "|---|---|---|---|---|"]
        for r in rows[:10]:
            pred = ", ".join(c.name for c in r["calls"]) or "（没调工具）"
            q = r["question"][:36].replace("|", "/").replace("\n", " ")
            lines.append(f"| {r['id']} | {q} | `{pred}` | "
                         f"{'✅' if r['ok'] else '❌'} | {r['reason']} |")

        bar = "█" * int(acc * 50) + "░" * (50 - int(acc * 50))
        lines += ["", "## 准确率可视化", "", "```", f"准确率: {bar} {acc:.2%}", "```", ""]

        lines += ["## 建议", ""]
        if acc >= 0.9:
            lines.append("- 表现优秀：工具选择和参数填写都稳定。")
        elif acc >= 0.7:
            lines.append("- 表现良好：看失败分类，优先修占比最高的一类。")
        else:
            lines.append("- 需要改进：先检查 system prompt 与工具 description。")

        report = "\n".join(lines)
        self.last_report_path = (Path(output_file) if output_file else
                                 self.project_root / "evaluation_reports"
                                 / f"bfcl_report_{datetime.now():%Y%m%d_%H%M%S}.md")
        self.last_report_path.parent.mkdir(parents=True, exist_ok=True)
        self.last_report_path.write_text(report, encoding="utf-8")
        print(f"\n报告已生成：{self.last_report_path}")
        return report


# ============================================================================
#  直接运行：真实模型跑 5 条（需要 .env 里的 DASHSCOPE_API_KEY）
# ============================================================================
if __name__ == "__main__":
    from dotenv import load_dotenv
    load_dotenv()

    from miniagent.core.agent import Agent
    from miniagent.llm import LLMClient, build_llm_cfg

    llm = LLMClient(build_llm_cfg(provider="dashscope", model="qwen-plus"))
    tool = BFCLEvaluationTool(project_root=Path(__file__).resolve().parents[2])
    res = tool.run(
        agent_factory=lambda: Agent(llm=llm),
        category="simple_python",
        max_samples=5,
        run_official_eval=False,
    )
    print(f"\n准确率 {res['overall_accuracy']:.2%} "
          f"({res['correct_samples']}/{res['total_samples']})")
