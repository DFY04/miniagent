"""MCP 客户端：连一个 MCP server（stdio），把它的工具变成 MiniAgent 的 BaseTool。

════════════════════════════════════════════════════════════════════
【为什么这里有个"桥"（_Bridge）？—— 这是整个接入唯一难的地方】

    你的代码                     MCP SDK
    ─────────────                ─────────────
    Agent.run()      同步          stdio_client()      async
    BaseTool.call()  同步          session.call_tool() async

    中间必须有人把 async 变成 sync。

    做法：**开一个后台线程，线程里跑一个 asyncio 事件循环**，
          调用时把协程丢进去、同步等结果。

    ★★ 但不能简单地"在主线程建连接、在后台线程用" ——
       stdio_client / ClientSession 内部是 anyio 的 task group，
       它们的进入和退出【必须在同一个 task 里】。
       所以这里让一个常驻协程（_serve）自己进出，别处只通过队列投递请求。

        ┌──────────── 后台线程（自己的 event loop）────────────┐
        │  _serve():                                          │
        │    async with stdio_client(...) as (r, w):           │
        │      async with ClientSession(r, w) as session:      │  ← 进出在同一个 task
        │        await session.initialize()                    │
        │        while True:                                   │
        │          req = await queue.get()   ← 主线程投递        │
        │          session.call_tool(...)    → fut.set_result() │
        └──────────────────────────────────────────────────────┘

    ★ 为什么用 concurrent.futures.Future 而不是 asyncio.Future？
      因为等结果的是【同步】的主线程：`fut.result(timeout=...)` 会阻塞主线程，
      而 asyncio.Future 只能在事件循环里 await。

════════════════════════════════════════════════════════════════════
【用法】

    with MCPClient.stdio('npx', ['-y', '@modelcontextprotocol/server-filesystem', '/tmp'],
                         prefix='fs_') as mcp:
        agent = Agent(llm=llm, tools=mcp.tools)     # ★ 挂载，核心一行不用改
        list(agent.run([Message.user('列出 /tmp 下的文件')]))

    ★ 必须用 with：MCP server 是【子进程】，`__exit__` 里会关 session 并等它退出。
      不用 with 就会留下僵尸进程。
"""
from __future__ import annotations

import asyncio
import concurrent.futures
import math
import os
import time
import sys
import threading
from typing import Any, Dict, List, Optional, Sequence

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

from miniagent.mcp.adapter import MCPTool

__all__ = ['MCPClient']


# ============================================================================
#  同步桥：后台线程 + 常驻协程
# ============================================================================

def _positive_timeout(value: float) -> float:
    value = float(value)
    if not math.isfinite(value) or value <= 0:
        raise ValueError('MCP 超时必须是有限正数')
    return value


class _Bridge:
    """一个线程独占 session。排队和执行共享同一截止时间，超时不重试。"""

    def __init__(self, params, *, connect_timeout=30.0, call_timeout=60.0, errlog=None):
        self._ready = threading.Event()
        self._closed = threading.Event()
        self._dead = None
        self._loop = None
        self._worker = None
        self._tools = []
        self._timeout = _positive_timeout(call_timeout)
        connect_timeout = _positive_timeout(connect_timeout)
        self._thread = threading.Thread(target=self._run, args=(params, errlog),
                                        name='mcp-bridge', daemon=True)
        self._thread.start()
        try:
            if not self._ready.wait(connect_timeout):
                raise TimeoutError(f'MCP server {connect_timeout}s 内没有完成握手')
            if self._dead is not None:
                raise ConnectionError(f'MCP 握手失败：{self._dead}') from self._dead
        except BaseException:
            self.close()
            raise

    def _run(self, params, errlog):
        # asyncio.run 在同一线程等待异步上下文退出，再关闭事件循环。
        try:
            if errlog is None:
                with open(os.devnull, 'w', encoding='utf-8') as log:
                    asyncio.run(self._serve(params, log))
            else:
                asyncio.run(self._serve(params, errlog))
        except BaseException as exc:
            self._dead = exc
        finally:
            self._dead = self._dead or ConnectionError('MCP session 已结束')
            self._ready.set()

    async def _serve(self, params, errlog):
        self._loop = asyncio.get_running_loop()
        self._worker = asyncio.current_task()
        self._queue = asyncio.Queue(maxsize=32)
        if self._closed.is_set():
            return
        try:
            async with stdio_client(params, errlog=errlog) as (read, write):
                async with ClientSession(read, write) as session:
                    await session.initialize()
                    self._tools = list((await session.list_tools()).tools)
                    self._ready.set()
                    while not self._closed.is_set():
                        name, args, deadline, future = await self._queue.get()
                        if not future.set_running_or_notify_cancel():
                            continue
                        remaining = deadline - time.monotonic()
                        if self._closed.is_set():
                            future.set_exception(ConnectionError('MCP 会话已关闭'))
                            continue
                        if remaining <= 0:
                            # 尚未发往远端。与下面 wait_for 的执行中超时分开处理。
                            future.set_exception(TimeoutError(f'MCP 请求 {name} 排队超时，未执行'))
                            continue
                        try:
                            response = await asyncio.wait_for(
                                session.call_tool(name, args), timeout=remaining)
                        except asyncio.CancelledError:
                            future.set_exception(ConnectionError('MCP 会话已关闭'))
                            raise
                        except asyncio.TimeoutError:
                            future.set_exception(TimeoutError(f'MCP 调用 {name} 超时，远端状态未知'))
                        except Exception as exc:
                            future.set_exception(exc)
                        else:
                            future.set_result(response)
        finally:
            self._dead = ConnectionError('MCP session 已结束')
            while not self._queue.empty():
                *_, future = self._queue.get_nowait()
                if future.set_running_or_notify_cancel():
                    future.set_exception(ConnectionError('MCP 会话已关闭'))

    @property
    def tools(self) -> List[Any]:
        return self._tools

    def call_tool(self, name, args, *, timeout=None):
        if self._closed.is_set() or self._dead is not None:
            raise ConnectionError('MCP 客户端已关闭或断开')
        duration = self._timeout if timeout is None else _positive_timeout(timeout)
        deadline = time.monotonic() + duration
        future = concurrent.futures.Future()

        def enqueue():
            if self._closed.is_set() or self._dead is not None or self._queue.full():
                if future.set_running_or_notify_cancel():
                    future.set_exception(ConnectionError('MCP 会话不可用或队列已满'))
                return
            self._queue.put_nowait((name, args, deadline, future))

        try:
            self._loop.call_soon_threadsafe(enqueue)
        except RuntimeError as exc:
            raise ConnectionError('MCP 会话已关闭') from exc
        try:
            return future.result(timeout=max(0, deadline - time.monotonic()))
        except concurrent.futures.TimeoutError as exc:
            # Python 3.11+ 两类 TimeoutError 同名同类。保留工作线程已判定的原因。
            if future.done() and not future.cancelled() and future.exception() is exc:
                raise
            if future.cancel():
                raise TimeoutError(f'MCP 请求 {name} 排队超时，未执行') from exc
            raise TimeoutError(f'MCP 调用 {name} 超时，远端状态未知') from exc

    def close(self, *, timeout=10.0):
        if not self._closed.is_set():
            self._closed.set()
            if self._worker is not None and self._thread.is_alive():
                try:
                    self._loop.call_soon_threadsafe(self._worker.cancel)
                except RuntimeError:  # 正好已经退出
                    pass
        self._thread.join(timeout)
        if self._thread.is_alive():
            raise TimeoutError('MCP 后台线程未能及时退出')


class MCPClient:
    """连一个 MCP server，暴露成一组 BaseTool。

    ★ 用 context manager 使用，退出时自动关 session + 杀子进程。
    """

    def __init__(
        self,
        command: str,
        args: Sequence[str] = (),
        *,
        env: Optional[Dict[str, str]] = None,
        cwd: Optional[str] = None,
        prefix: str = '',
        connect_timeout: float = 30.0,
        verbose: bool = False,
        call_timeout: float = 60.0,
        allowed_tools: Optional[Sequence[str]] = None,
    ):
        """
        Args:
            command: 可执行文件，如 'python' / 'npx' / 'uvx'
            args:    参数列表
            env:     子进程环境变量（默认只补充 UTF-8，基础环境由 SDK 提供）
            cwd:     子进程工作目录
            prefix:  工具名前缀（多个 server 都有同名工具时用，如 'fs_'）
            verbose: True = 保留 MCP server 的 stderr（看它自己的日志/报错）
        """
        self.command = command
        self.args = list(args)
        self.cwd = cwd
        self.prefix = prefix
        self.connect_timeout = _positive_timeout(connect_timeout)
        self.call_timeout = _positive_timeout(call_timeout)
        if allowed_tools is not None and (isinstance(allowed_tools, str)
                or not all(isinstance(n, str) and n for n in allowed_tools)):
            raise ValueError('allowed_tools 必须是远端工具名列表')
        self.allowed_tools = None if allowed_tools is None else frozenset(allowed_tools)
        self.verbose = verbose

        # ★ 强制子进程用 UTF-8：Windows 默认 GBK，MCP 走 JSON/stdio，编码不对会直接炸。
        #   这跟 tools/sandbox.py 里设 PYTHONIOENCODING 是同一个道理。
        self.env = dict(env or {})
        self.env.setdefault('PYTHONIOENCODING', 'utf-8')

        self._bridge: Optional[_Bridge] = None
        self._tools: List[MCPTool] = []

    @classmethod
    def stdio(cls, command: str, args: Sequence[str] = (), **kwargs: Any) -> 'MCPClient':
        """便捷构造（stdio 传输）。"""
        return cls(command, args, **kwargs)

    # ------------------------------------------------------------------
    def __enter__(self) -> 'MCPClient':
        if self._bridge is not None:
            raise RuntimeError('不能重复进入同一个 MCPClient')
        params = StdioServerParameters(
            command=self.command,
            args=self.args,
            env=self.env,
            cwd=self.cwd,
            encoding='utf-8',
            encoding_error_handler='replace',
        )
        bridge = _Bridge(params, connect_timeout=self.connect_timeout,
                         call_timeout=self.call_timeout, errlog=sys.stderr if self.verbose else None)
        try:
            specs = bridge.tools
            if self.allowed_tools is not None:
                missing = self.allowed_tools.difference(t.name for t in specs)
                if missing:
                    raise ValueError(f'MCP 未提供所需工具：{sorted(missing)}')
                specs = [t for t in specs if t.name in self.allowed_tools]
            tools = [MCPTool(spec, bridge, prefix=self.prefix) for spec in specs]
            if len({t.name for t in tools}) != len(tools):
                raise ValueError('MCP 名称规范化后发生冲突，请通过 allowed_tools 选择')
        except BaseException:
            bridge.close()
            raise
        self._bridge, self._tools = bridge, tools
        return self

    def __exit__(self, *exc_info: Any) -> bool:
        if self._bridge is not None:
            self._bridge.close()
            self._bridge = None
        return False

    # ------------------------------------------------------------------
    @property
    def tools(self) -> List[MCPTool]:
        """挂到 Agent 上的工具列表。

        ★ 懒加载并【缓存】：这些 MCPTool 对象持有 bridge，
          必须在 with 块内使用（出了 with，bridge 已关闭）。
        """
        if self._bridge is None:
            raise RuntimeError('MCPClient 必须在 with 块内使用：服务器进程连着才有效')
        return list(self._tools)

    def tool_names(self) -> List[str]:
        return [t.name for t in self.tools]

    def call_tool(self, name: str, args: Optional[Dict[str, Any]] = None, *,
                  timeout: Optional[float] = None) -> str:
        """直接调一个远程工具（调试用，不走 Agent）。name 用【远程原名】。"""
        if self._bridge is None:
            raise RuntimeError('MCPClient 必须在 with 块内使用')
        from miniagent.mcp.adapter import result_to_text
        if self.allowed_tools is not None and name not in self.allowed_tools:
            raise PermissionError(f'MCP 未授权工具：{name}')
        if args is not None and not isinstance(args, dict):
            raise ValueError('MCP 工具参数必须是 JSON 对象')
        return result_to_text(self._bridge.call_tool(name, args or {}, timeout=timeout))

    def __repr__(self) -> str:
        state = 'open' if self._bridge is not None else 'closed'
        return f'MCPClient({self.command} {self.args!r}, {state}, tools={len(self._tools)})'
