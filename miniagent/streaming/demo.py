"""流式能力离线 demo：本地假 SSE server + StreamingLLMClient + StreamingAgent。

跑法（不需要任何 API key）：
    .venv\\Scripts\\python.exe -m miniagent.streaming.demo

【为什么 demo 要起真的 HTTP server，而不是直接喂字符串】
    只测解析器证明不了「客户端确实边收边处理」。起一个 127.0.0.1 上的
    http.server，按 token 分帧、每帧 flush，再用真实 urllib 读回来，整条链路
    （HTTP -> SSE 分帧 -> JSON -> StreamDelta -> Agent）才算真的跑过一遍。
    全程 loopback，不联网、不需要 key、不依赖任何外部服务。

【演示三件事】
    1. chat_stream 逐帧打印，并展示 tool_call 的 arguments 碎片如何拼成完整调用；
    2. StreamingAgent 完整循环：第 1 步流式拿到 tool_call -> 执行本地工具 ->
       第 2 步流式打印最终回答；
    3. AsyncLLMClient（httpx.AsyncClient）走同一套 SSE 解析器，顺便证明
       同步/异步两条链路语义一致。
"""
from __future__ import annotations

import json
import threading
import time
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any, Dict, Iterator, List, Optional

from miniagent.core.message import FunctionCall, Message
from miniagent.core.tool import BaseTool
from miniagent.streaming.agent import StreamingAgent, collect_message
from miniagent.streaming.client import StreamingLLMClient

# 假模型的两段脚本：第一段要求调工具，第二段（拿到工具结果后）逐 token 回答。
ANSWER_TOKENS = ['杭州', '今天', '晴', '，', '气温', '25°C', '，', '适合', '出门', '。']
TOOL_ARGUMENT_FRAGMENTS = ['{"city":', ' "杭州"', '}']


def _chunk(delta: Optional[dict] = None, finish: Optional[str] = None,
           usage: Optional[dict] = None) -> Dict[str, Any]:
    payload: Dict[str, Any] = {
        'choices': [{'delta': delta or {}, 'finish_reason': finish}],
    }
    if usage:
        payload['usage'] = usage
    return payload


def _sse(payload: Dict[str, Any]) -> bytes:
    # 注意：真实 SSE 帧以空行结尾；客户端解析器按 \n 切行，这里保持一致。
    return ('data: ' + json.dumps(payload, ensure_ascii=False) + '\n\n').encode('utf-8')


def _tool_call_frames() -> Iterator[bytes]:
    """模拟一次流式工具调用：id/name 首帧到达，arguments 分三段吐。"""
    yield _sse(_chunk({'tool_calls': [{
        'index': 0,
        'id': 'call_demo_1',
        'type': 'function',
        'function': {'name': 'get_weather', 'arguments': ''},
    }]}))
    for fragment in TOOL_ARGUMENT_FRAGMENTS:
        yield _sse(_chunk({'tool_calls': [{
            'index': 0, 'function': {'arguments': fragment},
        }]}))
    yield _sse(_chunk({}, finish='tool_calls'))
    yield _sse(_chunk(usage={'prompt_tokens': 42, 'completion_tokens': 12,
                             'total_tokens': 54}))
    yield b'data: [DONE]\n\n'


def _answer_frames() -> Iterator[bytes]:
    """模拟逐 token 回答（每帧一个 token，最后给 finish + usage）。"""
    for token in ANSWER_TOKENS:
        yield _sse(_chunk({'content': token}))
    yield _sse(_chunk({}, finish='stop'))
    yield _sse(_chunk(usage={'prompt_tokens': 88, 'completion_tokens': 17,
                             'total_tokens': 105}))
    yield b'data: [DONE]\n\n'


class _FakeSSEHandler(BaseHTTPRequestHandler):
    """一个只会说 OpenAI 兼容协议的最小服务端。

    用 stream 参数区分流式/非流式；用「历史里有没有 tool 消息」区分
    这次该回工具调用还是回最终回答 —— 行为足够真，但完全离线。
    """

    protocol_version = 'HTTP/1.0'   # 不用 chunked：写完直接关连接，客户端读到 EOF

    def log_message(self, *args: Any) -> None:  # noqa: D102 - 静默访问日志
        pass

    def do_POST(self) -> None:  # noqa: N802 - BaseHTTPRequestHandler 约定名
        length = int(self.headers.get('Content-Length') or 0)
        raw = self.rfile.read(length)
        try:
            body = json.loads(raw.decode('utf-8'))
        except (ValueError, UnicodeDecodeError):
            body = {}

        if not body.get('stream'):
            # 非流式分支：给 AsyncLLMClient.achat() 用。
            payload = json.dumps({
                'choices': [{'message': {'content': '（非流式）异步调用成功',
                                         'tool_calls': []}}],
            }, ensure_ascii=False).encode('utf-8')
            self.send_response(200)
            self.send_header('Content-Type', 'application/json; charset=utf-8')
            self.send_header('Content-Length', str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)
            return

        messages = body.get('messages') or []
        has_tool_result = any(m.get('role') == 'tool' for m in messages)
        self.send_response(200)
        self.send_header('Content-Type', 'text/event-stream; charset=utf-8')
        self.send_header('Cache-Control', 'no-cache')
        self.end_headers()
        frames = _answer_frames() if has_tool_result else _tool_call_frames()
        for frame in frames:
            self.wfile.write(frame)
            self.wfile.flush()
            # 稍微慢一点，肉眼能看出「逐帧到达」而不是一次性打印。
            time.sleep(0.01)


_LOOPBACK_OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}))


def _loopback_opener(url: str, raw: bytes, headers: Dict[str, str],
                     timeout: float) -> Iterator[bytes]:
    """绕过系统代理的 urllib opener：demo 只允许打 127.0.0.1。

    默认 urlopen 会读 HTTP_PROXY 等环境变量；公司/本机若配了代理，
    loopback 请求可能被转给代理而失败，所以这里显式清空 ProxyHandler。
    """
    req = urllib.request.Request(url, data=raw, headers=headers, method='POST')

    def _iter() -> Iterator[bytes]:
        with _LOOPBACK_OPENER.open(req, timeout=timeout) as resp:
            for line in resp:
                yield line

    return _iter()


class GetWeatherTool(BaseTool):
    """demo 用的本地工具：不联网，纯粹证明 tool_call 被真的执行了。"""

    name = 'get_weather'
    description = '查询指定城市的天气'
    parameters = {
        'type': 'object',
        'properties': {'city': {'type': 'string', 'description': '城市名'}},
        'required': ['city'],
    }

    def call(self, params) -> str:
        args = self.parse_params(params)
        return f'{args.get("city", "?")}：晴，25°C'


def _make_client(base_url: str) -> StreamingLLMClient:
    cfg = {
        'model': 'fake-stream-model',
        'api_key': 'demo-key',          # 假 key，只为让 Authorization 头走一遍
        'model_server': base_url,
        'retries': 1,
        'timeout': 10.0,
    }
    return StreamingLLMClient(cfg, opener=_loopback_opener)


def _demo_raw_stream(client: StreamingLLMClient) -> None:
    print('=' * 72)
    print('[1] chat_stream 原始增量：逐帧打印 + 一次工具调用的碎片拼接')
    print('=' * 72)

    deltas = []
    for delta in client.chat_stream([Message.user('杭州天气怎么样？')]):
        deltas.append(delta)
        if delta.kind == 'content':
            print(delta.text, end='', flush=True)
        elif delta.kind == 'tool_call':
            print(f'  <- tool_call 碎片 index={delta.index} {delta.data}')
        elif delta.kind == 'finish':
            print(f'  <- finish {delta.data}')
        elif delta.kind == 'usage':
            print(f'  <- usage {delta.data}')

    message = collect_message(deltas)
    call = message.calls[0]
    print(f'\n  拼好的调用：{call.name}({call.arguments})')
    print(f'  usage 没有丢：{message.extra.get("usage")}')


def _demo_agent(client: StreamingLLMClient) -> None:
    print()
    print('=' * 72)
    print('[2] StreamingAgent：流式工具调用 -> 执行工具 -> 流式最终回答')
    print('=' * 72)

    agent = StreamingAgent(
        client,
        system_message='你是一个天气助手；需要数据时调用工具。',
        tools=[GetWeatherTool()],
        max_steps=3,
    )

    printed: List[str] = []

    def on_delta(text: str) -> None:
        printed.append(text)
        print(text, end='', flush=True)

    for msg in agent.run([Message.user('杭州今天天气？')], on_delta=on_delta):
        if msg.calls:
            calls = '; '.join(f'{c.name}({c.arguments})' for c in msg.calls)
            print(f'\n  <- step {msg.step}: assistant 请求工具 {calls}')
        elif msg.role == 'function':
            print(f'  <- step {msg.step}: 工具 {msg.name} 返回 {msg.content}')
        else:
            print(f'\n  <- step {msg.step}: 最终回答（{len(printed)} 个 token 增量）')


def _demo_async(base_url: str) -> None:
    print()
    print('=' * 72)
    print('[3] AsyncLLMClient：httpx.AsyncClient + 同一套 SSE 解析（asyncio）')
    print('=' * 72)

    try:
        import asyncio

        import httpx
    except ImportError:
        print('  跳过：当前环境未安装 httpx')
        return

    from miniagent.streaming.async_client import AsyncLLMClient

    async def _run() -> None:
        # 直接指定 transport（HTTPTransport）绕开代理环境变量，保持全 loopback。
        client = AsyncLLMClient(
            {'model': 'fake-stream-model', 'api_key': 'demo-key',
             'model_server': base_url, 'retries': 0},
            transport=httpx.AsyncHTTPTransport(),
        )
        try:
            # 造一段「工具已经执行完」的历史，让假服务端回最终回答的 token 流。
            history = [
                Message.user('杭州天气怎么样？'),
                Message.assistant('', function_call=FunctionCall(
                    name='get_weather', arguments='{"city": "杭州"}')),
                Message.function(name='get_weather', content='杭州：晴，25°C'),
            ]
            parts: List[str] = []
            async for delta in client.achat_stream(history):
                if delta.kind == 'content':
                    parts.append(delta.text)
                    print(delta.text, end='', flush=True)
            print(f'\n  <- 异步流式拼接结果：{"".join(parts)!r}')
            reply = await client.achat([Message.user('用一句话总结')])
            print(f'  <- achat 非流式：{reply.content}')
        finally:
            await client.aclose()

    asyncio.run(_run())


def main() -> int:
    server = ThreadingHTTPServer(('127.0.0.1', 0), _FakeSSEHandler)
    port = server.server_address[1]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    base_url = f'http://127.0.0.1:{port}/v1'
    print(f'离线假 SSE server: {base_url}（无 API key，全 loopback）')

    try:
        client = _make_client(base_url)
        _demo_raw_stream(client)
        _demo_agent(client)
        _demo_async(base_url)
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)

    print()
    print('demo 结束：整条链路未依赖任何外部服务。')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
