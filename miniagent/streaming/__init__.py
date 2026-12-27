"""miniagent.streaming —— 流式 + 异步内核（L1）。

这一层只新增文件、不修改既有模块：在 core.Agent / llm.LLMClient 之上补上
「SSE 增量解析 + token 级流式 + asyncio 客户端 + 流式 Agent 循环」。

对外的稳定接口（L2 server 只依赖这里）：
    StreamDelta / parse_sse_lines          —— SSE 分帧与语义化
    StreamingLLMClient                     —— 同步流式客户端（继承 LLMClient）
    AsyncLLMClient                         —— 异步客户端（httpx，可注入 transport）
    StreamingAgent / collect_message       —— run() 语义与 Agent 一致的流式 Agent

模块没有 import 时副作用；httpx 缺失时 AsyncLLMClient 仍可 import，只在真正
调用时才提示安装（满足「可选依赖缺失核心 import 不失败」的约束）。
"""
from __future__ import annotations

from miniagent.streaming.agent import StreamingAgent, collect_message
from miniagent.streaming.async_client import AsyncLLMClient
from miniagent.streaming.client import StreamingLLMClient
from miniagent.streaming.sse import StreamDelta, parse_sse_lines

__all__ = [
    'StreamDelta',
    'parse_sse_lines',
    'StreamingLLMClient',
    'AsyncLLMClient',
    'StreamingAgent',
    'collect_message',
]
