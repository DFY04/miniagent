"""P19 · BFCLEvaluationTool 的离线测试（不联网、不花钱）。"""
from __future__ import annotations

import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

from miniagent.core.message import FunctionCall, Message  # noqa: E402
from miniagent.eval.bfcl_tool import BFCLEvaluationTool  # noqa: E402


class FakeAgent:
    """只会回答第一题（simple_python_0）的假 Agent。"""

    name = "FakeAgent"

    def __init__(self):
        self.tool_map = {"keep": object()}
        self.max_steps = 10

    def run(self, messages):
        return [Message.assistant(function_calls=[
            FunctionCall("calculate_triangle_area",
                         '{"base": 10, "height": 5}')])]


def _offline_tool(tmp_path):
    """用本测试自己的协议样本，干净检出时也不依赖被 .gitignore 排除的数据集。"""
    name = 'calculate_triangle_area'
    spec = {
        'name': name, 'description': '计算三角形面积',
        'parameters': {'type': 'dict', 'required': ['base', 'height'],
                       'properties': {'base': {'type': 'integer'}, 'height': {'type': 'integer'}}},
    }
    problem = {'id': 'simple_python_0', 'function': [spec],
               'question': [[{'role': 'user', 'content': '求底 10 高 5 的三角形面积'}]]}
    answer = {'id': problem['id'], 'ground_truth': [{name: {'base': [10], 'height': [5]}}]}
    for suffix, data in [('', problem), ('_possible_answer', answer)]:
        (tmp_path / f'BFCL_v4_simple_python{suffix}.json').write_text(json.dumps(data), encoding='utf-8')
    return BFCLEvaluationTool(data_dir=tmp_path, project_root=tmp_path, export_dir=tmp_path / 'export')


def test_run_offline_reports_and_exports(tmp_path):
    tool = _offline_tool(tmp_path)
    res = tool.run(agent=FakeAgent(), category="simple_python",
                   max_samples=1, run_official_eval=False,
                   report_path=tmp_path / "report.md", verbose=False)

    assert res["total_samples"] == 1
    assert res["overall_accuracy"] == 1.0
    assert res["correct_samples"] == 1
    assert (tmp_path / "report.md").is_file()

    # 官方格式：result 是 [{name: arguments JSON 字符串}]
    exported = tmp_path / "export" / "BFCL_v4_simple_python_result.json"
    row = json.loads(exported.read_text(encoding="utf-8").splitlines()[0])
    assert row["id"] == "simple_python_0"
    assert isinstance(row["result"], list)
    assert isinstance(row["result"][0]["calculate_triangle_area"], str)


def test_agent_tools_are_restored(tmp_path):
    agent = FakeAgent()
    tool = _offline_tool(tmp_path)
    tool.run(agent=agent, category="simple_python", max_samples=1,
             run_official_eval=False, verbose=False)

    assert agent.max_steps == 10                    # 临时改成 1，跑完还原
    assert list(agent.tool_map) == ["keep"]         # 临时替换，跑完还原


def test_agent_factory_path(tmp_path):
    tool = _offline_tool(tmp_path)
    res = tool.run(agent_factory=FakeAgent, category="simple_python",
                   max_samples=1, run_official_eval=False, verbose=False)
    assert res["overall_accuracy"] == 1.0
    assert res["agent_name"] == "FakeAgent"


def main() -> None:
    import tempfile
    from pathlib import Path

    tests = [(k, v) for k, v in sorted(globals().items())
             if k.startswith("test_") and callable(v)]
    for name, fn in tests:
        with tempfile.TemporaryDirectory() as d:
            fn(Path(d))
        print(f"  ✅ {name}")
    print(f"\n✅ {len(tests)} 个 BFCLEvaluationTool 测试通过")


if __name__ == "__main__":
    main()
