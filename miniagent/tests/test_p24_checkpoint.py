"""文件快照和回滚的离线回归测试。"""
import os
from pathlib import Path

import pytest

from miniagent.checkpoint import Checkpoint
from miniagent.core.message import Message
from miniagent.tools.file_tools import ReadFileTool, WriteFileTool


@pytest.mark.parametrize("initial", [None, "v0"])
def test_two_writes_restore_the_state_before_the_step(tmp_path, initial):
    folder = tmp_path / "existing"
    folder.mkdir()
    path = folder / "draft.txt"
    if initial is not None:
        path.write_text(initial, encoding="utf-8")
    messages = [Message.user("修改"), Message.assistant("已写", step=0)]
    ckpt = Checkpoint(tmp_path, messages)
    for value in ("v1", "v2"):
        ckpt.snapshot_file(path)
        path.write_text(value, encoding="utf-8")
        ckpt.log_tool_call("write_file", value, "ok")

    with ckpt._connect() as conn:
        assert conn.execute("SELECT COUNT(*) FROM file_ops").fetchone()[0] == 1
        assert conn.execute("SELECT COUNT(*) FROM tool_calls").fetchone()[0] == 2
    ckpt.rollback(0)
    assert [m.role for m in messages] == ["user"]
    assert folder.is_dir()
    if initial is None:
        assert not path.exists()
    else:
        assert path.read_text(encoding="utf-8") == initial


@pytest.mark.skipif(os.name != "nt", reason="Windows 路径不区分大小写")
def test_windows_case_alias_reuses_the_original_snapshot(tmp_path):
    path = tmp_path / "DRAFT.txt"
    ckpt = Checkpoint(tmp_path, [])
    ckpt.snapshot_file(path)
    path.write_text("v1")
    ckpt.snapshot_file(tmp_path / "draft.txt")
    path.write_text("v2")
    with ckpt._connect() as conn:
        assert conn.execute("SELECT op FROM file_ops").fetchall() == [("created",)]
    ckpt.rollback(0)
    assert not path.exists()


def test_missing_snapshot_does_not_partially_rollback_or_forget_history(tmp_path):
    messages = [Message.user("修改"), Message.assistant("已写", step=1)]
    ckpt = Checkpoint(tmp_path, messages)
    files = [tmp_path / "a", tmp_path / "b"]
    for step, path in enumerate(files):
        ckpt.begin_step(step)
        path.write_text("before")
        ckpt.snapshot_file(path)
        path.write_text("after")
        ckpt.log_tool_call("write_file", path.name, "ok")
    backup = ckpt.shadow_dir / "step-0001" / "b"
    backup.unlink()

    with pytest.raises(FileNotFoundError):
        ckpt.snapshot_file(files[1])
    with pytest.raises(FileNotFoundError):
        ckpt.rollback(0)
    assert ckpt.step == 1 and len(messages) == 2
    assert [p.read_text() for p in files] == ["after", "after"]
    with ckpt._connect() as conn:
        assert conn.execute("SELECT COUNT(*) FROM file_ops").fetchone()[0] == 2
        assert conn.execute("SELECT COUNT(*) FROM tool_calls").fetchone()[0] == 2

    backup.write_text("before")
    ckpt.rollback(0)
    assert [p.read_text() for p in files] == ["before", "before"]


def test_negative_steps_are_rejected_before_mutation(tmp_path):
    ckpt = Checkpoint(tmp_path, [])
    path = tmp_path / "x"
    ckpt.snapshot_file(path)
    path.write_text("new")
    with pytest.raises(ValueError):
        ckpt.rollback(-1)
    with pytest.raises(ValueError):
        ckpt.begin_step(-1)
    assert path.read_text() == "new" and ckpt.step == 0


def test_next_step_accounts_for_snapshots_without_a_tool_log(tmp_path):
    ckpt = Checkpoint(tmp_path, [])
    ckpt.begin_step(4)
    assert ckpt.next_step() == 4
    path = tmp_path / "draft"
    ckpt.snapshot_file(path)
    path.write_text("prior run")
    assert ckpt.next_step() == 5
    resumed = Checkpoint(tmp_path, [])
    assert resumed.step == resumed.next_step() == 5
    resumed.snapshot_file(path)
    path.write_text("new run")
    resumed.rollback(5)
    assert path.read_text() == "prior run"
    assert resumed.next_step() == 5


@pytest.mark.parametrize("name", [".agent/state", ".AGENT/state", "docs/../.agent/state"])
def test_metadata_is_reserved_for_checkpoint(tmp_path, name):
    ckpt = Checkpoint(tmp_path, [])
    state = ckpt.meta_dir / "state"
    state.write_text("unchanged")
    for tool in (ReadFileTool, WriteFileTool):
        with pytest.raises(ValueError, match=".agent"):
            tool({"root": tmp_path}).call({"path": name, "content": "changed"})
    with pytest.raises(ValueError):
        ckpt.snapshot_file(tmp_path / name)
    assert state.read_text() == "unchanged"


@pytest.mark.parametrize("name", ["../outside.txt", ".agent/state"])
def test_invalid_relative_path_in_ledger_stops_restore(tmp_path, name):
    root = tmp_path / "workspace"
    ckpt = Checkpoint(root, [])
    target = root / Path(name)
    target.write_text("unchanged")
    with ckpt._connect() as conn:
        conn.execute("INSERT INTO file_ops VALUES (0, 'created', ?)", (name,))
    with pytest.raises(ValueError):
        ckpt.rollback(0)
    assert target.read_text() == "unchanged"
