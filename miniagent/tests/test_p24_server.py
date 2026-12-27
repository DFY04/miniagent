"""用本地模型替身核对 Agent、SSE、状态查询和 OTel 对中止的判定。"""
from __future__ import annotations

import json

import pytest

from miniagent.core.message import FunctionCall, Message
from miniagent.core.tool import BaseTool


class Echo(BaseTool):
    name = 'echo'

    def call(self, params, **kwargs):
        return 'ok'


class KeepCalling:
    def chat(self, messages, tools=None):
        return Message.assistant(function_call=FunctionCall('echo', '{}'))


class StreamCalls:
    def chat_stream(self, messages, tools=None):
        from miniagent.streaming import StreamDelta

        yield StreamDelta(kind='tool_call', data={'name': 'echo', 'arguments': '{}'})
        yield StreamDelta(kind='finish', data={'finish_reason': 'tool_calls'})


class AnswerAtLimit:
    def chat(self, messages, tools=None):
        # 在最后一步正常回答，内容恰巧与中止提示相同。
        return Message.assistant('[已达到最大步数 1，任务中止]')


@pytest.mark.parametrize('factory, reason', [
    (KeepCalling, 'max_steps'),
    (StreamCalls, 'max_steps'),
    (AnswerAtLimit, 'done'),
])
def test_run_end_matches_http_status_at_step_limit(factory, reason):
    pytest.importorskip('fastapi')
    pytest.importorskip('httpx')
    from fastapi.testclient import TestClient
    from miniagent.server import create_app

    with TestClient(create_app(llm_factory=factory, tools=[Echo()])) as client:
        response = client.post('/v1/runs', json={'question': '回显', 'max_steps': 1})
        assert response.status_code == 202
        path = '/v1/runs/' + response.json()['run_id']
        events = client.get(path + '/events').text
        snapshot = client.get(path).json()

    terminal = [block for block in events.split('\n\n') if block.startswith('event: run_end\n')]
    assert len(terminal) == 1
    end = json.loads(terminal[0].split('data: ', 1)[1])
    assert end['steps'] == 1
    assert end['stop_reason'] == snapshot['stop_reason'] == reason
    assert end['final_answer'] == snapshot['final_answer']
    if reason == 'max_steps':
        assert events.count('event: tool_result\n') == 1
        assert end['status'] == snapshot['status'] == 'error'
        assert snapshot['error'] == 'max_steps'
    else:
        assert end['status'] == 'ok'
        assert snapshot['status'] == 'completed'
        assert snapshot['error'] is None


def test_restore_stop_reason_alongside_legacy_messages(tmp_path):
    pytest.importorskip('fastapi')
    from miniagent.server import SessionStore

    path = tmp_path / 'history.jsonl'
    store = SessionStore(str(path))
    stopped = Message.stopped('max_steps', '中止')
    stopped.extra['transient'] = 'ignore'
    store.append('s', [Message.user('继续'), stopped])
    user, last = SessionStore(str(path)).history('s')
    assert user.extra == {}
    assert last.extra == {'stop_reason': 'max_steps'}


@pytest.mark.parametrize('reason', ['max_steps', 'checkpoint_error'])
def test_aborted_run_marks_otel_span_error(reason):
    pytest.importorskip('opentelemetry.sdk')
    from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter
    from opentelemetry.trace import StatusCode
    from miniagent.core.hooks import EventBus, EventType
    from miniagent.observability import Observability, setup_tracing

    exporter = InMemorySpanExporter()
    bus = EventBus()
    obs = Observability(provider=setup_tracing(exporter=exporter)).attach(bus)
    try:
        bus.emit(EventType.RUN_START)
        bus.emit(EventType.RUN_END, reason=reason)
        run, = [s for s in exporter.get_finished_spans() if s.name == 'agent.run']
        assert run.status.status_code == StatusCode.ERROR
        assert run.attributes['agent.run.aborted'] is True
        assert run.attributes['agent.run.reason'] == obs.summary()['last_run_reason'] == reason
    finally:
        obs.shutdown()
