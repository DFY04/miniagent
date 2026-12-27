"""P22 服务化层离线测试：FastAPI + SSE 全链路（不需要网络 / API key）。

【怎么做到全离线】
    TestClient 把 ASGI app 直接跑在进程内（不监听端口、不碰网络），
    假 LLM 按剧本返回 Message，于是：
      - HTTP 状态码、SSE 事件序列可以被精确断言；
      - 后台 run 线程真的在跑，所以并发不串线也能测；
      - 会话历史 / JSONL 落盘用 tmp_path，不污染仓库。
    全程不 import uvicorn（那是部署时才需要的东西）。

【覆盖的验收点（TECH_STACK §3.2）】
    health、创建 run 到 run_end 的完整事件序列、delta 内容、
    会话第二轮带上第一轮历史、未知 run_id、runner 异常 -> error 事件、
    两个并发 run 互不串线、JSONL 会话落盘 / 重载、keepalive、参数校验、
    SessionStore 线程安全。

跑法：
    .venv\\Scripts\\python.exe -m pytest miniagent/tests/test_p22_server.py -q
"""
from __future__ import annotations

import copy
import json
import threading
import time
from typing import Any

import pytest

pytest.importorskip('fastapi')
pytest.importorskip('httpx')

from fastapi.testclient import TestClient  # noqa: E402

from miniagent.core.message import FunctionCall, Message  # noqa: E402
from miniagent.core.tool import BaseTool  # noqa: E402
from miniagent.server.app import create_app  # noqa: E402
from miniagent.server.runner import DefaultRunner, RunEvent  # noqa: E402
from miniagent.server.sessions import SessionStore  # noqa: E402


# ===========================================================================
#  测试替身（假 LLM / 假 Runner / 假工具）
# ===========================================================================
class RecordingLLM:
    """按剧本返回固定回复，并记录每次收到的 messages。

    记录 messages 是断言「会话第二轮带上了第一轮历史」的唯一手段：
    模型（这里就是假 LLM）实际看到了什么，比任何内部状态都可信。
    """

    def __init__(self, replies: list[Message]) -> None:
        # deepcopy：同一个剧本会被多个 run 各建一个实例，不拷贝的话
        # Agent 写回的 step 字段会在实例之间互相污染（并发时更明显）。
        self._replies = copy.deepcopy(list(replies))
        self._index = 0
        self.calls: list[list[Message]] = []

    def chat(self, messages: list[Message], tools: list[dict] | None = None) -> Message:
        self.calls.append(list(messages))
        reply = self._replies[min(self._index, len(self._replies) - 1)]
        self._index += 1
        return reply


class LLMFactory:
    """``() -> LLM`` 的工厂；保留每次创建的实例供断言。"""

    def __init__(self, replies: list[Message]) -> None:
        self._replies = list(replies)
        self.instances: list[RecordingLLM] = []
        self._lock = threading.Lock()

    def __call__(self) -> RecordingLLM:
        llm = RecordingLLM(self._replies)
        with self._lock:
            self.instances.append(llm)
        return llm


class QuestionEchoLLM:
    """按用户问题生成回答（带一点延迟，制造真实并发窗口）。"""

    def __init__(self, delay: float = 0.05) -> None:
        self.delay = delay
        self.calls: list[list[Message]] = []

    def chat(self, messages: list[Message], tools: list[dict] | None = None) -> Message:
        self.calls.append(list(messages))
        time.sleep(self.delay)
        question = next(
            (m.content for m in reversed(messages) if m.role == 'user'), ''
        )
        return Message.assistant(f'回答:{question}')


class QuestionEchoFactory:
    def __init__(self) -> None:
        self.instances: list[QuestionEchoLLM] = []
        self._lock = threading.Lock()

    def __call__(self) -> QuestionEchoLLM:
        llm = QuestionEchoLLM()
        with self._lock:
            self.instances.append(llm)
        return llm


class EchoTool(BaseTool):
    """最小工具：把参数原样拼进结果，用来验证 tool_call / tool_result 事件。"""

    name = 'echo'
    description = '测试用工具：原样返回 text 参数'
    parameters = {
        'type': 'object',
        'properties': {'text': {'type': 'string'}},
        'required': ['text'],
    }

    def call(self, params: Any, **kwargs: Any) -> str:
        return f'echo:{self.parse_params(params).get("text", "")}'


class BoomRunner:
    """跑一半就抛异常的 Runner：验证 error + run_end 兜底。"""

    def run(self, question: str, session_id: str, max_steps: int):
        yield RunEvent('delta', {'text': '半截'})
        raise RuntimeError('boom')


class SlowRunner:
    """先睡一会再结束：验证 15s（测试里调小）keepalive 心跳。"""

    def __init__(self, delay: float = 0.12) -> None:
        self.delay = delay

    def run(self, question: str, session_id: str, max_steps: int):
        time.sleep(self.delay)
        yield RunEvent('run_end', {'status': 'ok', 'final_answer': '慢答案'})


# ===========================================================================
#  HTTP / SSE 小工具
# ===========================================================================
def make_app(
    replies: list[Message] | None = None,
    *,
    llm_factory: Any | None = None,
    session_store: SessionStore | None = None,
    tools: list[Any] | None = None,
    runner: Any | None = None,
    keepalive_seconds: float = 15.0,
):
    """建 app + 假 LLM 工厂；返回 (app, factory)。"""
    factory = (
        llm_factory
        if llm_factory is not None
        else LLMFactory(replies or [Message.assistant('默认答案')])
    )
    app = create_app(
        runner=runner,
        session_store=session_store,
        llm_factory=factory,
        tools=tools,
        keepalive_seconds=keepalive_seconds,
    )
    return app, factory


def start_run(
    client: TestClient,
    question: str,
    *,
    session_id: str | None = None,
    max_steps: int | None = None,
) -> tuple[str, str]:
    """POST /v1/runs，断言 202，返回 (run_id, session_id)。"""
    payload: dict[str, Any] = {'question': question}
    if session_id is not None:
        payload['session_id'] = session_id
    if max_steps is not None:
        payload['max_steps'] = max_steps
    resp = client.post('/v1/runs', json=payload)
    assert resp.status_code == 202, resp.text
    body = resp.json()
    return body['run_id'], body['session_id']


def parse_sse(body: str) -> list[tuple[str, dict[str, Any]]]:
    """把 SSE 原始文本解析成 [(event, data), ...]，忽略 ``:`` 注释行。"""
    events: list[tuple[str, dict[str, Any]]] = []
    event_name: str | None = None
    data_lines: list[str] = []

    def _flush() -> None:
        nonlocal event_name, data_lines
        if event_name is not None and data_lines:
            events.append((event_name, json.loads('\n'.join(data_lines))))
        event_name, data_lines = None, []

    for raw in body.splitlines():
        line = raw.strip('\r')
        if line.startswith(':'):
            continue
        if not line:
            _flush()
            continue
        if line.startswith('event:'):
            event_name = line.split(':', 1)[1].strip()
        elif line.startswith('data:'):
            data_lines.append(line.split(':', 1)[1].lstrip())
    _flush()  # 容忍最后一条事件后面没有空行
    return events


def collect_events(
    client: TestClient, run_id: str
) -> tuple[str, list[tuple[str, dict[str, Any]]]]:
    """GET SSE 端点（TestClient 会等流结束），返回 (原始文本, 解析后事件)。"""
    resp = client.get(
        f'/v1/runs/{run_id}/events', headers={'accept': 'text/event-stream'}
    )
    assert resp.status_code == 200, resp.text
    assert resp.headers['content-type'].startswith('text/event-stream')
    return resp.text, parse_sse(resp.text)


def run_once(
    client: TestClient, question: str, *, session_id: str | None = None
) -> tuple[str, str, list[tuple[str, dict[str, Any]]]]:
    run_id, sid = start_run(client, question, session_id=session_id)
    _, events = collect_events(client, run_id)
    return run_id, sid, events


def _text_of(events: list[tuple[str, dict[str, Any]]]) -> str:
    """把 delta/message 的文本拼起来，用于断言「流里到底说了什么」。"""
    chunks: list[str] = []
    for name, data in events:
        if name == 'delta':
            chunks.append(str(data.get('text') or ''))
        elif name == 'message' and data.get('role') == 'assistant':
            chunks.append(str(data.get('content') or ''))
    return ''.join(chunks)


# ===========================================================================
#  基础端点
# ===========================================================================
def test_health_returns_ok_and_version() -> None:
    app, _ = make_app()
    client = TestClient(app)
    resp = client.get('/health')
    assert resp.status_code == 200
    body = resp.json()
    assert body['status'] == 'ok'
    assert isinstance(body['version'], str) and body['version']


def test_create_run_returns_202_with_ids() -> None:
    app, _ = make_app()
    client = TestClient(app)
    resp = client.post('/v1/runs', json={'question': '你好'})
    assert resp.status_code == 202
    body = resp.json()
    assert body['run_id'] and isinstance(body['run_id'], str)
    assert body['session_id'] and isinstance(body['session_id'], str)
    # 收掉后台 run，避免测试结束时线程还在跑
    collect_events(client, body['run_id'])


def test_create_run_generates_distinct_session_ids() -> None:
    """不传 session_id 时每次生成新的；传了则原样返回。"""
    app, _ = make_app()
    client = TestClient(app)

    run_a, sid_a = start_run(client, '问题A')
    run_b, sid_b = start_run(client, '问题B')
    collect_events(client, run_a)
    collect_events(client, run_b)
    assert sid_a != sid_b
    assert run_a != run_b


def test_create_run_keeps_provided_session_id() -> None:
    app, _ = make_app()
    client = TestClient(app)
    run_id, sid = start_run(client, '问题', session_id='my-session')
    collect_events(client, run_id)
    assert sid == 'my-session'


def test_run_status_endpoint_reports_completed() -> None:
    app, _ = make_app([Message.assistant('状态接口答案')])
    client = TestClient(app)
    run_id, _ = start_run(client, '问状态')

    body = client.get(f'/v1/runs/{run_id}').json()
    assert body['run_id'] == run_id
    assert body['status'] in ('queued', 'running', 'completed')

    collect_events(client, run_id)
    body = client.get(f'/v1/runs/{run_id}').json()
    assert body['status'] == 'completed'
    assert body['final_answer'] == '状态接口答案'
    assert body['error'] is None
    assert body['events_count'] >= 4


def test_unknown_run_status_returns_404() -> None:
    app, _ = make_app()
    client = TestClient(app)
    resp = client.get('/v1/runs/does-not-exist')
    assert resp.status_code == 404
    assert 'does-not-exist' in resp.json()['detail']


def test_unknown_run_events_emit_error_event() -> None:
    """SSE 端点对未知 run 不返回 404，而是发 error 事件（EventSource 看不到 404 体）。"""
    app, _ = make_app()
    client = TestClient(app)
    resp = client.get('/v1/runs/nope/events')
    assert resp.status_code == 200
    body, events = resp.text, parse_sse(resp.text)
    assert body.startswith('event: error')
    assert len(events) == 1
    name, data = events[0]
    assert name == 'error'
    assert data['type'] == 'UnknownRun'
    assert 'nope' in data['message']


# ===========================================================================
#  SSE 事件序列 / 内容
# ===========================================================================
def test_sse_event_sequence_starts_with_run_start_ends_with_run_end() -> None:
    app, _ = make_app([Message.assistant('序列答案')])
    client = TestClient(app)
    run_id, sid, events = run_once(client, '序列问题')

    names = [name for name, _ in events]
    assert names[0] == 'run_start'
    assert names[-1] == 'run_end'
    assert names.count('run_start') == 1
    assert names.count('run_end') == 1
    assert 'delta' in names and 'message' in names

    allowed = {'run_start', 'delta', 'tool_call', 'tool_result', 'message', 'run_end', 'error'}
    assert set(names) <= allowed

    # run_start 带够客户端排障需要的上下文
    start_data = events[0][1]
    assert start_data['run_id'] == run_id
    assert start_data['session_id'] == sid
    assert start_data['question'] == '序列问题'


def test_delta_events_rebuild_final_answer() -> None:
    """所有 delta 的 text 拼起来 == 最终答案（非流式假 LLM 时合成一整段 delta）。"""
    app, _ = make_app([Message.assistant('最终答案：42')])
    client = TestClient(app)
    run_id, _, events = run_once(client, '求答案')

    deltas = [data for name, data in events if name == 'delta']
    assert deltas, '事件流里必须有 delta'
    assert ''.join(str(d['text']) for d in deltas) == '最终答案：42'
    for data in deltas:
        assert data['run_id'] == run_id

    messages = [data for name, data in events if name == 'message']
    assert messages[-1]['content'] == '最终答案：42'


def test_tool_call_and_tool_result_events() -> None:
    """assistant.calls -> tool_call；function 消息 -> tool_result，顺序正确。"""
    replies = [
        Message.assistant(function_call=FunctionCall('echo', '{"text": "hi"}')),
        Message.assistant('工具说 hi'),
    ]
    app, _ = make_app(replies, tools=[EchoTool()])
    client = TestClient(app)
    _, _, events = run_once(client, '调工具')

    names = [name for name, _ in events]
    assert 'tool_call' in names and 'tool_result' in names
    call_index = names.index('tool_call')
    result_index = names.index('tool_result')
    assert call_index < result_index

    call_data = events[call_index][1]
    assert call_data['name'] == 'echo'
    assert 'hi' in call_data['arguments']
    assert call_data['index'] == 0

    result_data = events[result_index][1]
    assert result_data['name'] == 'echo'
    assert result_data['content'] == 'echo:hi'

    message_contents = [
        data['content'] for name, data in events if name == 'message'
    ]
    assert '工具说 hi' in message_contents


def test_events_replay_identically_after_completion() -> None:
    """run 结束后再连一次 events：从缓冲区完整重放，内容与第一次完全一致。"""
    app, _ = make_app([Message.assistant('可重放答案')])
    client = TestClient(app)
    run_id, _, first = run_once(client, '重放')

    _, second = collect_events(client, run_id)
    assert second == first
    assert second[-1][0] == 'run_end'


# ===========================================================================
#  会话历史（多轮）
# ===========================================================================
def test_session_second_round_sees_first_round_history() -> None:
    """第二轮 run 给 LLM 的 messages 里必须能看到第一轮的问题和答案。"""
    app, factory = make_app([Message.assistant('第一轮答案')])
    client = TestClient(app)

    run1, sid = start_run(client, '第一轮问题')
    collect_events(client, run1)

    run2, sid2 = start_run(client, '第二轮问题', session_id=sid)
    collect_events(client, run2)

    assert sid2 == sid
    assert len(factory.instances) == 2
    second_messages = factory.instances[1].calls[0]
    roles = [m.role for m in second_messages]
    assert roles == ['system', 'user', 'assistant', 'user']
    assert second_messages[1].content == '第一轮问题'
    assert second_messages[2].content == '第一轮答案'
    assert second_messages[3].content == '第二轮问题'

    # 内部存储也应一致：user1 / assistant1 / user2 / assistant2
    stored = app.state.session_store.get_messages(sid)
    assert [m.role for m in stored] == ['user', 'assistant', 'user', 'assistant']


def test_second_round_has_exactly_one_system_message() -> None:
    """历史拼接不能拼出两条 system（system 只由 Agent 注入一次）。"""
    app, factory = make_app([Message.assistant('答案')])
    client = TestClient(app)

    run1, sid = start_run(client, '问题一')
    collect_events(client, run1)
    run2, _ = start_run(client, '问题二', session_id=sid)
    collect_events(client, run2)

    for llm in factory.instances:
        system_count = sum(1 for m in llm.calls[0] if m.role == 'system')
        assert system_count == 1


# ===========================================================================
#  错误路径
# ===========================================================================
def test_runner_exception_emits_error_then_run_end() -> None:
    app, _ = make_app(runner=BoomRunner())
    client = TestClient(app)

    run_id, _ = start_run(client, '会炸的问题')
    body, events = collect_events(client, run_id)

    names = [name for name, _ in events]
    assert names == ['run_start', 'delta', 'error', 'run_end'], names
    error_data = dict(events)['error']
    assert error_data['type'] == 'RuntimeError'
    assert 'boom' in error_data['message']
    run_end_data = dict(events)['run_end']
    assert run_end_data['status'] == 'error'

    status = client.get(f'/v1/runs/{run_id}').json()
    assert status['status'] == 'error'
    assert 'boom' in (status['error'] or '')
    assert 'event: error' in body


def test_llm_factory_failure_becomes_error_event() -> None:
    """真实场景：没配 API key 时 LLM 工厂抛错 —— 要变成 error 事件而不是 500。"""
    def bad_factory():
        raise ValueError('缺少 API key')

    app = create_app(llm_factory=bad_factory)
    client = TestClient(app)
    run_id, _ = start_run(client, '没 key 的问题')
    _, events = collect_events(client, run_id)
    names = [name for name, _ in events]
    assert 'error' in names
    assert names[-1] == 'run_end'
    assert 'API key' in dict(events)['error']['message']


# ===========================================================================
#  并发
# ===========================================================================
def test_two_concurrent_runs_do_not_mix_events() -> None:
    """两个 run 各自线程 + 各自事件缓冲，事件里不能出现对方的内容。"""
    app, _ = make_app(llm_factory=QuestionEchoFactory())
    client = TestClient(app)

    run_a, _ = start_run(client, '问题A', session_id='session-a')
    run_b, _ = start_run(client, '问题B', session_id='session-b')
    assert run_a != run_b

    _, events_a = collect_events(client, run_a)
    _, events_b = collect_events(client, run_b)

    text_a = _text_of(events_a)
    text_b = _text_of(events_b)
    assert '问题A' in text_a and '回答:问题A' in text_a
    assert '问题B' not in text_a
    assert '问题B' in text_b and '回答:问题B' in text_b
    assert '问题A' not in text_b

    # 每条事件都盖着自己的 run_id，客户端可以据此过滤
    assert {data['run_id'] for name, data in events_a if name != 'run_start'} == {run_a}
    assert {data['run_id'] for name, data in events_b if name != 'run_start'} == {run_b}


def test_keepalive_comment_emitted_for_slow_run() -> None:
    """长时间没事件时发 ``: keepalive`` 注释行（这里把间隔调小到 20ms 来测）。"""
    app, _ = make_app(runner=SlowRunner(), keepalive_seconds=0.02)
    client = TestClient(app)
    run_id, _ = start_run(client, '慢问题')
    body, events = collect_events(client, run_id)

    assert ': keepalive' in body
    assert events[0][0] == 'run_start'
    assert events[-1][0] == 'run_end'
    assert events[-1][1]['final_answer'] == '慢答案'


# ===========================================================================
#  JSONL 会话落盘
# ===========================================================================
def test_jsonl_session_is_written(tmp_path) -> None:
    path = tmp_path / 'sessions.jsonl'
    store = SessionStore(str(path))
    app, _ = make_app([Message.assistant('落盘答案')], session_store=store)
    client = TestClient(app)

    run_id, sid = start_run(client, '落盘问题')
    collect_events(client, run_id)

    lines = [
        json.loads(line)
        for line in path.read_text(encoding='utf-8').splitlines()
        if line.strip()
    ]
    assert len(lines) == 2
    assert {record['session_id'] for record in lines} == {sid}
    assert [record['message']['role'] for record in lines] == ['user', 'assistant']
    assert lines[1]['message']['content'] == '落盘答案'


def test_jsonl_reload_restores_history(tmp_path) -> None:
    """进程重启（新建 SessionStore）后，第二轮仍能读到第一轮历史。"""
    path = tmp_path / 'reload.jsonl'

    store1 = SessionStore(str(path))
    app1, _ = make_app([Message.assistant('第一轮答案')], session_store=store1)
    client1 = TestClient(app1)
    run1, sid = start_run(client1, '第一轮问题')
    collect_events(client1, run1)

    store2 = SessionStore(str(path))  # 模拟重启：从磁盘恢复
    history = store2.history(sid)
    assert [m.role for m in history] == ['user', 'assistant']
    assert history[0].content == '第一轮问题'
    assert history[1].content == '第一轮答案'

    app2, factory2 = make_app(
        [Message.assistant('第二轮答案')], session_store=store2
    )
    client2 = TestClient(app2)
    run2, _ = start_run(client2, '第二轮问题', session_id=sid)
    collect_events(client2, run2)

    second_messages = factory2.instances[0].calls[0]
    assert [m.content for m in second_messages[1:]] == [
        '第一轮问题',
        '第一轮答案',
        '第二轮问题',
    ]


# ===========================================================================
#  DefaultRunner 本身（不经过 HTTP）
# ===========================================================================
def test_default_runner_end_to_end() -> None:
    store = SessionStore()
    factory = LLMFactory([Message.assistant('直接答案')])
    runner = DefaultRunner(store, llm_factory=factory)

    events = list(runner.run('直连问题', 'direct-session', 5))

    names = [event.event for event in events]
    assert names[0] == 'delta'          # 非流式假 LLM：整段合成一个 delta
    assert names[-1] == 'run_end'
    assert events[-1].data['final_answer'] == '直接答案'
    assert events[-1].data['status'] == 'ok'
    assert [m.role for m in store.get_messages('direct-session')] == [
        'user',
        'assistant',
    ]


def test_max_steps_guard_truncates_run() -> None:
    """模型一直要调工具时，max_steps 截断并给出明确提示（事件流仍正常收尾）。"""
    replies = [Message.assistant(function_call=FunctionCall('echo', '{}'))] * 10
    app, _ = make_app(replies, tools=[EchoTool()])
    client = TestClient(app)

    run_id, _ = start_run(client, '死循环问题', max_steps=2)
    _, events = collect_events(client, run_id)

    assert events[-1][0] == 'run_end'
    final_answer = events[-1][1]['final_answer']
    assert '最大步数' in final_answer
    # 两步各一次工具调用
    assert sum(1 for name, _ in events if name == 'tool_call') == 2


# ===========================================================================
#  请求校验
# ===========================================================================
def test_empty_question_rejected_with_422() -> None:
    app, _ = make_app()
    client = TestClient(app)
    assert client.post('/v1/runs', json={'question': ''}).status_code == 422
    assert client.post('/v1/runs', json={}).status_code == 422


def test_invalid_max_steps_rejected_with_422() -> None:
    app, _ = make_app()
    client = TestClient(app)
    assert client.post('/v1/runs', json={'question': 'x', 'max_steps': 0}).status_code == 422
    assert client.post('/v1/runs', json={'question': 'x', 'max_steps': 51}).status_code == 422


# ===========================================================================
#  SessionStore 单元行为
# ===========================================================================
def test_session_store_history_excludes_system_message() -> None:
    store = SessionStore()
    store.append('s', [Message.system('人设'), Message.user('问'), Message.assistant('答')])

    assert len(store.get_messages('s')) == 3
    history = store.history('s')
    assert [m.role for m in history] == ['user', 'assistant']


def test_session_store_thread_safe_append(tmp_path) -> None:
    """多线程并发追加不丢消息、JSONL 行数一致（锁保护读-改-写）。"""
    path = tmp_path / 'concurrent.jsonl'
    store = SessionStore(str(path))
    threads: list[threading.Thread] = []

    for index in range(8):
        thread = threading.Thread(
            target=lambda i=index: [
                store.append('shared', [Message.user(f'{i}-{n}')]) for n in range(25)
            ]
        )
        threads.append(thread)

    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()

    assert len(store.get_messages('shared')) == 200
    lines = [line for line in path.read_text(encoding='utf-8').splitlines() if line.strip()]
    assert len(lines) == 200
    assert all(json.loads(line)['session_id'] == 'shared' for line in lines)
