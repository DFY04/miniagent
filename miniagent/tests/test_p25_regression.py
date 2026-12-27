"""离线验证回归集复跑的范围、文件隔离与显式下载。"""
import json
import sys
from types import SimpleNamespace

import pytest

from miniagent.eval import triage
from miniagent.eval.bfcl_tool import BFCLEvaluationTool
from miniagent.tests.test_p19_bfcl_tool import FakeAgent, _offline_tool


def _baseline(tmp_path, monkeypatch, ids):
    monkeypatch.setattr(triage, "OUT_DIR", tmp_path / "evaluation_reports")
    triage.OUT_DIR.mkdir()
    path = triage.OUT_DIR / "triage_regression_simple_python.jsonl"
    path.write_text("".join(json.dumps({"id": v, "kind": "no_call"}) + "\n"
                            for v in ids), encoding="utf-8")
    return path


@pytest.mark.parametrize("ids,limit,exit_code", [
    ([], "0", 0), (["x", "x"], "0", 2), (["x", "y"], "1", 2), ([""], "0", 2),
])
def test_no_accidental_model_calls(tmp_path, monkeypatch, ids, limit, exit_code):
    path = _baseline(tmp_path, monkeypatch, ids)
    before = path.read_bytes()
    monkeypatch.setattr(triage, "build_agent_factory", lambda *a: pytest.fail("不应初始化模型"))
    assert triage.main(["--category", "simple_python", "--replay", "--limit", limit]) == exit_code
    assert path.read_bytes() == before
    assert not list(path.parent.glob("replay_*"))


def test_empty_selection_does_not_evaluate_entire_dataset(tmp_path):
    with pytest.raises(ValueError, match="case_ids"):
        _offline_tool(tmp_path).run(agent=FakeAgent(), case_ids=[], run_official_eval=False)


@pytest.mark.parametrize("fixed", [True, False])
def test_repeat_uses_same_ids_and_keeps_all_baseline_files(tmp_path, monkeypatch, fixed, capsys):
    monkeypatch.chdir(tmp_path)
    path = _baseline(tmp_path, monkeypatch, ["simple_python_0"])
    if fixed:
        path.write_text(json.dumps({"id": "simple_python_0"}), encoding="utf-8")
    before = path.read_bytes()
    rows = path.with_name("triage_rows_simple_python.json")
    rows.write_text("before")
    data = _offline_tool(tmp_path).data_dir
    monkeypatch.setattr(triage, "BFCLEvaluationTool",
                        lambda **kw: BFCLEvaluationTool(data_dir=data, **kw))
    monkeypatch.setattr(triage, "build_agent_factory", lambda *a: FakeAgent)
    if not fixed:
        monkeypatch.setattr(FakeAgent, "run", lambda self, messages: [])
    for _ in range(2):
        assert triage.main(["--category", "simple_python", "--replay"]) == 0
        assert "回归对比" in capsys.readouterr().out
    assert path.read_bytes() == before and rows.read_text() == "before"
    folders = list(path.parent.glob("replay_*"))
    assert len(folders) == 2
    for folder in folders:
        assert triage.load_regression_ids(folder / path.name) == ([] if fixed else ["simple_python_0"])
        assert json.loads((folder / rows.name).read_text(encoding="utf-8"))[0]["ok"] is fixed
        assert list(folder.glob("evaluation_results/bfcl_official/*.json"))
        assert list(folder.glob("evaluation_reports/*.md"))


def test_fresh_run_clears_stale_failures(tmp_path, monkeypatch):
    path = _baseline(tmp_path, monkeypatch, ["old"])
    offline = _offline_tool(tmp_path)
    monkeypatch.setattr(triage, "BFCLEvaluationTool", lambda: offline)
    monkeypatch.setattr(triage, "build_agent_factory", lambda *a: FakeAgent)
    assert triage.main(["--category", "simple_python"]) == 0
    assert path.read_bytes() == b""


def test_download_only_on_explicit_call_with_env(monkeypatch):
    requests = []
    stub = SimpleNamespace(snapshot_download=lambda **kw: requests.append(kw))
    monkeypatch.setitem(sys.modules, "huggingface_hub", stub)
    monkeypatch.delenv("HF_TOKEN", raising=False)
    from miniagent.eval.cases import teet
    assert not requests and teet.main() == 2 and not requests
    monkeypatch.setenv("HF_TOKEN", "offline-placeholder")
    assert teet.main() == 0
    assert requests == [dict(repo_id="gaia-benchmark/GAIA", repo_type="dataset",
                             local_dir="./data/gaia", token="offline-placeholder")]

