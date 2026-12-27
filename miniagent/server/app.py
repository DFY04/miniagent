"""FastAPI 应用：把 Agent 包成 HTTP/SSE 服务（L2 交付面）。

【端点（TECH_STACK §3.2）】
    GET  /health                    -> {"status": "ok", "version": ...}
    POST /v1/runs                   -> 202 {"run_id", "session_id"}（立即返回）
    GET  /v1/runs/{run_id}/events   -> text/event-stream
    GET  /v1/runs/{run_id}          -> 运行状态 + 最终答案（非流式兜底）

【为什么 POST 要后台线程】
    一轮 Agent 可能要跑几秒到几十秒。同步跑会让 POST 连接一直挂着，既
    违背「立即返回 run_id」的契约，也没法并发多个 run。所以每个 run
    一个独立线程 + 一份独立事件缓冲，POST 只做「注册 + 启动」。

【为什么 SSE 自己手写（不用 sse-starlette）】
    SSE 协议本身只有两行格式：``event: 名字`` + ``data: 单行 JSON``。
    自己写反而能精确控制三件框架包起来就不好改的事：
      ① 新客户端先重放历史事件，再跟实时流（晚连上也不丢事件）；
      ② 15 秒没新事件发 ``: keepalive`` 注释，避免代理/网关掐连接；
      ③ 未知 run_id 直接在流里发 error 事件。
    也少一个「sse-starlette 与 starlette 版本耦合」的坑。

【并发安全】
    RunRecord 自带 Condition：run 线程 publish 事件 -> notify；SSE 生成器
    wait_for_events -> 被唤醒。两个并发 run 各有各的 record，天然不串线。
"""
from __future__ import annotations

import json
import threading
import time
import uuid
from typing import Any, Iterator

from fastapi import FastAPI, HTTPException
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

from miniagent import __version__
from miniagent.server.runner import DefaultRunner, RunEvent, Runner
from miniagent.server.sessions import SessionStore

# SSE 默认心跳间隔（秒）。15s 是业界常见值：小于大多数网关的 30~60s 空闲超时。
DEFAULT_KEEPALIVE_SECONDS = 15.0

# 运行状态机：queued -> running -> completed / error
_TERMINAL_STATUSES = ('completed', 'error')


# ---------------------------------------------------------------------------
#  运行记录：一份 run 的事件缓冲 + 状态
# ---------------------------------------------------------------------------
class RunRecord:
    """一次 run 的全部状态。

    events 是「只追加」的完整事件列表：SSE 客户端无论早连晚连，都能从
    第 0 条开始重放。这也是「晚连上不丢事件」的实现方式。
    """

    def __init__(self, run_id: str, session_id: str, question: str, max_steps: int) -> None:
        self.run_id = run_id
        self.session_id = session_id
        self.question = question
        self.max_steps = max_steps
        self.status = 'queued'
        self.stop_reason: str | None = None
        self.final_answer: str = ''
        self.error: str | None = None
        self.created_at = time.time()
        self.finished_at: float | None = None
        self.condition = threading.Condition(threading.RLock())
        self.events: list[RunEvent] = []
        self._closed = False

    # ---------------- 事件写入 ----------------
    def publish(self, event: RunEvent) -> None:
        """追加一个事件并唤醒所有等待中的 SSE 生成器。

        自动补 run_id：runner 不知道自己的 run_id（那是 HTTP 层分配的），
        这里统一注入，客户端才能把事件和 run 对上号。
        """
        data: dict[str, Any] = dict(event.data)
        data.setdefault('run_id', self.run_id)
        stored = RunEvent(event.event, data)

        with self.condition:
            self.events.append(stored)
            if (
                event.event == 'message'
                and data.get('role') == 'assistant'
                and data.get('content')
            ):
                self.final_answer = str(data['content'])
            if event.event == 'error':
                self.error = str(data.get('message') or data.get('type') or 'unknown error')
            if event.event == 'run_end':
                status = str(data.get('status') or 'ok')
                self.status = 'completed' if status in ('ok', 'completed', 'done') else 'error'
                self.stop_reason = data.get('stop_reason')
                if self.status == 'error' and not self.error:
                    self.error = data.get('error') or self.stop_reason
                self.finished_at = time.time()
                self._closed = True
            self.condition.notify_all()

    def set_status(self, status: str) -> None:
        with self.condition:
            self.status = status
            self.condition.notify_all()

    @property
    def closed(self) -> bool:
        with self.condition:
            return self._closed

    def ensure_closed(self) -> None:
        """兜底：run 线程异常退出/没产 run_end 也必须把流关掉，否则客户端挂死。"""
        with self.condition:
            if self._closed:
                return
            self._closed = True
            if self.status not in _TERMINAL_STATUSES:
                self.status = 'error'
            self.finished_at = time.time()
            self.condition.notify_all()

    # ---------------- SSE 读取 ----------------
    def wait_for_events(self, index: int, timeout: float) -> tuple[list[RunEvent], bool]:
        """等「第 index 条之后」的新事件，最多等 timeout 秒。

        Returns:
            (从 index 开始的新事件列表, 流是否已经结束)
        """
        deadline = time.monotonic() + timeout
        with self.condition:
            while len(self.events) <= index and not self._closed:
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    break
                self.condition.wait(remaining)
            return list(self.events[index:]), self._closed

    def snapshot(self) -> dict[str, Any]:
        """给 GET /v1/runs/{id} 的只读快照。"""
        with self.condition:
            return {
                'run_id': self.run_id,
                'session_id': self.session_id,
                'question': self.question,
                'status': self.status,
                'stop_reason': self.stop_reason,
                'final_answer': self.final_answer or None,
                'error': self.error,
                'max_steps': self.max_steps,
                'events_count': len(self.events),
                'created_at': self.created_at,
                'finished_at': self.finished_at,
            }


class RunRegistry:
    """run_id -> RunRecord 的线程安全注册表。"""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._runs: dict[str, RunRecord] = {}

    def create(self, *, session_id: str | None, question: str, max_steps: int) -> RunRecord:
        run_id = uuid.uuid4().hex
        sid = session_id or uuid.uuid4().hex
        record = RunRecord(run_id, sid, question, max_steps)
        with self._lock:
            self._runs[run_id] = record
        return record

    def get(self, run_id: str) -> RunRecord | None:
        with self._lock:
            return self._runs.get(run_id)

    def __len__(self) -> int:
        with self._lock:
            return len(self._runs)


# ---------------------------------------------------------------------------
#  请求体
# ---------------------------------------------------------------------------
class RunRequest(BaseModel):
    """POST /v1/runs 的 body。"""

    question: str = Field(min_length=1, description='用户问题（非空）')
    session_id: str | None = Field(
        default=None, min_length=1, description='会话 id；不传则自动生成（多轮对话要传）'
    )
    max_steps: int = Field(default=10, ge=1, le=50, description='最多几步（默认 10）')


# ---------------------------------------------------------------------------
#  SSE 编码
# ---------------------------------------------------------------------------
def _jsonable(obj: Any) -> Any:
    """json.dumps 的兜底：事件里万一带了 Message / FunctionCall 也能序列化。"""
    if hasattr(obj, 'to_dict'):
        return obj.to_dict()
    return str(obj)


def format_sse(event: RunEvent) -> str:
    """把一个 RunEvent 编成 SSE 报文。

    固定形状：``event: xxx\\ndata: {单行 JSON}\\n\\n``。
    json.dumps 会把字符串内部的换行转义成 ``\\n``，所以 data 永远是单行 ——
    这正是 SSE 协议要求（多行要写多个 data: 行，客户端会拼起来，很坑）。
    """
    data = json.dumps(event.data, ensure_ascii=False, default=_jsonable)
    return f'event: {event.event}\ndata: {data}\n\n'


def _sse_headers() -> dict[str, str]:
    """禁掉中间层缓存/缓冲：否则 nginx 可能把事件攒一坨才吐给浏览器。"""
    return {
        'Cache-Control': 'no-cache, no-transform',
        'Connection': 'keep-alive',
        'X-Accel-Buffering': 'no',
    }


def _sse_event_stream(record: RunRecord, keepalive_seconds: float) -> Iterator[str]:
    """先重放已缓冲事件，再跟实时流，空闲超时发 keepalive。

    这是「断线重连友好」的实现：新客户端从 index=0 开始，把所有历史事件
    重放一遍，然后阻塞等待新事件；run 结束后自然 return，连接关闭。
    """
    index = 0
    last_keepalive = time.monotonic()
    while True:
        elapsed = time.monotonic() - last_keepalive
        timeout = max(0.0, keepalive_seconds - elapsed)
        pending, closed = record.wait_for_events(index, timeout)

        if pending:
            index += len(pending)
            for event in pending:
                yield format_sse(event)
            last_keepalive = time.monotonic()
            continue

        if closed:
            return

        # 没有新事件、流也没结束 -> 发一行 SSE 注释保活（客户端会忽略）
        yield ': keepalive\n\n'
        last_keepalive = time.monotonic()


def _error_event(run_id: str, message: str, *, kind: str = 'UnknownRun') -> RunEvent:
    return RunEvent(
        'error',
        {'type': kind, 'message': message, 'run_id': run_id},
    )


# ---------------------------------------------------------------------------
#  run 工作线程
# ---------------------------------------------------------------------------
def _execute_run(
    record: RunRecord,
    runner: Runner,
    question: str,
    max_steps: int,
) -> None:
    """后台线程主体：消费 runner 的事件 -> publish；异常 -> error + run_end。"""
    try:
        record.set_status('running')
        record.publish(
            RunEvent(
                'run_start',
                {
                    'session_id': record.session_id,
                    'question': question,
                    'max_steps': max_steps,
                    'status': 'running',
                },
            )
        )

        saw_run_end = False
        for event in runner.run(question, record.session_id, max_steps):
            if not isinstance(event, RunEvent):
                raise TypeError(
                    f'Runner 必须产出 RunEvent，收到 {type(event).__name__}'
                )
            record.publish(event)
            if event.event == 'run_end':
                saw_run_end = True

        # 自定义 Runner 可能不产 run_end：这里补一个，保证每个流都有明确终点
        if not saw_run_end:
            record.publish(
                RunEvent(
                    'run_end',
                    {
                        'status': 'ok',
                        'final_answer': record.final_answer or None,
                        'session_id': record.session_id,
                    },
                )
            )
    except Exception as exc:  # noqa: BLE001 - 任何执行器错误都要变成客户端可见事件
        record.publish(
            RunEvent(
                'error',
                {
                    'type': type(exc).__name__,
                    'message': str(exc),
                    'session_id': record.session_id,
                },
            )
        )
        record.publish(
            RunEvent(
                'run_end',
                {
                    'status': 'error',
                    'error': str(exc),
                    'session_id': record.session_id,
                },
            )
        )
    finally:
        record.ensure_closed()


# ---------------------------------------------------------------------------
#  应用工厂
# ---------------------------------------------------------------------------
def create_app(
    *,
    runner: Runner | None = None,
    session_store: SessionStore | None = None,
    llm_factory: Any | None = None,
    tools: list[Any] | None = None,
    keepalive_seconds: float = DEFAULT_KEEPALIVE_SECONDS,
) -> FastAPI:
    """构造 FastAPI 应用。

    所有依赖都能注入，是为了测试能塞假 LLM / 假 Runner / 临时 SessionStore，
    这样整条链路（含后台线程和 SSE）都能离线跑。

    Args:
        runner: 自定义执行器；不传就建 DefaultRunner。
        session_store: 会话存储；不传就建纯内存的。
        llm_factory: 传给 DefaultRunner 的 ``() -> llm``（测试用假 LLM）。
        tools: DefaultRunner 挂的工具。
        keepalive_seconds: SSE 心跳间隔；默认 15s，测试会调小。
    """
    store = session_store if session_store is not None else SessionStore()
    active_runner: Runner = (
        runner
        if runner is not None
        else DefaultRunner(store, llm_factory=llm_factory, tools=tools)
    )
    registry = RunRegistry()
    if keepalive_seconds <= 0:
        keepalive_seconds = DEFAULT_KEEPALIVE_SECONDS

    app = FastAPI(
        title='MiniAgent Server',
        version=__version__,
        description='MiniAgent 的 HTTP/SSE 服务层：后台线程跑 run，事件流式回传。',
    )

    # 状态挂在 app.state 上：测试和运维脚本都能直接拿到内部对象
    app.state.session_store = store
    app.state.runner = active_runner
    app.state.registry = registry
    app.state.keepalive_seconds = keepalive_seconds

    @app.get('/health')
    def health() -> dict[str, Any]:
        """存活探针：不碰 Agent、不碰 LLM，只证明进程活着。"""
        return {'status': 'ok', 'version': __version__}

    @app.post('/v1/runs', status_code=202)
    def create_run(payload: RunRequest) -> dict[str, str]:
        """注册一个 run 并立刻返回（真正的执行在后台线程）。"""
        record = registry.create(
            session_id=payload.session_id,
            question=payload.question,
            max_steps=payload.max_steps,
        )
        thread = threading.Thread(
            target=_execute_run,
            args=(record, active_runner, payload.question, payload.max_steps),
            name=f'miniagent-run-{record.run_id}',
            daemon=True,  # 进程退出时别被跑飞的 run 拖住
        )
        thread.start()
        return {'run_id': record.run_id, 'session_id': record.session_id}

    @app.get('/v1/runs/{run_id}')
    def get_run(run_id: str) -> dict[str, Any]:
        """非流式兜底：查状态和最终答案。"""
        record = registry.get(run_id)
        if record is None:
            raise HTTPException(status_code=404, detail=f'run {run_id!r} 不存在')
        return record.snapshot()

    @app.get('/v1/runs/{run_id}/events')
    def get_run_events(run_id: str) -> StreamingResponse:
        """SSE：先重放缓冲，再跟实时事件。

        未知 run_id 不返回 404，而是在流里发一个 error 事件：
        浏览器 EventSource 拿不到 404 的响应体，发事件才是客户端能看见的。
        （状态查询端点仍然严格 404。）
        """
        record = registry.get(run_id)
        if record is None:
            message = f'run {run_id!r} 不存在'

            def _unknown_run_stream() -> Iterator[str]:
                yield format_sse(_error_event(run_id, message))

            return StreamingResponse(
                _unknown_run_stream(),
                media_type='text/event-stream',
                headers=_sse_headers(),
            )

        return StreamingResponse(
            _sse_event_stream(record, keepalive_seconds),
            media_type='text/event-stream',
            headers=_sse_headers(),
        )

    return app


# uvicorn / Docker 的入口：`uvicorn miniagent.server.app:app`。
# 语义上只是「建一个默认配置的 app 对象」，不启线程、不连网络，
# 因此 import 时创建它是安全的（测试 import 也不会留下后台任务）。
app = create_app()
