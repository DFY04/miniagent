"""OpenAI 兼容 SSE 流的增量解析。

【为什么要单独一层】
    从网络字节流到「一个 token 的增量」之间，其实隔着三件容易搅在一起的事：
      1. SSE 分帧：跨 chunk 的半行、\\r\\n、空行/注释行（keepalive）、data: 前缀；
      2. JSON 解码：每个 data 行是一个 JSON chunk，坏帧要能跳过而不是炸掉整条流；
      3. 语义映射：把 OpenAI chunk 翻译成 content / tool_call / usage / finish 四类增量。
    把这三件事收敛进一个纯函数 generator，好处是：解析逻辑可以脱离网络用
    canned bytes 单测；同步客户端、异步客户端（逐行喂进来）可以复用同一套规则，
    不会出现「同步能过、异步把 [DONE] 当 JSON 崩掉」这种双实现漂移。

【设计取舍】
    - 本解析器只做「翻译」，不碰 socket、不抛网络异常：
      重试/中断属于客户端层的关注点，留在 client.py，解析层保持无副作用好测。
    - 按行解析而不是严格按 SSE 事件（空行分隔）聚合：OpenAI 兼容服务每个事件
      只有一行 data，按行处理少一层状态；多行 data 的极端情况不在契约内。
    - 非 UTF-8 字节用增量解码器：一个中文字符占 3 字节，chunk 边界可能正好切在
      字符中间，逐 chunk 直接 decode 会得到 \\ufffd（替换符），token 就花掉了。
"""
from __future__ import annotations

import codecs
import json
from dataclasses import dataclass, field
from typing import Any, Dict, Iterable, Iterator, Union

# SSE 的字段前缀。注意规范里冒号后面可以没有空格（data:{...} 也合法），所以
# 解析时先认前缀，再对 payload 做 strip()。
_DATA_PREFIX = 'data:'
_DONE_PAYLOAD = '[DONE]'


@dataclass
class StreamDelta:
    """流式响应里的一帧增量（语义化后的最小单位）。

    为什么用 data: dict 而不是给每种 kind 建一个 dataclass：
      四类增量的字段差异很大（content 是 text，tool_call 是 index + name/argument
      碎片，usage 是 token 统计，finish 是结束原因），而消费方（Agent / server）
      通常只关心其中一两类。统一成一个扁结构 + data 字典，既保证类型注解可用，
      又不会逼调用方为几种很少用的 kind 写分支。kind 的取值就是契约：
      'content' | 'tool_call' | 'usage' | 'finish'。
    """

    kind: str                      # 'content' | 'tool_call' | 'usage' | 'finish'
    text: str = ''                 # kind='content' 时的文本增量
    index: int = 0                 # kind='tool_call' 时的序号（并行工具调用靠它分组）
    data: Dict[str, Any] = field(default_factory=dict)
    #  ↑ 默认工厂而不是默认字面量：{} 作为默认值会在所有实例间共享，一个实例
    #    改了 data 会污染后续所有实例（dataclass 的可变默认值经典坑）。


def _deltas_from_json(payload: str) -> Iterator[StreamDelta]:
    """把一个 data 行里的 JSON chunk 翻译成 0..N 个 StreamDelta。

    OpenAI 的一帧长这样（字段大多可缺省）：
        {"choices":[{"delta":{"content":"你"}}],
         "usage": {...}}                      # 仅在最后一帧、且开了 include_usage 时出现

    非 data 行、坏 JSON、结构不认识的帧都静默跳过：流式场景下宁可丢一帧，
    也不能因为服务端插了一行 keepalive 就把整轮对话炸掉。
    """
    try:
        chunk = json.loads(payload)
    except json.JSONDecodeError:
        return
    if not isinstance(chunk, dict):
        return

    for choice in chunk.get('choices') or []:
        if not isinstance(choice, dict):
            continue
        delta = choice.get('delta') or {}
        if not isinstance(delta, dict):
            delta = {}

        content = delta.get('content')
        if content:
            yield StreamDelta(kind='content', text=content)

        # tool_calls 是「碎片式」的：name 通常第一帧整段到达，arguments 是
        # 一个字符/一段 JSON 地往外吐（函数可能很大），必须由消费方按 index 拼接。
        for tool_call in delta.get('tool_calls') or []:
            if not isinstance(tool_call, dict):
                continue
            try:
                index = int(tool_call.get('index') or 0)
            except (TypeError, ValueError):
                index = 0
            function = tool_call.get('function') or {}
            if not isinstance(function, dict):
                function = {}

            data: Dict[str, Any] = {}
            if tool_call.get('id'):
                data['id'] = tool_call['id']     # 只在首帧出现，用来回填 tool_call_id
            if function.get('name'):
                data['name'] = function['name']
            if function.get('arguments') is not None:
                data['arguments'] = function['arguments']  # 可能是空串，也要保留
            yield StreamDelta(kind='tool_call', index=index, data=data)

        finish_reason = choice.get('finish_reason')
        if finish_reason:
            yield StreamDelta(kind='finish', data={'finish_reason': finish_reason})

    # usage 帧的 choices 是空数组，所以放在 choices 循环外处理。
    usage = chunk.get('usage')
    if isinstance(usage, dict):
        yield StreamDelta(kind='usage', data=dict(usage))


def _deltas_from_line(line: str) -> Iterator[StreamDelta]:
    """解析一个「完整的 SSE 行」（不含行尾 \\n）。"""
    line = line.rstrip('\r')            # 兼容 CRLF：去掉行尾的 \\r
    if not line or line.startswith(':'):
        return                          # 空行 / 注释行（服务端心跳 : keepalive）
    if not line.startswith(_DATA_PREFIX):
        return                          # event: / id: / retry: 等字段与增量无关
    payload = line[len(_DATA_PREFIX):].strip()
    if not payload:
        return
    if payload == _DONE_PAYLOAD:
        # [DONE] 不是 JSON，但它是「流正常结束」的明确信号；标成 finish 让上层
        # 知道不会再帧了（有些服务只发 [DONE] 而不发 finish_reason）。
        yield StreamDelta(kind='finish', data={'done': True})
        return
    yield from _deltas_from_json(payload)


def parse_sse_lines(lines: Iterable[Union[bytes, str]]) -> Iterator[StreamDelta]:
    """解析 OpenAI 兼容的 SSE 流，逐帧产出 StreamDelta。

    Args:
        lines: 任意粒度的字节块 / 文本块迭代器。**不要求**按行对齐：
            网络层一次 read 可能拿到半行，也可能一次拿到多行。解析器内部按
            '\\n' 缓冲切割，跨 chunk 的半行会自动拼起来；结尾没有换行的最后
            一行也会被 flush。

    Yields:
        StreamDelta：content / tool_call / usage / finish 四类增量。

    Notes:
        - 输入可以是 bytes 或 str 混合；bytes 用 UTF-8 增量解码，跨 chunk 的
          多字节字符不会碎成替换符。
        - 坏 JSON 帧被跳过而不是抛异常：流式接口里 keepalive/非标准帧很常见。
    """
    decoder = codecs.getincrementaldecoder('utf-8')('replace')
    buffer = ''

    for chunk in lines:
        if isinstance(chunk, (bytes, bytearray)):
            buffer += decoder.decode(bytes(chunk))
        else:
            buffer += chunk
        while '\n' in buffer:
            line, buffer = buffer.split('\n', 1)
            yield from _deltas_from_line(line)

    # 收尾：可能还有一个字符没 decode 出来，以及最后一行可能没有换行符。
    buffer += decoder.decode(b'', final=True)
    if buffer:
        yield from _deltas_from_line(buffer)
