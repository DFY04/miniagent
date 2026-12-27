"""流式 LLM 客户端：在既有 LLMClient 之上只加「逐增量读取」。

【为什么继承而不是另起炉灶】
    配置解析（provider/model/key/timeout/retries）和 Message -> OpenAI messages
    的转换已经在 llm.py 里被 332 条测试覆盖过了。流式只差两件事：
      - 请求体加 stream=True（+ stream_options.include_usage）；
      - 响应不再整体 json.loads，而是边读边解析成 StreamDelta。
    所以这里继承 LLMClient：chat() 原封不动沿用父类实现（契约要求「非流式行为
    与老 LLMClient 完全一致」），只新增 chat_stream()。

【HTTP 层为什么可注入】
    重试语义（401/400 不重试、5xx/超时退避重试）和 SSE 分帧（半行、[DONE]、
    tool_call 碎片）都需要可复现的失败时序。如果直接打真网，测试既不能离线，
    也造不出「第一次 500、第二次成功」这种序列。opener 只负责「发请求 + 返回
    字节块迭代器」，重试/解析逻辑全在本文件，注入一个假 opener 就能全离线验证。
"""
from __future__ import annotations

import itertools
import json
import time
import urllib.error
import urllib.request
from typing import Any, Callable, Dict, Iterable, Iterator, List, Optional, Union

from miniagent.core.message import Message
from miniagent.llm import LLMClient, _to_openai_messages
from miniagent.streaming.sse import StreamDelta, parse_sse_lines

# opener 的契约：URL、(已编码的)请求体、请求头、超时 -> 字节块/文本行迭代器。
# 返回迭代器（而不是 list）是为了让生产实现能边收边吐；测试注入 list 也可以。
StreamOpener = Callable[[str, bytes, Dict[str, str], float],
                        Iterable[Union[bytes, str]]]


def _default_opener(url: str, raw: bytes, headers: Dict[str, str],
                    timeout: float) -> Iterable[bytes]:
    """默认 HTTP 层：urllib 流式读行。

    为什么按行 yield 而不是 read(N)：
        SSE 本身就是按行分帧的，HTTPResponse 的迭代器内部用 readline，服务端
        一 flush 就返回；read(N) 则要等凑满 N 字节，尾部小帧的延迟会明显变大。
        解析层反正也要按行切，这里按行交出去正好少一次再拆包。
    """
    req = urllib.request.Request(url, data=raw, headers=headers, method='POST')

    def _iter() -> Iterator[bytes]:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            for line in resp:
                yield line

    return _iter()


def _to_openai_tools(tools: List[dict]) -> List[dict]:
    """把 Agent 的工具 schema 转成 OpenAI tools 参数（与 llm.py 中 chat() 一致）。"""
    return [
        {'type': 'function', 'function': {
            'name': t['name'],
            'description': t.get('description', ''),
            'parameters': t.get('parameters', {'type': 'object', 'properties': {}}),
        }}
        for t in tools
    ]


def _build_headers(client: LLMClient) -> Dict[str, str]:
    """构造请求头。Accept 声明成 event-stream，方便服务端/中间层别缓冲。"""
    headers = {
        'Content-Type': 'application/json; charset=utf-8',
        'Accept': 'text/event-stream',
    }
    if client.api_key:
        headers['Authorization'] = f'Bearer {client.api_key}'
    return headers


def _build_stream_body(client: LLMClient, messages: List[Message],
                       tools: Optional[List[dict]]) -> Dict[str, Any]:
    """流式请求体。与父类 chat() 的 body 保持同构，只把 stream 打开。"""
    body: Dict[str, Any] = {
        'model': client.model,
        'messages': _to_openai_messages(messages),
        'temperature': client.temperature,
        'stream': True,
        # ★ 不开 include_usage，很多 OpenAI 兼容服务就不回最后一帧的 usage；
        #   不认识的实现会忽略这个字段，所以打开它的成本很低。
        'stream_options': {'include_usage': True},
    }
    if tools:
        body['tools'] = _to_openai_tools(tools)
    return body


def _read_http_error(exc: urllib.error.HTTPError) -> str:
    """尽量读出 HTTP 错误体（key 错/参数错时服务端会告诉我们原因）。"""
    try:
        return exc.read().decode('utf-8', 'replace')[:500]
    except Exception:  # noqa: BLE001 - 错误体读不到不能盖过原始 HTTP 错误
        return str(exc)


class StreamingLLMClient(LLMClient):
    """在 LLMClient 上增加 chat_stream()；chat() 继续走父类的非流式实现。

    Args:
        cfg: 与 LLMClient 完全相同的配置字典（model/model_server/api_key/...）。
        opener: 可注入的 HTTP 层，默认 urllib 流式读行。测试用它回放 bytes。
        sleep: 可注入的退避等待函数，默认 time.sleep。测试注入假函数后既能断言
            「等了多久」，又不用真等 1+2 秒（沿用 test_p07_retry 的技巧）。
    """

    def __init__(self, cfg: dict, *, opener: Optional[StreamOpener] = None,
                 sleep: Optional[Callable[[float], None]] = None):
        super().__init__(cfg)
        self.opener: StreamOpener = opener or _default_opener
        self._sleep = sleep or time.sleep

    def _endpoint(self) -> str:
        return self._base_url().rstrip('/') + '/chat/completions'

    def chat_stream(self, messages: List[Message],
                    tools: Optional[List[dict]] = None) -> Iterator[StreamDelta]:
        """逐帧返回模型增量；yield 到 finish 帧即结束。

        错误语义与父类 _post 严格一致：
            - 4xx（key 错 / 参数错）是我们自己的问题，重试没用 -> 直接 RuntimeError；
            - 5xx / 连接失败 / 超时 -> 指数退避重试（retries 次），仍失败再报错。

        ★ 重要边界：重试只发生在「还没吐出任何增量」之前。
          流式响应一旦已经 yield 过 token，重连会把同一段输出重复给用户，
          所以中途断流直接抛 RuntimeError('流式读取中断')，不做重试。
        """
        body = _build_stream_body(self, messages, tools)
        raw = json.dumps(body, ensure_ascii=False).encode('utf-8')
        url = self._endpoint()
        headers = _build_headers(self)

        last_error: Optional[BaseException] = None
        for attempt in range(self.retries + 1):
            try:
                chunks = iter(self.opener(url, raw, headers, self.timeout))
                try:
                    # 先拉第一块：把「连不上/4xx/5xx」在 yield 任何东西之前
                    # 暴露出来，才有机会安全重试。
                    first = next(chunks)
                except StopIteration:
                    return  # 服务端合法地返回了空流
            except urllib.error.HTTPError as exc:
                detail = _read_http_error(exc)
                if 400 <= exc.code < 500:
                    raise RuntimeError(f'模型接口返回 {exc.code}：{detail}') from exc
                last_error = exc
            except (urllib.error.URLError, TimeoutError) as exc:
                last_error = exc
            else:
                # 已经拿到第一块，后面的错误不能再重试（否则用户会看到重复 token）。
                stream = itertools.chain([first], chunks)
                try:
                    yield from parse_sse_lines(stream)
                except (urllib.error.HTTPError, urllib.error.URLError,
                        TimeoutError) as exc:
                    raise RuntimeError(f'流式读取中断：{exc}') from exc
                return

            if attempt < self.retries:
                self._sleep(2 ** attempt)

        raise RuntimeError(f'调用模型失败（已重试 {self.retries} 次）：{last_error}')
