"""MCP 超时和生命周期回归。用事件协调排队与取消，仅白名单测试拉起本地服务。"""
import asyncio
import sys
import threading
from concurrent.futures import ThreadPoolExecutor
from contextlib import asynccontextmanager
from pathlib import Path
from time import monotonic
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

pytest.importorskip('mcp')

from miniagent.mcp import MCPClient, MCPTool, result_to_text
from miniagent.mcp import client as client_module


def _response(text, *, error=False):
    return SimpleNamespace(content=[SimpleNamespace(type='text', text=text)], isError=error)


class _Session:
    def __init__(self):
        self.names = ['hold', 'echo']
        self.calls = []
        self.started = threading.Event()
        self.cancelled = threading.Event()
        self.closed = threading.Event()

    async def initialize(self):
        self.loop = asyncio.get_running_loop()
        self.worker = threading.current_thread()
        self.release = asyncio.Event()

    async def list_tools(self):
        return SimpleNamespace(tools=[SimpleNamespace(name=n) for n in self.names])

    async def call_tool(self, name, args):
        self.calls.append(name)
        if name == 'hold':
            self.started.set()
            try:
                await self.release.wait()
            except asyncio.CancelledError:
                self.cancelled.set()
                raise
        return _response(name)


@pytest.fixture
def session(monkeypatch):
    fake = _Session()

    @asynccontextmanager
    async def transport(params, *, errlog):
        fake.params = params
        yield None, None

    @asynccontextmanager
    async def connect(read, write):
        try:
            yield fake
        finally:
            fake.closed.set()

    monkeypatch.setattr(client_module, 'stdio_client', transport)
    monkeypatch.setattr(client_module, 'ClientSession', connect)
    return fake


def test_expired_queue_entry_is_never_executed(session):
    with ThreadPoolExecutor(max_workers=1) as pool, MCPClient.stdio('mock') as client:
        first = pool.submit(client.call_tool, 'hold', timeout=10)
        assert session.started.wait(5)
        try:
            with pytest.raises(TimeoutError, match='未执行'):
                client.call_tool('must_not_run', timeout=0.1)
        finally:
            session.loop.call_soon_threadsafe(session.release.set)
        assert first.result(timeout=5) == 'hold'
        # 同步返回的最后一个请求证明队列已越过超时项，无需 sleep 猜执行时序。
        assert client.call_tool('echo', timeout=5) == 'echo'
        assert session.calls == ['hold', 'echo']


def test_worker_notices_expiry_before_waiter_times_out(session, monkeypatch):
    # 单独模拟桥上的截止时间，不改变 asyncio 和 Future 自身使用的时钟。
    def clock():
        return monotonic() + (60 if threading.current_thread() is session.worker else 0)

    with MCPClient.stdio('mock') as client:
        monkeypatch.setattr(client_module, 'time', SimpleNamespace(monotonic=clock))
        with pytest.raises(TimeoutError, match='未执行'):
            client.call_tool('expired', timeout=5)
        assert session.calls == []


def test_initialization_timeout_joins_worker_and_closes_loop(session):
    initialize = session.initialize

    async def stalled_handshake():
        await initialize()
        await session.release.wait()

    session.initialize = stalled_handshake
    with pytest.raises(TimeoutError, match='握手'), MCPClient.stdio('mock', connect_timeout=1.0):
        pytest.fail('握手尚未完成，不应进入客户端上下文')
    assert session.closed.is_set()
    assert not session.worker.is_alive() and session.loop.is_closed()


def test_inflight_timeout_cancels_locally_without_retry(session):
    with MCPClient.stdio('mock', call_timeout=0.75) as client:
        with pytest.raises(TimeoutError, match='远端状态未知'):
            client.call_tool('hold')
        assert session.started.is_set() and session.cancelled.wait(5)
        assert client.call_tool('echo', timeout=5) == 'echo'
        assert session.calls == ['hold', 'echo']


def test_close_releases_blocked_caller_and_joins_worker(session):
    with ThreadPoolExecutor(max_workers=1) as pool:
        with MCPClient.stdio('mock') as client:
            pending = pool.submit(client.call_tool, 'hold', timeout=15)
            assert session.started.wait(5)
        with pytest.raises(ConnectionError):
            pending.result(timeout=5)
    assert session.closed.is_set() and session.cancelled.is_set()
    assert not session.worker.is_alive() and session.loop.is_closed()


@pytest.mark.parametrize('names', [['a.b', 'a_b'], ['x' * 64 + 'a', 'x' * 64 + 'b']])
def test_name_collisions_fail_before_mount_and_cleanup(session, names):
    session.names = names
    with pytest.raises(ValueError, match='冲突'), MCPClient.stdio('mock'):
        pytest.fail('名称规范化后无法唯一定位工具')
    assert session.closed.is_set() and not session.worker.is_alive()


def test_environment_forwarding_is_explicit(session, monkeypatch):
    monkeypatch.setenv('MINIAGENT_PRIVATE_TEST', 'do-not-forward')
    supplied = {'MCP_PUBLIC_TEST': 'demo'}
    with MCPClient.stdio('mock', env=supplied):
        assert session.params.env == {'MCP_PUBLIC_TEST': 'demo', 'PYTHONIOENCODING': 'utf-8'}
    assert supplied == {'MCP_PUBLIC_TEST': 'demo'}


def test_allowlist_fails_closed_on_unknown_remote_name(session):
    with pytest.raises(ValueError, match='missing'), MCPClient.stdio('mock', allowed_tools=['missing']):
        pytest.fail('远程缺少请求的工具')
    assert session.closed.is_set() and not session.worker.is_alive()


def test_real_stdio_allowlist_uses_remote_names_before_prefix():
    root = Path(__file__).resolve().parents[2]
    with MCPClient.stdio(sys.executable, ['-B', '-m', 'miniagent.mcp.fake_server'],
                         cwd=str(root), allowed_tools=['echo'], prefix='local_') as client:
        assert client.tool_names() == ['local_echo']
        tool = client.tools[0]
        assert tool.requires_approval
        assert tool.call({'text': '中文回声'}) == '中文回声'
        assert client.call_tool('echo', {'text': 'ok'}) == 'ok'
        with pytest.raises(PermissionError):
            client.call_tool('add', {'a': 1, 'b': 2})
        with pytest.raises(PermissionError):
            client.call_tool('local_echo', {'text': 'x'})
    assert '调用失败' in tool.call({'text': '已关闭'})


def test_required_parameters_and_bad_json_stop_before_transport():
    bridge = Mock()
    schema = {'properties': {'q': {'type': 'string'}}, 'required': ['q']}
    tool = MCPTool(SimpleNamespace(name='query', inputSchema=schema), bridge)
    assert '缺少必填参数' in tool.call('{}')
    assert 'JSON 对象' in tool.call('[]')
    assert '合法 JSON' in tool.call('{')
    bridge.call_tool.assert_not_called()
    bridge.call_tool.side_effect = ConnectionError('会话断开')
    result = tool.call({'q': '问题'})
    assert result.startswith('[MCP 错误]') and '会话断开' in result
    bridge.call_tool.assert_called_once_with('query', {'q': '问题'})


def test_result_limit_includes_error_and_truncation_markers():
    boundary = '甲' * 16000
    assert result_to_text(_response(boundary)) == boundary
    result = result_to_text(_response(boundary + '尾部', error=True))
    assert len(result) == 16000 and result.startswith('[MCP 错误] ')
    assert result.endswith('[MCP 结果已截断]') and '尾部' not in result
