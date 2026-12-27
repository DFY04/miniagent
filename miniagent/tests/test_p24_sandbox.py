"""本地计算工具的运行参数、限额、产物与清理回归测试。"""
import json
from pathlib import Path

import pytest

from miniagent.tools import sandbox


def test_isolated_interpreter_and_minimal_environment(monkeypatch):
    monkeypatch.setenv('MINIAGENT_TEST_ENV', 'not-for-child')
    monkeypatch.setenv('PYTHONPATH', 'not-for-child')
    original = sandbox.subprocess.Popen
    launched = {}

    def observe(command, **kwargs):
        launched.update(command=command, **kwargs)
        return original(command, **kwargs)

    monkeypatch.setattr(sandbox.subprocess, 'Popen', observe)
    result = sandbox.run_code('import math\nprint(math.factorial(5))')
    assert result['status'] == 'ok' and result['stdout'].strip() == '120'
    assert {'-I', '-B', '-u'} <= set(launched['command'])
    assert launched['stdin'] == sandbox.subprocess.DEVNULL
    env = launched['env']
    assert 'MINIAGENT_TEST_ENV' not in env and 'PYTHONPATH' not in env
    assert not Path(env['MPLCONFIGDIR']).exists()
    assert not Path(launched['cwd']).exists()


@pytest.mark.parametrize('code, stream', [
    ('print("甲" * 10000)', 'stdout'),
    ('raise RuntimeError("x" * 20000)', 'stderr'),
])
def test_pipe_overflow_terminates_and_clips(code, stream, monkeypatch):
    monkeypatch.setattr(sandbox, '_MAX_STREAM_BYTES', 8192)
    result = sandbox.run_code(code)
    assert result['status'] == 'error' and '8192' in result['reason']
    assert 0 < len(result[stream]) <= 4000
    assert result['images'] == []


def test_exact_byte_limit_is_allowed(monkeypatch):
    monkeypatch.setattr(sandbox, '_MAX_STREAM_BYTES', 6)
    result = sandbox.run_code('print("计算", end="")')
    assert result['status'] == 'ok' and result['stdout'] == '计算'


def test_code_size_and_invalid_types_are_rejected(tmp_path):
    source = '# ' + '中' * (sandbox._MAX_SOURCE_BYTES // 3 + 1)
    tool = sandbox.PythonSandbox({'workdir': str(tmp_path)})
    for code in [source, 1, ['print(2)']]:
        assert json.loads(tool.call({'code': code}))['status'] == 'rejected'
    assert list(tmp_path.iterdir()) == []


def test_input_bytes_are_shared_and_existing_script_is_preserved(tmp_path, monkeypatch):
    monkeypatch.setattr(sandbox, '_MAX_INPUT_BYTES', 5)
    (tmp_path / 'main.py').write_text('original')
    (tmp_path / 'a.txt').write_text('abc')
    (tmp_path / 'b.txt').write_text('def')
    result = sandbox.run_code('print(open("a.txt").read(), open("b.txt").read())',
                              keep_dir=str(tmp_path))
    assert result['status'] == 'rejected' and not result['stdout']
    assert sandbox.run_code('print(1)', keep_dir=str(tmp_path))['status'] == 'ok'
    assert (tmp_path / 'main.py').read_text() == 'original'


def test_savefig_requires_local_filename():
    for name in ('/tmp/plot.png', '../plot.png', 'C:/out.png', 'nested/plot.png'):
        assert sandbox.check_source(f'plt.savefig({name!r})')
    assert sandbox.check_source('fig.savefig(fname="plot.png")') is None


def test_only_new_outputs_are_exported(tmp_path):
    root = tmp_path / 'inputs'
    work = tmp_path / 'work'
    root.mkdir()
    work.mkdir()
    (root / 'source.png').write_bytes(b'input')
    (root / 'main.py').write_text('original')
    staged = sandbox._stage_inputs(root, work, {'source.png', 'new.png'})
    assert not (work / 'main.py').exists()
    (work / 'new.png').write_bytes(b'output')
    exported, = sandbox._collect_images(work, root, staged)
    assert Path(exported).name == 'new.png'
    assert Path(exported).parent.parent == root.resolve()
    assert Path(exported).read_bytes() == b'output'


@pytest.mark.parametrize('cap', ['_MAX_IMAGES', '_MAX_IMAGE_BYTES', '_MAX_TOTAL_IMAGE_BYTES'])
def test_export_is_all_or_nothing(tmp_path, monkeypatch, cap):
    work = tmp_path / 'work'
    work.mkdir()
    (work / 'a.png').write_bytes(b'ab')
    (work / 'b.png').write_bytes(b'cd')
    monkeypatch.setattr(sandbox, cap, 1 if cap != '_MAX_TOTAL_IMAGE_BYTES' else 3)
    with pytest.raises(ValueError):
        sandbox._collect_images(work, tmp_path, set())
    assert not list(tmp_path.glob('miniagent_images_*'))


def test_timeout_cleans_temporary_directory_and_bounds_default(tmp_path, monkeypatch):
    monkeypatch.setattr(sandbox.tempfile, 'tempdir', str(tmp_path))
    tool = sandbox.PythonSandbox({'timeout': 30, 'max_timeout': 1})
    assert tool._resolve_timeout(None) == tool._resolve_timeout(float('inf')) == 1
    result = json.loads(tool.call({'code': 'import time\nprint(23)\ntime.sleep(5)'}))
    assert result['status'] == 'timeout'
    assert result['stdout'].strip() == '23'
    assert list(tmp_path.iterdir()) == []
