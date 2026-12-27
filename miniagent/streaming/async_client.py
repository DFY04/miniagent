"""asyncio + httpx 版 LLM 客户端（AsyncLLMClient）。

【为什么不给同步客户端加一个 async chat()】
    同步实现基于 urllib，没有异步 IO；用 asyncio.to_thread 包一层只是「伪异步」，
    并发几十路就会把默认线程池占满，服务化场景下没有意义。httpx.AsyncClient
    原生支持异步流式，所以单独写一个客户端类。

【为什么 httpx 在这里是延迟依赖】
    pyproject 的核心依赖只有 datasets + python-dotenv，httpx 属于新增层的可选依赖。
    TECH_STACK 要求「可选依赖缺失时核心 import 不得失败」，所以本文件用
    try/except 导入 httpx：没装时 `from miniagent.streaming import AsyncLLMClient`
    仍然成功，只有真正调用 achat()/achat_stream() 时才报一条清晰的安装提示。

【为什么 SSE 解析不重写】
    逐行把 aiter_lines() 的结果补回 '\\n' 喂给 sse.parse_sse_lines()，让同步/异步
    两条链路共用同一套分帧/[DONE]/tool_call 合并规则。双实现最大的风险就是
    一处修了另一处没修，复用解析器直接从结构上避免。

【transport 可注入】
    测试用 httpx.MockTransport 回放 canned 响应，绝不联网；生产默认 transport，
    走真实 HTTPS。
"""
from __future__ import annotations

import asyncio
import json
from typing import Any, AsyncIterator, Awaitable, Callable, Dict, List, Optional

try:  # httpx 是可选依赖：缺失时 streaming 包仍要能 import
    import httpx
except ImportError:  # pragma: no cover - 当前环境有 httpx，不会走到
    httpx = None  # type: ignore[assignment]

from miniagent.core.message import Message
from miniagent.llm import LLMClient, _from_openai_message, _to_openai_messages
from miniagent.streaming.client import (
    _build_headers,
    _build_stream_body,
    _to_openai_tools,
)
from miniagent.streaming.sse import StreamDelta, parse_sse_lines


def _require_httpx():
    """取 httpx 模块；缺失时给出可执行的错误信息而不是 ModuleNotFoundError。"""
    if httpx is None:
        raise RuntimeError(
            'AsyncLLMClient 需要 httpx：请先安装 `pip install httpx`（可选依赖）')
    return httpx


class _RetryableStreamError(Exception):
    """内部信号：HTTP 5xx，值得整帧重试（此时还没 yield 过任何增量）。"""


class AsyncLLMClient(LLMClient):
    """异步版 LLM 客户端：achat() 非流式，achat_stream() 逐帧流式。

    Args:
        cfg: 与 LLMClient 相同的配置字典。
        transport: 可注入的 httpx transport（测试用 httpx.MockTransport）。
        sleep: 可注入的异步退避函数，默认 asyncio.sleep；测试注入假函数后
            重试分支既能断言等待序列，又不用真等。
    """

    def __init__(self, cfg: dict, *, transport: Any = None,
                 sleep: Optional[Callable[[float], Awaitable[None]]] = None):
        super().__init__(cfg)
        self._transport = transport
        self._sleep = sleep or asyncio.sleep
        self._client: Any = None

    # ---------------- 生命周期 ----------------
    def _httpx_client(self):
        """惰性创建 AsyncClient：避免在构造时绑定事件循环（测试常在不同 loop 里跑）。"""
        hx = _require_httpx()
        if self._client is None:
            kwargs: Dict[str, Any] = {'timeout': self.timeout}
            if self._transport is not None:
                kwargs['transport'] = self._transport
            self._client = hx.AsyncClient(**kwargs)
        return self._client

    async def aclose(self) -> None:
        """关闭底层连接池（服务化场景里应在应用 shutdown 时调用）。"""
        if self._client is not None:
            await self._client.aclose()
            self._client = None

    async def __aenter__(self) -> 'AsyncLLMClient':
        self._httpx_client()
        return self

    async def __aexit__(self, *exc_info: Any) -> None:
        await self.aclose()

    def _endpoint(self) -> str:
        return self._base_url().rstrip('/') + '/chat/completions'

    # ---------------- 非流式 ----------------
    def _chat_body(self, messages: List[Message],
                   tools: Optional[List[dict]]) -> Dict[str, Any]:
        body: Dict[str, Any] = {
            'model': self.model,
            'messages': _to_openai_messages(messages),
            'temperature': self.temperature,
            'stream': False,
        }
        if tools:
            body['tools'] = _to_openai_tools(tools)
        return body

    async def achat(self, messages: List[Message],
                    tools: Optional[List[dict]] = None) -> Message:
        """异步非流式调用；错误语义与同步 LLMClient.chat 一致。"""
        hx = _require_httpx()
        body = self._chat_body(messages, tools)
        url = self._endpoint()
        headers = _build_headers(self)

        last_error: Optional[BaseException] = None
        for attempt in range(self.retries + 1):
            try:
                resp = await self._httpx_client().post(url, json=body, headers=headers)
                if 400 <= resp.status_code < 500:
                    # key/参数错误：重试无意义，立刻失败。
                    raise RuntimeError(
                        f'模型接口返回 {resp.status_code}：{resp.text[:500]}')
                if resp.status_code >= 500:
                    last_error = RuntimeError(
                        f'HTTP {resp.status_code}：{resp.text[:200]}')
                else:
                    data = resp.json()
                    try:
                        message = data['choices'][0]['message']
                    except (KeyError, IndexError) as exc:
                        raise RuntimeError(
                            f'模型返回格式看不懂：{str(data)[:300]}') from exc
                    return _from_openai_message(message)
            except (hx.TransportError, TimeoutError) as exc:
                # 连接失败/超时是可重试的；4xx 的 RuntimeError 不在此列（直接上抛）。
                last_error = exc
            if attempt < self.retries:
                await self._sleep(2 ** attempt)

        raise RuntimeError(f'调用模型失败（已重试 {self.retries} 次）：{last_error}')

    # ---------------- 流式 ----------------
    async def _stream_once(self, url: str, body: Dict[str, Any],
                           headers: Dict[str, str]) -> AsyncIterator[StreamDelta]:
        """一次流式尝试：只在状态码 OK 之后才开始 yield。

        把 4xx 变成不可重试的 RuntimeError，把 5xx 变成内部可重试信号；
        这样外层 achat_stream 的 for 循环只在「还没输出任何增量」时重试。
        """
        hx = _require_httpx()
        async with self._httpx_client().stream('POST', url, json=body,
                                               headers=headers) as resp:
            if 400 <= resp.status_code < 500:
                raw = await resp.aread()
                detail = raw.decode('utf-8', 'replace')[:500]
                raise RuntimeError(f'模型接口返回 {resp.status_code}：{detail}')
            if resp.status_code >= 500:
                raw = await resp.aread()
                detail = raw.decode('utf-8', 'replace')[:200]
                raise _RetryableStreamError(f'HTTP {resp.status_code}：{detail}')

            async for line in resp.aiter_lines():
                if line is None:
                    continue
                # aiter_lines 已按 \n 切好并剥掉换行；补回 '\n' 让同一套解析器
                # 按行处理。一次喂一行，等价于同步链路的流式效果。
                for delta in parse_sse_lines([line + '\n']):
                    yield delta

    async def achat_stream(self, messages: List[Message],
                           tools: Optional[List[dict]] = None) -> AsyncIterator[StreamDelta]:
        """异步逐帧返回模型增量（用法：``async for d in client.achat_stream(...)``）。

        与同步 chat_stream 相同：5xx/超时在「尚未输出任何增量」时退避重试；
        一旦已经 yield 过 delta，再断流就抛 RuntimeError，避免重复输出。
        """
        hx = _require_httpx()
        body = _build_stream_body(self, messages, tools)
        url = self._endpoint()
        headers = _build_headers(self)

        last_error: Optional[BaseException] = None
        for attempt in range(self.retries + 1):
            emitted = False
            try:
                async for delta in self._stream_once(url, body, headers):
                    emitted = True
                    yield delta
                return
            except _RetryableStreamError as exc:
                last_error = exc
            except (hx.TransportError, TimeoutError) as exc:
                last_error = exc

            if emitted:
                raise RuntimeError(
                    f'流式读取中断（已输出部分内容，不再重试）：{last_error}') from last_error
            if attempt < self.retries:
                await self._sleep(2 ** attempt)

        raise RuntimeError(f'调用模型失败（已重试 {self.retries} 次）：{last_error}')


# 给类型检查/使用方一个明确入口：httpx 是否可用。
def httpx_available() -> bool:
    """当前环境是否装了 httpx（供 demo / 上层决定要不要走异步分支）。"""
    return httpx is not None


__all__ = ['AsyncLLMClient', 'httpx_available']
