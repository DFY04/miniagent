"""P20-P23 · GAIA / LLM Judge / Win Rate / 人工验证的离线测试。"""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

from miniagent.core.message import Message  # noqa: E402
from miniagent.eval import gaia, human_review, judge, win_rate  # noqa: E402


# ==================== GAIA ====================

def test_gaia_qem():
    assert gaia.quasi_exact_match("$1,234.56", "1234.56")
    assert gaia.quasi_exact_match("The United States", "united states")
    assert gaia.quasi_exact_match("Paris, London, Berlin", "berlin, london, paris")
    assert gaia.quasi_exact_match("hello.", "hello")
    assert not gaia.quasi_exact_match("42", "43")


def test_gaia_load_and_run(tmp_path):
    data_dir = tmp_path / "2023" / "validation"
    data_dir.mkdir(parents=True)
    items = [
        {"task_id": "t1", "Question": "one?", "Level": 1, "Final answer": "1234.56"},
        {"task_id": "t2", "Question": "two?", "Level": 2, "Final answer": "united states"},
        {"task_id": "t3", "Question": "three?", "Level": 3, "Final answer": "berlin,london,paris"},
    ]
    (data_dir / "metadata.jsonl").write_text(
        "\n".join(json.dumps(x) for x in items), encoding="utf-8")

    loaded = gaia.load_gaia(tmp_path)
    assert len(loaded) == 3

    class FakeAgent:
        def run(self, messages):
            q = messages[-1].content
            answer = {"one?": "$1,234.56", "two?": "The United States",
                      "three?": "Paris, London, Berlin"}[q]
            return [Message.assistant(f"FINAL ANSWER: {answer}")]

    result = gaia.run_gaia(loaded, agent=FakeAgent(), verbose=False)
    assert result.total == 3
    assert result.correct == 3
    assert result.exact_match_rate == 1.0
    assert result.by_level[1]["accuracy"] == 1.0


# ==================== LLM Judge ====================

class FakeJudgeLLM:
    def chat(self, messages, tools=None):
        return Message.assistant(
            '{"correctness": 4, "completeness": 5, "clarity": 3, "reason": "ok"}')


def test_judge_parse_and_run():
    scores = judge.judge_answer(FakeJudgeLLM(), "q", "a")
    assert scores["correctness"] == 4
    assert scores["average"] == 4.0

    result = judge.run_judge(FakeJudgeLLM(),
                             [{"question": "q1", "answer": "a1"},
                              {"question": "q2", "answer": "a2"}],
                             verbose=False)
    assert result["total"] == 2
    assert result["avg_average"] == 4.0
    assert result["distribution"]["4"] == 2


# ==================== Win Rate ====================

class ScriptLLM:
    def __init__(self, answers):
        self.answers = list(answers)
        self.i = 0

    def chat(self, messages, tools=None):
        out = self.answers[self.i]
        self.i += 1
        return Message.assistant(out)


def test_win_rate_consistent_a():
    # 第一次判 A；换位后判 B（翻回来还是 A）→ A 胜
    verdict = win_rate.compare_pair(ScriptLLM(["A", "B"]), "q", "a", "b")
    assert verdict["winner"] == "A"


def test_win_rate_inconsistent_is_tie():
    # 两次都判 A → 换位后矛盾 → TIE
    verdict = win_rate.compare_pair(ScriptLLM(["A", "A"]), "q", "a", "b")
    assert verdict["winner"] == "TIE"


def test_win_rate_aggregate():
    result = win_rate.run_win_rate(
        ScriptLLM(["A", "B", "B", "A"]),
        [{"question": "q1", "answer_a": "a", "answer_b": "b"},
         {"question": "q2", "answer_a": "a", "answer_b": "b"}],
        verbose=False)
    assert result["a_wins"] == 1
    assert result["b_wins"] == 1
    assert result["win_rate"] == 0.5


# ==================== 人工验证 ====================

def test_human_review_scripted_input():
    answers = iter(["5", "", "3", "note"])
    result = human_review.review_items(
        [{"question": "q1", "answer": "a1"},
         {"question": "q2", "answer": "a2"}],
        input_fn=lambda prompt: next(answers),
        output_fn=lambda s: None)
    assert result["reviewed"] == 2
    assert result["avg_score"] == 4.0
    assert result["rows"][1]["note"] == "note"


def test_web_search_registered_and_validates():
    from miniagent.core.tool import TOOL_REGISTRY
    from miniagent.tools import web_tools  # noqa: F401
    from miniagent.tools.web_tools import WebSearch

    assert 'web_search' in TOOL_REGISTRY
    out = WebSearch().call({})              # 空参数，不应联网、直接返回错误串
    assert 'query' in out


def main() -> None:
    import tempfile

    tests = [(k, v) for k, v in sorted(globals().items())
             if k.startswith("test_") and callable(v)]
    for name, fn in tests:
        if fn.__code__.co_argcount:
            with tempfile.TemporaryDirectory() as d:
                fn(Path(d))
        else:
            fn()
        print(f"  ✅ {name}")
    print(f"\n✅ {len(tests)} 个评测模块测试通过")


if __name__ == "__main__":
    main()
