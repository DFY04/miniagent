"""test_p21_streaming.py —— P21（L1 流式 + 异步内核）验收测试。

跑法：
    .venv\\Scripts\\python.exe -m pytest miniagent/tests/test_p21_streaming.py -v
    .venv\\Scripts\\python.exe -m miniagent.tests.test_p21_streaming

【原则：全离线】
    流式代码最容易出错的不是「正常 token」，而是半行、[DONE]、5xx 重试、
    中途断流这些边界。真实网络造不出可控的失败时序，所以四组测试分别用：
        A. canned bytes          —— 直接喂解析器，覆盖分帧/语义映射
        B. 注入 opener           —— 覆盖请求体 + 401/400 不重试 + 5xx/超时重试
        C. 假 LLM                —— 覆盖 StreamingAgent 的 yield 语义与工具执行
        D. httpx.MockTransport   —— 覆盖 AsyncLLMClient，一行真网络都不打
    另外 B9 用 127.0.0.1 的本地 http.server 做一次真·端到端（只走 loopback）。
"""
from __future__ import annotations

import asyncio
import io
import json
import os
import sys
import threading
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any, Dict, List, Optional

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

from miniagent.core.message import Message  # noqa: E402
from miniagent.core.tool import BaseTool  # noqa: E402
from miniagent.streaming import (  # noqa: E402
    AsyncLLMClient,
    StreamDelta,
    StreamingAgent,
    StreamingLLMClient,
    collect_message,
    parse_sse_lines,
)


# ============================================================================
# 公共小工具
# ============================================================================
def _chunk(delta: Optional[dict] = None,
           finish: Optional[str] = None) -> Dict[str, Any]:
    """造一个 OpenAI 兼容 chunk。"""
    return {'choices': [{'delta': delta or {}, 'finish_reason': finish}]}


def _sse(payload: Any) -> str:
    """把 dict（或原始字符串）包成一行 SSE data。"""
    body = payload if isinstance(payload, str) else json.dumps(payload, ensure_ascii=False)
    return f'data: {body}\n'


def _sse_bytes(payload: Any) -> bytes:
    return _sse(payload).encode('utf-8')


def _content(text: str) -> StreamDelta:
    return StreamDelta(kind='content', text=text)


def _tool(index: int, *, id: Optional[str] = None, name: Optional[str] = None,
          arguments: Optional[str] = None) -> StreamDelta:
    data: Dict[str, Any] = {}
    if id is not None:
        data['id'] = id
    if name is not None:
        data['name'] = name
    if arguments is not None:
        data['arguments'] = arguments
    return StreamDelta(kind='tool_call', index=index, data=data)


def _finish(reason: Optional[str] = None) -> StreamDelta:
    if reason:
        return StreamDelta(kind='finish', data={'finish_reason': reason})
    return StreamDelta(kind='finish', data={'done': True})


def _usage(tokens: Dict[str, int]) -> StreamDelta:
    return StreamDelta(kind='usage', data=dict(tokens))


class WeatherTool(BaseTool):
    """记录收到的原始参数，用来断言流式拼接后的 JSON 能直接执行。"""

    name = 'get_weather'
    description = '查询指定城市的天气'
    parameters = {
        'type': 'object',
        'properties': {'city': {'type': 'string'}},
        'required': ['city'],
    }

    def __init__(self) -> None:
        super().__init__()
        self.seen: List[str] = []

    def call(self, params) -> str:
        self.seen.append(str(params))
        args = self.parse_params(params)
        return f'{args["city"]}：晴 25°C'


class EchoTool(BaseTool):
    name = 'echo'
    description = '回显参数'
    parameters = {'type': 'object', 'properties': {}}

    def call(self, params) -> str:
        return f'echo:{params}'


class _ScriptedStreamLLM:
    """按脚本逐次返回 delta 列表的假流式 LLM（不联网、完全确定性）。"""

    def __init__(self, scripts: List[List[StreamDelta]]):
        self._scripts = [list(s) for s in scripts]
        self.calls: List[Dict[str, Any]] = []

    def chat_stream(self, messages, tools=None):
        self.calls.append({'messages': list(messages), 'tools': tools})
        if not self._scripts:
            raise AssertionError('脚本用完了：Agent 调用了比预期更多的轮次')
        yield from self._scripts.pop(0)


class _ChatOnlyLLM:
    """只有 chat()、没有 chat_stream() 的老式 LLM：验证流式 Agent 的自动回退。"""

    def __init__(self, replies: List[Message]):
        self._replies = list(replies)
        self.calls = 0

    def chat(self, messages, tools=None) -> Message:
        self.calls += 1
        return self._replies.pop(0)


# ============================================================================
# A. SSE 解析（canned bytes）
# ============================================================================
def test_stream_delta_data_default_is_not_shared():
    """★ 回归：dataclass 的 data 默认值必须是 field(default_factory=dict)。"""
    a = StreamDelta(kind='content')
    b = StreamDelta(kind='content')
    a.data['x'] = 1
    assert b.data == {}, '可变默认值被共享了：改 a 污染了 b'


def test_parse_content_and_done():
    chunks = [
        _sse(_chunk({'content': '你'})),
        _sse(_chunk({'content': '好'})),
        'data: [DONE]\n',
    ]
    deltas = list(parse_sse_lines(chunks))
    assert [d.kind for d in deltas] == ['content', 'content', 'finish']
    assert ''.join(d.text for d in deltas if d.kind == 'content') == '你好'
    assert deltas[-1].data == {'done': True}, '[DONE] 要标成 finish 而不是被丢掉'


def test_parse_handles_half_line_across_chunks():
    """★ 网络一次 read 可能只拿到半行，解析器必须缓冲到 \\n 再处理。"""
    line = _sse(_chunk({'content': 'hello'}))
    chunks = [line[:9].encode('utf-8'), line[9:].encode('utf-8')]
    assert b'\n' not in chunks[0], '这个用例要求第一块确实没有换行'
    deltas = list(parse_sse_lines(chunks))
    assert [d.text for d in deltas] == ['hello']


def test_parse_handles_crlf_blank_and_comment_lines():
    raw = (b': keepalive\r\n'
           b'\r\n'
           b'data: {"choices":[{"delta":{"content":"A"}}]}\r\n'
           b'\r\n')
    deltas = list(parse_sse_lines([raw]))
    assert [d.text for d in deltas] == ['A'], 'CRLF / 空行 / 注释行都该被正确跳过'


def test_parse_ignores_non_data_fields():
    lines = [
        ': keepalive\n',
        'event: message\n',
        'id: 7\n',
        'retry: 100\n',
        _sse(_chunk({'content': 'x'})),
    ]
    assert [d.kind for d in parse_sse_lines(lines)] == ['content']


def test_parse_ignores_malformed_json_but_keeps_later_frames():
    """坏帧只丢自己，不能炸掉整条流（服务端插 keepalive 文本很常见）。"""
    lines = [
        'data: {not-json\n',
        'data:\n',
        _sse(_chunk({'content': 'ok'})),
    ]
    assert [d.text for d in parse_sse_lines(lines)] == ['ok']


def test_parse_tool_call_fragments_by_index():
    lines = [
        _sse(_chunk({'tool_calls': [{
            'index': 0, 'id': 'call_a',
            'function': {'name': 'get_weather', 'arguments': ''}}]})),
        _sse(_chunk({'tool_calls': [{
            'index': 0, 'function': {'arguments': '{"city":'}}]})),
        _sse(_chunk({'tool_calls': [{
            'index': 0, 'function': {'arguments': ' "杭州"}'}}]})),
    ]
    tool_deltas = [d for d in parse_sse_lines(lines) if d.kind == 'tool_call']
    assert [d.index for d in tool_deltas] == [0, 0, 0]
    assert tool_deltas[0].data == {
        'id': 'call_a', 'name': 'get_weather', 'arguments': ''}
    assert [d.data['arguments'] for d in tool_deltas[1:]] == ['{"city":', ' "杭州"}']


def test_parse_parallel_tool_calls_keep_index():
    lines = [
        _sse(_chunk({'tool_calls': [{
            'index': 1, 'id': 'b', 'function': {'name': 'echo', 'arguments': '{}'}}]})),
        _sse(_chunk({'tool_calls': [{
            'index': 0, 'id': 'a', 'function': {'name': 'add', 'arguments': '{"x":1}'}}]})),
    ]
    deltas = [d for d in parse_sse_lines(lines) if d.kind == 'tool_call']
    assert [(d.index, d.data['id']) for d in deltas] == [(1, 'b'), (0, 'a')], \
        'index 必须原样透传，乱序到达由消费方按 index 排序'


def test_parse_usage_frame():
    lines = [
        _sse({'choices': [], 'usage': {'prompt_tokens': 10,
                                       'completion_tokens': 3,
                                       'total_tokens': 13}}),
    ]
    deltas = list(parse_sse_lines(lines))
    assert deltas == [StreamDelta(kind='usage', data={
        'prompt_tokens': 10, 'completion_tokens': 3, 'total_tokens': 13})]


def test_parse_finish_reason():
    deltas = list(parse_sse_lines([_sse(_chunk({}, finish='stop'))]))
    assert deltas == [StreamDelta(kind='finish', data={'finish_reason': 'stop'})]


def test_parse_multibyte_utf8_split_across_chunks():
    """★ 中文字符占 3 字节，chunk 边界切在字符中间时不能解成替换符。"""
    line = _sse(_chunk({'content': '你好'})).encode('utf-8')
    pos = line.index('你'.encode('utf-8'))
    chunks = [line[:pos + 1], line[pos + 1:]]
    deltas = list(parse_sse_lines(chunks))
    assert deltas[0].text == '你好'
    assert '\ufffd' not in deltas[0].text


def test_parse_flushes_last_line_without_newline():
    line = _sse(_chunk({'content': 'tail'})).rstrip('\n')
    assert [d.text for d in parse_sse_lines([line])] == ['tail']


def test_collect_message_content_and_empty_arguments():
    deltas = [_content('hi'), _tool(0, id='c', name='ping')]
    message = collect_message(deltas)
    assert message.role == 'assistant'
    assert message.content == 'hi'
    assert [c.name for c in message.calls] == ['ping']
    assert message.calls[0].arguments == '{}', '无参工具要给 {} 兜底，而不是空串'


def test_collect_message_parallel_calls_out_of_order_and_extra():
    deltas = [
        _content('答'),
        _tool(1, id='b', name='echo', arguments='{"y"'),
        _tool(0, id='a', name='add', arguments='{"x": 1}'),
        _tool(1, arguments=': 2}'),
        _usage({'total_tokens': 9}),
        _finish('tool_calls'),
    ]
    message = collect_message(deltas)
    assert message.content == '答'
    assert [c.name for c in message.calls] == ['add', 'echo'], '应按 index 排序还原'
    assert message.calls[0].arguments == '{"x": 1}'
    assert message.calls[1].arguments == '{"y": 2}'
    assert message.function_call is message.calls[0], '兼容老字段：等于第一个调用'
    assert message.extra == {
        'usage': {'total_tokens': 9}, 'finish_reason': 'tool_calls'}


def test_collect_message_drops_slot_without_name():
    """只有 arguments、没有 name 的坏槽位不能变成名字为空的 FunctionCall。"""
    message = collect_message([_tool(0, arguments='{"x":1}')])
    assert message.calls == []
    assert message.content == ''


# ============================================================================
# B. StreamingLLMClient（注入 opener，绝不联网）
# ============================================================================
def _make_client(opener, sleep=None, **overrides):
    cfg = {
        'model': 'fake-model',
        'api_key': 'secret',
        'model_server': 'http://fake.local/v1',
        'temperature': 0.2,
        'retries': 0,
        'timeout': 5.0,
    }
    cfg.update(overrides)
    return StreamingLLMClient(cfg, opener=opener, sleep=sleep)


def test_chat_stream_request_contract_and_parsing():
    seen: Dict[str, Any] = {}

    def opener(url, raw, headers, timeout):
        seen['url'] = url
        seen['body'] = json.loads(raw.decode('utf-8'))
        seen['headers'] = dict(headers)
        seen['timeout'] = timeout
        return [
            _sse_bytes(_chunk({'content': '流'})),
            _sse_bytes(_chunk({'content': '式'})),
            b'data: [DONE]\n',
        ]

    tools = [WeatherTool().schema]
    client = _make_client(opener)
    deltas = list(client.chat_stream([Message.user('你好')], tools=tools))

    assert seen['url'] == 'http://fake.local/v1/chat/completions'
    assert seen['body']['stream'] is True
    assert seen['body']['stream_options'] == {'include_usage': True}
    assert seen['body']['messages'] == [{'role': 'user', 'content': '你好'}]
    assert seen['body']['tools'][0]['function']['name'] == 'get_weather'
    assert seen['headers']['Authorization'] == 'Bearer secret'
    assert seen['headers']['Accept'] == 'text/event-stream'
    assert [d.text for d in deltas if d.kind == 'content'] == ['流', '式']
    # delta 化之后 tool_calls 交给 Agent 拼，client 层只负责原样吐帧
    assert deltas[-1].kind == 'finish'


def test_chat_stream_4xx_is_not_retried():
    """key/参数错误重试 100 次也没用：一次就必须失败，且不进入退避。"""
    for code in (400, 401, 403):
        calls: List[int] = []
        sleeps: List[float] = []

        def opener(url, raw, headers, timeout, _code=code):
            calls.append(1)
            raise urllib.error.HTTPError(
                url, _code, 'bad', {}, io.BytesIO(b'{"error": "nope"}'))

        client = _make_client(opener, sleep=sleeps.append, retries=3)
        with pytest.raises(RuntimeError, match=str(code)):
            list(client.chat_stream([Message.user('hi')]))
        assert len(calls) == 1, f'{code} 不该重试'
        assert sleeps == [], f'{code} 不该进入退避'


def test_chat_stream_5xx_retried_then_succeeds():
    calls: List[int] = []
    sleeps: List[float] = []

    def opener(url, raw, headers, timeout):
        calls.append(1)
        if len(calls) == 1:
            raise urllib.error.HTTPError(url, 503, 'unavailable', {}, io.BytesIO(b'busy'))
        return [_sse_bytes(_chunk({'content': 'ok'})), b'data: [DONE]\n']

    client = _make_client(opener, sleep=sleeps.append, retries=2)
    deltas = list(client.chat_stream([Message.user('hi')]))
    assert [d.text for d in deltas if d.kind == 'content'] == ['ok']
    assert len(calls) == 2
    assert sleeps == [1.0], '第一次退避应为 1s（2 ** 0）'


def test_chat_stream_timeout_retried():
    calls: List[int] = []
    sleeps: List[float] = []

    def opener(url, raw, headers, timeout):
        calls.append(1)
        if len(calls) == 1:
            raise TimeoutError('连接超时')
        return [_sse_bytes(_chunk({'content': 'ok'}))]

    client = _make_client(opener, sleep=sleeps.append, retries=1)
    assert list(client.chat_stream([Message.user('hi')]))[0].text == 'ok'
    assert len(calls) == 2
    assert sleeps == [1.0]


def test_chat_stream_retries_exhausted_raises():
    calls: List[int] = []
    sleeps: List[float] = []

    def opener(url, raw, headers, timeout):
        calls.append(1)
        raise urllib.error.HTTPError(url, 500, 'boom', {}, io.BytesIO(b'boom'))

    client = _make_client(opener, sleep=sleeps.append, retries=1)
    with pytest.raises(RuntimeError, match='已重试 1 次'):
        list(client.chat_stream([Message.user('hi')]))
    assert len(calls) == 2
    assert sleeps == [1.0]


class _BoomAfterFirst:
    """第一次返回一帧合法 SSE，第二次抛错：模拟「吐了半个回答后网络断」。"""

    def __init__(self, first: bytes):
        self._first = first
        self._yielded = False

    def __iter__(self):
        return self

    def __next__(self):
        if not self._yielded:
            self._yielded = True
            return self._first
        raise urllib.error.HTTPError(
            'http://fake.local', 500, 'mid-stream', {}, io.BytesIO(b''))

    def close(self):
        pass


def test_chat_stream_midstream_error_is_not_retried():
    """★ 已 yield 过 token 后断流不能重连，否则用户会看到重复输出。"""
    calls: List[int] = []
    sleeps: List[float] = []

    def opener(url, raw, headers, timeout):
        calls.append(1)
        return _BoomAfterFirst(_sse_bytes(_chunk({'content': 'par'})))

    client = _make_client(opener, sleep=sleeps.append, retries=3)
    stream = client.chat_stream([Message.user('hi')])
    assert next(stream).text == 'par'
    with pytest.raises(RuntimeError, match='中断'):
        next(stream)
    assert len(calls) == 1, '中途断流不能再发请求'
    assert sleeps == []


def test_plain_chat_keeps_parent_behaviour():
    """继承来的 chat() 仍走父类的非流式实现（契约：老行为完全一致）。"""

    def opener(*args):
        raise AssertionError('chat() 不该触碰流式 HTTP 层')

    client = _make_client(opener)
    client._post = lambda body: {  # type: ignore[method-assign]
        'choices': [{'message': {'content': 'hi', 'tool_calls': []}}],
    }
    message = client.chat([Message.user('x')])
    assert message.content == 'hi'


class _LocalSSEHandler(BaseHTTPRequestHandler):
    """127.0.0.1 上的最小 SSE 服务端（仅 loopback）。"""

    protocol_version = 'HTTP/1.0'
    requests: List[dict] = []

    def log_message(self, *args):  # noqa: D102 - 静默访问日志
        pass

    def do_POST(self):  # noqa: N802 - BaseHTTPRequestHandler 约定名
        length = int(self.headers.get('Content-Length') or 0)
        body = json.loads(self.rfile.read(length).decode('utf-8'))
        type(self).requests.append(body)
        self.send_response(200)
        self.send_header('Content-Type', 'text/event-stream; charset=utf-8')
        self.end_headers()
        for frame in [
            _sse_bytes(_chunk({'content': '你'})),
            _sse_bytes(_chunk({'content': '好'})),
            b'data: [DONE]\n\n',
        ]:
            self.wfile.write(frame)
            self.wfile.flush()


def test_chat_stream_end_to_end_local_http_server():
    """真·HTTP 端到端：本地 http.server -> urllib 流式读 -> SSE 解析。"""
    server = ThreadingHTTPServer(('127.0.0.1', 0), _LocalSSEHandler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    port = server.server_address[1]
    # 显式清空 ProxyHandler：测试环境可能配了 HTTP_PROXY，不能让它劫持 loopback。
    direct = urllib.request.build_opener(urllib.request.ProxyHandler({}))

    def opener(url, raw, headers, timeout):
        req = urllib.request.Request(url, data=raw, headers=headers, method='POST')

        def _iter():
            with direct.open(req, timeout=timeout) as resp:
                for line in resp:
                    yield line

        return _iter()

    try:
        client = StreamingLLMClient({
            'model': 'fake-model',
            'model_server': f'http://127.0.0.1:{port}/v1',
            'retries': 0,
            'timeout': 5.0,
        }, opener=opener)
        deltas = list(client.chat_stream([Message.user('hi')]))
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)

    assert _LocalSSEHandler.requests[-1]['stream'] is True
    assert ''.join(d.text for d in deltas if d.kind == 'content') == '你好'
    assert deltas[-1].data == {'done': True}


# ============================================================================
# C. StreamingAgent（假 LLM，不联网）
# ============================================================================
def test_streaming_agent_on_delta_order_and_message():
    llm = _ScriptedStreamLLM([[_content('你'), _content('好'), _finish('stop')]])
    agent = StreamingAgent(llm, system_message='sys', max_steps=2)
    chunks: List[str] = []

    out = list(agent.run([Message.user('hi')], on_delta=chunks.append))

    assert chunks == ['你', '好'], 'on_delta 顺序必须与模型输出一致'
    assert len(out) == 1
    assert out[0].role == 'assistant'
    assert out[0].content == '你好'
    assert out[0].step == 0
    sent = llm.calls[0]['messages']
    assert sent[0].role == 'system' and sent[0].content == 'sys'
    assert sent[-1].role == 'user'


def test_streaming_agent_executes_tool_and_streams_final_answer():
    llm = _ScriptedStreamLLM([
        # 第 0 步：arguments 分两帧到达，中途还夹一个 usage
        [_tool(0, id='call_1', name='get_weather', arguments='{"city":'),
         _tool(0, arguments=' "杭州"}'),
         _finish('tool_calls'),
         _usage({'total_tokens': 9})],
        # 第 1 步：拿到工具结果后流式回答
        [_content('晴'), _finish('stop')],
    ])
    weather = WeatherTool()
    agent = StreamingAgent(llm, tools=[weather], max_steps=3)
    chunks: List[str] = []

    out = list(agent.run([Message.user('杭州天气？')], on_delta=chunks.append))

    assert [m.role for m in out] == ['assistant', 'function', 'assistant']
    assistant, function_msg, final = out
    assert [c.name for c in assistant.calls] == ['get_weather']
    assert assistant.calls[0].arguments == '{"city": "杭州"}', 'arguments 碎片要拼完整'
    assert assistant.extra['usage'] == {'total_tokens': 9}
    assert function_msg.name == 'get_weather'
    assert function_msg.content == '杭州：晴 25°C'
    assert function_msg.step == 0, 'function 消息与请求它的 assistant 共享 step'
    assert final.content == '晴' and final.step == 1
    assert weather.seen == ['{"city": "杭州"}'], '工具真的拿到了完整 JSON 参数'
    assert llm.calls[0]['tools'] == [weather.schema]
    assert chunks == ['晴'], '工具调用帧不触发 on_delta'


def test_streaming_agent_parallel_tool_calls_not_lost():
    llm = _ScriptedStreamLLM([
        [_tool(0, id='a', name='get_weather', arguments='{"city": "杭州"}'),
         _tool(1, id='b', name='echo', arguments='{"x": 1}'),
         _finish('tool_calls')],
        [_content('done'), _finish('stop')],
    ])
    agent = StreamingAgent(llm, tools=[WeatherTool(), EchoTool()], max_steps=3)

    out = list(agent.run([Message.user('并行')]))

    assert [m.role for m in out] == [
        'assistant', 'function', 'function', 'assistant']
    assert [c.name for c in out[0].calls] == ['get_weather', 'echo']
    assert [m.name for m in out[1:3]] == ['get_weather', 'echo']
    assert [m.step for m in out[1:3]] == [0, 0]
    assert 'echo:{"x": 1}' in out[2].content
    assert out[3].content == 'done'


def test_streaming_agent_unknown_tool_becomes_observation():
    llm = _ScriptedStreamLLM([
        [_tool(0, name='nope', arguments='{}'), _finish('tool_calls')],
        [_content('我换个工具'), _finish('stop')],
    ])
    agent = StreamingAgent(llm, tools=[EchoTool()], max_steps=2)

    out = list(agent.run([Message.user('hi')]))

    assert out[1].role == 'function'
    assert '错误：没有名为 `nope` 的工具' in out[1].content
    assert out[2].content == '我换个工具'


def test_streaming_agent_falls_back_to_chat():
    """llm 没有 chat_stream 时自动回退普通 chat()，行为与 Agent.run 一致。"""
    llm = _ChatOnlyLLM([Message.assistant('非流式回答')])
    agent = StreamingAgent(llm, max_steps=2)
    chunks: List[str] = []

    out = list(agent.run([Message.user('hi')], on_delta=chunks.append))

    assert len(out) == 1
    assert out[0].content == '非流式回答' and out[0].step == 0
    assert chunks == [], '回退路径没有增量可回调'
    assert llm.calls == 1


def test_streaming_agent_stops_at_max_steps():
    tool_script = [_tool(0, name='echo', arguments='{}'), _finish('tool_calls')]
    llm = _ScriptedStreamLLM([tool_script, tool_script])
    agent = StreamingAgent(llm, tools=[EchoTool()], max_steps=2)

    out = list(agent.run([Message.user('一直调')]))

    assert [m.role for m in out] == [
        'assistant', 'function', 'assistant', 'function', 'assistant']
    assert '已达到最大步数 2' in out[-1].content
    assert out[-1].step is None, '中止消息不是模型回复，不该盖 step'


# ============================================================================
# D. AsyncLLMClient（httpx.MockTransport，不联网）
# ============================================================================
def _make_async_client(httpx, handler, sleep=None, **overrides) -> AsyncLLMClient:
    cfg = {
        'model': 'fake-model',
        'api_key': 'secret',
        'model_server': 'http://fake.local/v1',
        'temperature': 0.2,
        'retries': 0,
        'timeout': 5.0,
    }
    cfg.update(overrides)
    return AsyncLLMClient(cfg, transport=httpx.MockTransport(handler), sleep=sleep)


def test_async_achat_returns_message_and_request_contract():
    httpx = pytest.importorskip('httpx')
    seen: Dict[str, Any] = {}

    def handler(request):
        seen['body'] = json.loads(request.content)
        seen['auth'] = request.headers.get('authorization')
        return httpx.Response(200, json={
            'choices': [{'message': {'content': '异步好', 'tool_calls': []}}]})

    tools = [WeatherTool().schema]

    async def scenario():
        client = _make_async_client(httpx, handler)
        try:
            return await client.achat([Message.user('hi')], tools=tools)
        finally:
            await client.aclose()

    message = asyncio.run(scenario())
    assert message.content == '异步好'
    assert seen['body']['stream'] is False
    assert seen['body']['tools'][0]['function']['name'] == 'get_weather'
    assert seen['auth'] == 'Bearer secret'


def test_async_achat_4xx_is_not_retried():
    httpx = pytest.importorskip('httpx')
    calls: List[int] = []

    def handler(request):
        calls.append(1)
        return httpx.Response(401, text='bad key')

    async def scenario():
        client = _make_async_client(httpx, handler, retries=3)
        try:
            await client.achat([Message.user('hi')])
        finally:
            await client.aclose()

    with pytest.raises(RuntimeError, match='401'):
        asyncio.run(scenario())
    assert len(calls) == 1


def test_async_achat_5xx_retried_then_succeeds():
    httpx = pytest.importorskip('httpx')
    calls: List[int] = []
    sleeps: List[float] = []

    async def fake_sleep(delay):
        sleeps.append(delay)

    def handler(request):
        calls.append(1)
        if len(calls) == 1:
            return httpx.Response(500, text='boom')
        return httpx.Response(200, json={'choices': [{'message': {'content': '恢复'}}]})

    async def scenario():
        client = _make_async_client(httpx, handler, sleep=fake_sleep, retries=2)
        try:
            return await client.achat([Message.user('hi')])
        finally:
            await client.aclose()

    message = asyncio.run(scenario())
    assert message.content == '恢复'
    assert len(calls) == 2
    assert sleeps == [1.0]


def test_async_achat_stream_parses_content_and_request_contract():
    httpx = pytest.importorskip('httpx')
    seen: Dict[str, Any] = {}
    body = ''.join([
        _sse(_chunk({'content': '异'})),
        _sse(_chunk({'content': '步'})),
        _sse(_chunk({}, finish='stop')),
        'data: [DONE]\n',
    ])

    def handler(request):
        seen['body'] = json.loads(request.content)
        return httpx.Response(200, text=body,
                              headers={'content-type': 'text/event-stream'})

    async def scenario():
        client = _make_async_client(httpx, handler)
        try:
            return [d async for d in client.achat_stream([Message.user('hi')])]
        finally:
            await client.aclose()

    deltas = asyncio.run(scenario())
    assert [d.text for d in deltas if d.kind == 'content'] == ['异', '步']
    assert deltas[-1].kind == 'finish'
    assert seen['body']['stream'] is True
    assert seen['body']['stream_options'] == {'include_usage': True}


def test_async_achat_stream_tool_call_fragments_assembled():
    httpx = pytest.importorskip('httpx')
    body = ''.join([
        _sse(_chunk({'tool_calls': [{
            'index': 0, 'id': 'call_a',
            'function': {'name': 'echo', 'arguments': '{"x"'}}]})),
        _sse(_chunk({'tool_calls': [{
            'index': 0, 'function': {'arguments': ': 1}'}}]})),
        _sse(_chunk({}, finish='tool_calls')),
        'data: [DONE]\n',
    ])

    def handler(request):
        return httpx.Response(200, text=body,
                              headers={'content-type': 'text/event-stream'})

    async def scenario():
        client = _make_async_client(httpx, handler)
        try:
            return [d async for d in client.achat_stream([Message.user('hi')])]
        finally:
            await client.aclose()

    message = collect_message(asyncio.run(scenario()))
    assert [c.name for c in message.calls] == ['echo']
    assert message.calls[0].arguments == '{"x": 1}'


def test_async_achat_stream_5xx_retried_before_first_delta():
    httpx = pytest.importorskip('httpx')
    calls: List[int] = []
    sleeps: List[float] = []

    async def fake_sleep(delay):
        sleeps.append(delay)

    good = ''.join([_sse(_chunk({'content': 'ok'})), 'data: [DONE]\n'])

    def handler(request):
        calls.append(1)
        if len(calls) == 1:
            return httpx.Response(503, text='busy')
        return httpx.Response(200, text=good,
                              headers={'content-type': 'text/event-stream'})

    async def scenario():
        client = _make_async_client(httpx, handler, sleep=fake_sleep, retries=2)
        try:
            return [d async for d in client.achat_stream([Message.user('hi')])]
        finally:
            await client.aclose()

    deltas = asyncio.run(scenario())
    assert [d.text for d in deltas if d.kind == 'content'] == ['ok']
    assert len(calls) == 2
    assert sleeps == [1.0]


def test_async_achat_stream_midstream_error_is_not_retried():
    """★ 与同步客户端同一语义：已输出部分内容后断流不重连。"""
    httpx = pytest.importorskip('httpx')
    calls: List[int] = []

    class _BoomStream(httpx.AsyncByteStream):
        async def __aiter__(self):
            yield _sse_bytes(_chunk({'content': 'part'}))
            raise httpx.ReadError('mid-stream boom')

    def handler(request):
        calls.append(1)
        return httpx.Response(200, headers={'content-type': 'text/event-stream'},
                              stream=_BoomStream())

    async def scenario():
        client = _make_async_client(httpx, handler, retries=2)
        got: List[StreamDelta] = []
        try:
            with pytest.raises(RuntimeError, match='不再重试'):
                async for delta in client.achat_stream([Message.user('hi')]):
                    got.append(delta)
        finally:
            await client.aclose()
        return got

    got = asyncio.run(scenario())
    assert [d.text for d in got] == ['part']
    assert len(calls) == 1, '已经输出了 token，不能再重试'


# ==================== 脚本模式入口 ====================
def main() -> None:
    tests = [(k, v) for k, v in sorted(globals().items())
             if k.startswith('test_') and callable(v)]
    passed = failed = 0
    for name, fn in tests:
        try:
            fn()
            print(f'  [PASS] {name}')
            passed += 1
        except Exception as exc:  # noqa: BLE001 - 脚本模式汇总所有失败
            print(f'  [FAIL] {name}  ->  {type(exc).__name__}: {exc}')
            failed += 1
    print(f'\n{passed} passed, {failed} failed')


if __name__ == '__main__':
    main()
