"""EventBus → OpenTelemetry 桥（L3 的核心：不改 core 一行，白拿标准 trace）。

【为什么是「桥」而不是「在 Agent 里埋 OTel」】
    core/mem_agent.py 已经把 7 个关键节点 emit 到 EventBus 了（RUN_START / LLM_START /
    LLM_END / TOOL_START / TOOL_END / STEP_END / RUN_END，另有 LLM_RETRY）。
    可观测性天然是「横切关注点」，正确做法是再挂一个订阅者，而不是往主循环里塞
    OpenTelemetry API —— 这样 core 不认识 OTel、关掉观测零成本，也满足「不得修改
    既有文件」的硬约束。

【事件 → span 的映射（以 mem_agent.py 的真实 payload 为准）】
    RUN_START (无字段)                 → 开 agent.run
    LLM_START (step, messages)         → 开 agent.step(step) + llm.chat；顺便把
                                         输入 prompt 估成 input_tokens（LLM_END 只带输出）
    LLM_END   (reply)                  → 关 llm.chat；写 token / cost.usd / model
    TOOL_START(name, args)             → 开 tool.call（parent = 当前 step）
    TOOL_END  (name, result)           → 关 tool.call；耗时入 histogram；失败标 ERROR
    STEP_END  (step)                   → 关 agent.step
    RUN_END   (reason)                 → 关掉所有还开着的 span，最后关 agent.run
    LLM_RETRY (attempt, wait, error)   → 在当前 llm.chat 上 add_event（重试不该产生新 span）

【乱序 / 缺失事件怎么办（EventBus 是同步派发，但没有事务保证）】
    Agent 某条路径可能只发 LLM_END 不发 STEP_END（无工具调用直接 RUN_END），
    也可能因为异常根本没发 RUN_END。桥的每个 handler 都：
        ① 用 ``_ensure_run`` / ``_ensure_step`` 懒创建缺失的父 span；
        ② 关闭 span 前检查 ``is_recording()``，绝不二次 end；
        ③ 整体包一层 try/except —— 观测失败只能被吞掉，绝不能反过来影响主流程
          （EventBus 自己也会隔离异常并 print，那样测试日志会变脏）。
"""
from __future__ import annotations

import time
import weakref
from typing import Any, Callable, Dict, List, Optional, Tuple

from opentelemetry import trace
from opentelemetry.context import Context
from opentelemetry.trace import Span, Status, StatusCode

from miniagent.core.context import estimate_tokens
from miniagent.core.hooks import EventType

from .cost import Cost, cost_of
from .metrics import Metrics
from .tracing import (
    ATTR_AGENT_STEP,
    ATTR_COST_USD,
    ATTR_INPUT_TOKENS,
    ATTR_OPERATION_NAME,
    ATTR_OUTPUT_TOKENS,
    ATTR_REQUEST_MODEL,
    ATTR_RUN_REASON,
    ATTR_TOOL_NAME,
    ATTR_TOOL_TYPE,
    SPAN_AGENT_RUN,
    SPAN_AGENT_STEP,
    SPAN_LLM_CHAT,
    SPAN_TOOL_CALL,
    TRACER_NAME,
    record_span_error,
    setup_tracing,
)

__all__ = ['Observability', 'attach', 'shutdown']

# 保护机制中止时生成器可能正常返回，仍需将 agent.run 标为 ERROR。
_ABORT_REASONS = frozenset({
    'budget', 'loop', 'rejected', 'rollback_budget', 'max_steps', 'checkpoint_error',
    'tool_budget', 'exception',
})

# 默认展示在 span 树里的 tool result 截断长度（属性值太长会污染 trace）
_MAX_ATTR_TEXT = 200


class Observability:
    """把 EventBus 事件翻译成 OTel span + metrics 的订阅者集合。

    典型用法::

        bus = EventBus()
        obs = attach(bus, provider=setup_tracing(exporter=InMemorySpanExporter()))
        agent = Agent(llm=..., bus=bus, ...)
        list(agent.run([Message.user('...')]))
        obs.shutdown()

    构造只做装配，``attach(bus)`` 才真正订阅 —— 和 Tracer / Budget 的风格保持一致。
    """

    def __init__(
        self,
        provider: Any = None,
        meter_provider: Any = None,
        *,
        cost_table: Optional[Dict[str, Dict[str, float]]] = None,
        model: str = 'qwen-plus',
        service_name: str = 'miniagent',
        reader: Any = None,
    ) -> None:
        """
        Args:
            provider: 显式传入的 ``TracerProvider``（通常是 ``setup_tracing()`` 的返回值）。
                不传则新建一个默认 Console exporter 的 provider（本地调试方便）。
            meter_provider: 显式传入的 ``MeterProvider``。不传则新建（内存 reader）。
            cost_table: 自定义价格表，覆盖 ``MODEL_PRICES``；用于私有部署 / 测试。
            model: 默认模型名。事件 payload 里没有模型字段，而模型决定单价；
                真实项目里应传 Agent 实际使用的模型（或让 LLM 适配器写进 reply.extra）。
            service_name: provider 需要新建时使用的 service.name。
            reader: 只给「内部新建 MeterProvider」时使用，可注入 InMemoryMetricReader。
        """
        self.service_name = service_name
        self.model = model or 'unknown'
        self.cost_table = dict(cost_table) if cost_table else None

        self.provider = provider if provider is not None else setup_tracing(service_name)
        self.tracer = self.provider.get_tracer(TRACER_NAME)
        self.metrics = Metrics(
            meter_provider,
            service_name=service_name,
            reader=reader,
        )

        self._buses: List[int] = []
        self._handlers: Dict[int, List[Callable[..., None]]] = {}
        self._closed = False
        self._errors: List[str] = []

        self._reset_run_state()
        self._reset_totals()

    # ==================== 挂载 / 关闭 ====================
    def attach(self, bus: Any) -> 'Observability':
        """订阅 EventBus 上的全部 L3 相关事件（幂等：同一个 bus 重复 attach 不会重复记账）。"""
        if bus is None:
            return self
        if id(bus) in self._buses:
            return self

        bindings: Tuple[Tuple[EventType, Callable[..., None]], ...] = (
            (EventType.RUN_START, self._on_run_start),
            (EventType.LLM_START, self._on_llm_start),
            (EventType.LLM_END, self._on_llm_end),
            (EventType.TOOL_START, self._on_tool_start),
            (EventType.TOOL_END, self._on_tool_end),
            (EventType.STEP_END, self._on_step_end),
            (EventType.RUN_END, self._on_run_end),
            (EventType.LLM_RETRY, self._on_llm_retry),
        )
        handlers: List[Callable[..., None]] = []
        for event_type, handler in bindings:
            guarded = self._guard(handler)
            bus.subscribe(event_type, guarded)
            handlers.append(guarded)
        self._buses.append(id(bus))
        self._handlers[id(bus)] = handlers
        self._closed = False
        return self

    def shutdown(self) -> None:
        """收尾：关闭所有还开着的 span，flush / shutdown provider。可重复调用。"""
        if self._closed:
            return
        self._closed = True
        try:
            self._close_run(reason='shutdown', status_error=False)
        except Exception as exc:  # noqa: BLE001
            self._record_internal_error('shutdown', exc)
        for provider in (self.provider, self.metrics.provider):
            try:
                provider.force_flush()
            except Exception:  # noqa: BLE001 - 老版本 SDK / 假 provider 没有 force_flush
                pass
            try:
                provider.shutdown()
            except Exception:  # noqa: BLE001 - 重复 shutdown 不该抛
                pass
        self._buses.clear()
        self._handlers.clear()

    @property
    def errors(self) -> List[str]:
        """桥内部被吞掉的异常（正常情况下应为空列表，供测试 / 排障断言）。"""
        return list(self._errors)

    def summary(self) -> Dict[str, Any]:
        """本轮统计汇总（demo 打印用；测试也可直接断言）。

        统计窗口是「最近一轮 run」（RUN_START 清零）—— 和 trace 的单轮视角一致。
        """
        return {
            'service_name': self.service_name,
            'model': self.model,
            'runs': self._runs,
            'steps': self._steps,
            'llm_calls': self._llm_calls,
            'tool_calls': self._tool_calls,
            'retries': self._retries,
            'input_tokens': self._input_tokens,
            'output_tokens': self._output_tokens,
            'total_tokens': self._input_tokens + self._output_tokens,
            'cost_usd': self._cost_usd,
            'last_run_reason': self._last_run_reason,
            'open_spans': self._open_span_count(),
            'errors': list(self._errors),
        }

    # ==================== 事件处理器 ====================
    def _on_run_start(self, **kw: Any) -> None:
        """新的一轮 run：先把没正常收尾的上一轮关掉（防 span 泄漏），再清零重开。"""
        if self._run_span is not None:
            self._close_run(reason='incomplete', status_error=False)
        self._reset_run_state()
        self._reset_totals()
        self._runs += 1
        self._ensure_run()

    def _on_llm_start(self, **kw: Any) -> None:
        self._ensure_run()
        # 上一条 LLM_END 丢了：先把旧 span 收掉，避免两个 llm.chat span 同时 recording
        if self._llm_span is not None:
            self._discard_llm_span(note='missing_llm_end')
        step = kw.get('step')
        self._ensure_step(step)

        messages = kw.get('messages') or []
        self._pending_input_tokens = sum(
            estimate_tokens(getattr(m, 'content', '') or '') for m in messages
        )
        self._llm_span = self._start_child_span(
            SPAN_LLM_CHAT,
            step_ctx=True,
            attributes={
                ATTR_OPERATION_NAME: 'chat',
                ATTR_REQUEST_MODEL: self.model,
                ATTR_AGENT_STEP: self._current_step,
            },
        )
        self._llm_started = time.perf_counter()

    def _on_llm_end(self, **kw: Any) -> None:
        reply = kw.get('reply')
        output_text = _reply_text(reply)
        output_tokens = estimate_tokens(output_text)
        input_tokens = self._pending_input_tokens
        self._pending_input_tokens = 0

        model = _reply_model(reply) or self.model
        usage = _reply_usage(reply)
        if usage is not None:
            # 真实 usage 优先于估算：适配器如果透传了 API 的 usage，就用真值。
            input_tokens = usage.get('input', input_tokens)
            output_tokens = usage.get('output', output_tokens)

        cost = self._cost(model, input_tokens, output_tokens)

        span = self._llm_span
        if span is None:
            # LLM_START 缺失（乱序 / 手工 emit）：补一个位置正确的 llm.chat，
            # 耗时无从得知，按 0 记，但 token / cost 仍然入账。
            step = getattr(reply, 'step', None)
            self._ensure_run()
            self._ensure_step(step)
            span = self._start_child_span(
                SPAN_LLM_CHAT,
                step_ctx=True,
                attributes={
                    ATTR_OPERATION_NAME: 'chat',
                    ATTR_REQUEST_MODEL: model,
                    ATTR_AGENT_STEP: self._current_step,
                },
            )
            duration = 0.0
        else:
            duration = max(0.0, time.perf_counter() - (self._llm_started or time.perf_counter()))

        _set_attributes(
            span,
            {
                ATTR_REQUEST_MODEL: model,
                ATTR_INPUT_TOKENS: int(input_tokens),
                ATTR_OUTPUT_TOKENS: int(output_tokens),
                ATTR_AGENT_STEP: self._current_step,
                ATTR_COST_USD: round(float(cost), 12),
                'gen_ai.usage.total_tokens': int(input_tokens) + int(output_tokens),
                'cost.known': bool(cost.known),
            },
        )
        _end_span(span, StatusCode.OK)

        self._llm_span = None
        self._llm_started = None
        self._llm_calls += 1
        self._input_tokens += max(0, int(input_tokens))
        self._output_tokens += max(0, int(output_tokens))
        self._cost_usd += float(cost)
        self.metrics.record_llm(model, input_tokens, output_tokens, duration, float(cost))

    def _on_tool_start(self, **kw: Any) -> None:
        self._ensure_run()
        self._ensure_step(self._current_step)
        name = str(kw.get('name') or 'unknown')
        span = self._start_child_span(
            SPAN_TOOL_CALL,
            step_ctx=True,
            attributes={
                ATTR_OPERATION_NAME: 'execute_tool',
                ATTR_TOOL_NAME: name,
                ATTR_TOOL_TYPE: 'function',
                ATTR_AGENT_STEP: self._current_step,
                'miniagent.tool.arguments': _short_text(kw.get('args')),
            },
        )
        self._tool_stack.append((span, time.perf_counter(), name))

    def _on_tool_end(self, **kw: Any) -> None:
        name = str(kw.get('name') or 'unknown')
        result = kw.get('result')
        span, started, matched_name = self._pop_tool_span(name)
        if span is None:
            # TOOL_END 先于 TOOL_START（乱序 / 手工 emit）：懒补一个零耗时 span，
            # 保证「调过工具」这件事一定能在 trace 里看到。
            self._ensure_run()
            self._ensure_step(self._current_step)
            span = self._start_child_span(
                SPAN_TOOL_CALL,
                step_ctx=True,
                attributes={
                    ATTR_OPERATION_NAME: 'execute_tool',
                    ATTR_TOOL_NAME: name,
                    ATTR_TOOL_TYPE: 'function',
                    ATTR_AGENT_STEP: self._current_step,
                },
            )
            duration = 0.0
        else:
            duration = max(0.0, time.perf_counter() - started)

        failed = _tool_result_failed(result)
        _set_attributes(
            span,
            {
                ATTR_TOOL_NAME: matched_name or name,
                'miniagent.tool.success': not failed,
                'miniagent.tool.result_chars': len(str(result or '')),
                'miniagent.tool.duration_ms': round(duration * 1000.0, 3),
            },
        )
        if failed:
            # mem_agent 会把工具异常转成字符串 observation（主循环不抛），
            # 这里把字符串重新包成异常，才能在 trace 里留下 error span + exception 事件。
            record_span_error(span, RuntimeError(_short_text(result)))
            _end_span(span, StatusCode.ERROR)
        else:
            _end_span(span, StatusCode.OK)

        self._tool_calls += 1
        self.metrics.record_tool(matched_name or name, duration)

    def _on_step_end(self, **kw: Any) -> None:
        step = kw.get('step')
        self._ensure_run()
        span = self._step_spans.get(_step_key(step))
        if span is None:
            span = self._ensure_step(step)
        duration = max(0.0, time.perf_counter() - self._step_started.pop(_step_key(step), time.perf_counter()))
        _set_attributes(
            span,
            {
                ATTR_AGENT_STEP: self._current_step,
                'agent.step.duration_ms': round(duration * 1000.0, 3),
            },
        )
        _end_span(span, StatusCode.OK)
        self._step_spans.pop(_step_key(step), None)

    def _on_run_end(self, **kw: Any) -> None:
        reason = str(kw.get('reason') or 'unknown')
        self._close_run(reason=reason, status_error=reason in _ABORT_REASONS)

    def _on_llm_retry(self, **kw: Any) -> None:
        """LLM_RETRY：重试是「同一次 llm.chat 内部的事」，add_event 而不是新开 span。"""
        self._ensure_run()
        target = self._llm_span if self._llm_span is not None else self._run_span
        if target is None:
            return
        self._retries += 1
        attempt = kw.get('attempt')
        wait = kw.get('wait')
        error = kw.get('error')
        _add_event(
            target,
            'llm.retry',
            {
                'attempt': attempt,
                'wait_s': wait,
                'error': _short_text(error),
            },
        )
        if self._llm_span is not None:
            _set_attributes(self._llm_span, {'llm.retry.count': self._retries})

    # ==================== span 生命周期 ====================
    def _ensure_run(self) -> Optional[Span]:
        """拿 run span；缺失（RUN_START 丢了）就补一个根 span。"""
        if self._run_span is None:
            self._run_span = self.tracer.start_span(
                SPAN_AGENT_RUN,
                context=Context(),  # 显式空 context：agent.run 永远是根 span
                attributes={
                    ATTR_OPERATION_NAME: 'invoke_agent',
                    ATTR_REQUEST_MODEL: self.model,
                    'gen_ai.system': 'miniagent',
                },
            )
            self._run_started = time.perf_counter()
        return self._run_span

    def _ensure_step(self, step: Any) -> Optional[Span]:
        """拿该 step 号的 agent.step span；没有就建（回滚重进同一 step 时换新 span）。"""
        run = self._ensure_run()
        if run is None:
            return None
        key = _step_key(step)
        existing = self._step_spans.get(key)
        if existing is not None:
            if existing.is_recording():
                return existing
            # 同一 step 已被结束（回滚重跑）→ 重新开一个，并留下痕迹
            self._step_spans.pop(key, None)
        span = self.tracer.start_span(
            SPAN_AGENT_STEP,
            context=trace.set_span_in_context(run, Context()),
            attributes={
                ATTR_OPERATION_NAME: 'invoke_agent',
                ATTR_AGENT_STEP: key,
                ATTR_REQUEST_MODEL: self.model,
            },
        )
        self._step_spans[key] = span
        self._step_started[key] = time.perf_counter()
        self._current_step = key
        # 注意：steps 数的是「开了几个 agent.step span」，不是「收到几个 STEP_END」——
        # Agent 在「没有工具调用、直接给最终答案」的那一步会跳过 STEP_END（LLM_END 后
        # 立刻 RUN_END），按 END 数会少一步，看板上看起来像漏了一步。
        self._steps += 1
        return span

    def _start_child_span(
        self,
        name: str,
        *,
        step_ctx: bool,
        attributes: Dict[str, Any],
    ) -> Span:
        """在当前 step（没有 step 就挂 run）下面开一个子 span。"""
        parent_ctx = self._parent_context(step_ctx)
        return self.tracer.start_span(name, context=parent_ctx, attributes=attributes)

    def _parent_context(self, step_ctx: bool) -> Context:
        if step_ctx:
            step_span = self._step_spans.get(_step_key(self._current_step))
            if step_span is not None:
                return trace.set_span_in_context(step_span, Context())
        run = self._ensure_run()
        if run is None:
            return Context()
        return trace.set_span_in_context(run, Context())

    def _close_run(self, reason: str, status_error: bool) -> None:
        """关闭还开着的 llm / tool / step span，再关 run span（子 span 必须先结束）。"""
        if self._llm_span is not None:
            self._discard_llm_span(note='missing_llm_end')
        while self._tool_stack:
            span, started, name = self._tool_stack.pop()
            duration = max(0.0, time.perf_counter() - started)
            _set_attributes(
                span,
                {
                    ATTR_TOOL_NAME: name,
                    'miniagent.tool.success': False,
                    'miniagent.tool.duration_ms': round(duration * 1000.0, 3),
                    'miniagent.tool.incomplete': True,
                },
            )
            record_span_error(span, RuntimeError('TOOL_END 缺失，工具调用未正常收尾'))
            _end_span(span, StatusCode.ERROR)
            self.metrics.record_tool(name, duration)

        for key, span in list(self._step_spans.items()):
            _set_attributes(span, {'agent.step.incomplete': True})
            _end_span(span, StatusCode.UNSET)
        self._step_spans.clear()
        self._step_started.clear()

        run = self._run_span
        if run is None:
            return
        duration = max(0.0, time.perf_counter() - (self._run_started or time.perf_counter()))
        _set_attributes(
            run,
            {
                ATTR_RUN_REASON: reason,
                'agent.run.steps': self._steps,
                'agent.run.llm_calls': self._llm_calls,
                'agent.run.tool_calls': self._tool_calls,
                'agent.run.retries': self._retries,
                'agent.run.duration_ms': round(duration * 1000.0, 3),
                ATTR_INPUT_TOKENS: self._input_tokens,
                ATTR_OUTPUT_TOKENS: self._output_tokens,
                ATTR_COST_USD: round(self._cost_usd, 12),
            },
        )
        if status_error:
            _set_attributes(run, {'agent.run.aborted': True})
            record_span_error(run, RuntimeError(f'run 被中止：{reason}'))
            _end_span(run, StatusCode.ERROR)
        else:
            _end_span(run, StatusCode.OK)
        self.metrics.record_run(duration, reason)

        self._run_span = None
        self._run_started = None
        self._current_step = None
        self._last_run_reason = reason

    def _discard_llm_span(self, note: str) -> None:
        """LLM_END 缺失时收掉开着的 llm.chat 并标成不完整。

        token 只把已经估算出的输入量记在 span 属性上：没有 LLM_END 就拿不到输出，
        不能凭空把这一次调用算进成本（宁可少算，也不要把账做假）。
        """
        span = self._llm_span
        if span is None:
            return
        input_tokens = self._pending_input_tokens
        _set_attributes(
            span,
            {
                ATTR_INPUT_TOKENS: int(input_tokens),
                'llm.incomplete': True,
                'llm.incomplete.note': note,
            },
        )
        record_span_error(span, RuntimeError(f'LLM_END 缺失（{note}）'))
        _end_span(span, StatusCode.ERROR)
        self._llm_span = None
        self._llm_started = None
        self._pending_input_tokens = 0

    def _pop_tool_span(self, name: str) -> Tuple[Optional[Span], float, str]:
        """按工具名弹出最近一个未收尾的 tool span（并行 / 嵌套调用也不会串）。"""
        for index in range(len(self._tool_stack) - 1, -1, -1):
            span, started, stack_name = self._tool_stack[index]
            if stack_name == name:
                del self._tool_stack[index]
                return span, started, stack_name
        if self._tool_stack:
            return self._tool_stack.pop()
        return None, time.perf_counter(), name

    # ==================== 内部工具 ====================
    def _cost(self, model: str, input_tokens: int, output_tokens: int) -> Cost:
        return cost_of(model, input_tokens, output_tokens, table=self.cost_table)

    def _guard(self, handler: Callable[..., None]) -> Callable[..., None]:
        """包一层异常隔离：观测失败只能记录，绝不能抛回 EventBus / 主循环。"""

        def wrapper(**kwargs: Any) -> None:
            try:
                handler(**kwargs)
            except Exception as exc:  # noqa: BLE001 - 可观测性必须 fail-open
                self._record_internal_error(getattr(handler, '__name__', 'handler'), exc)

        return wrapper

    def _record_internal_error(self, where: str, exc: BaseException) -> None:
        self._errors.append(f'{where}: {type(exc).__name__}: {exc}')

    def _open_span_count(self) -> int:
        count = 0
        if self._run_span is not None:
            count += 1
        if self._llm_span is not None:
            count += 1
        count += len([s for s in self._step_spans.values() if s.is_recording()])
        count += len(self._tool_stack)
        return count

    def _reset_run_state(self) -> None:
        self._run_span: Optional[Span] = None
        self._run_started: Optional[float] = None
        self._current_step: Optional[int] = None
        self._step_spans: Dict[int, Span] = {}
        self._step_started: Dict[int, float] = {}
        self._llm_span: Optional[Span] = None
        self._llm_started: Optional[float] = None
        self._pending_input_tokens: int = 0
        self._tool_stack: List[Tuple[Span, float, str]] = []
        self._last_run_reason: str = 'unknown'

    def _reset_totals(self) -> None:
        self._runs = 0
        self._steps = 0
        self._llm_calls = 0
        self._tool_calls = 0
        self._retries = 0
        self._input_tokens = 0
        self._output_tokens = 0
        self._cost_usd = 0.0


# ==================== 模块级便捷入口 ====================
# 这里用 WeakSet 而不是 list：模块级 attach() 创建的实例常被直接丢弃，
# 用强引用会在进程里越攒越多；shutdown() 只负责"还活着的"实例。
_INSTANCES: 'weakref.WeakSet[Observability]' = weakref.WeakSet()


def attach(
    bus: Any,
    provider: Any = None,
    meter_provider: Any = None,
    *,
    cost_table: Optional[Dict[str, Dict[str, float]]] = None,
    model: str = 'qwen-plus',
    service_name: str = 'miniagent',
    reader: Any = None,
) -> Observability:
    """创建 ``Observability`` 并挂到 ``bus`` 上（契约里的便捷入口）。

    额外参数 ``cost_table`` / ``model`` / ``reader`` 是 §3.3 之外的扩展（默认值可用），
    不改变契约签名的主干：``attach(bus, provider=None)`` 仍然成立。
    """
    obs = Observability(
        provider=provider,
        meter_provider=meter_provider,
        cost_table=cost_table,
        model=model,
        service_name=service_name,
        reader=reader,
    )
    obs.attach(bus)
    _INSTANCES.add(obs)
    return obs


def shutdown() -> None:
    """关闭当前进程里通过模块级 ``attach()`` 创建的所有实例（幂等）。"""
    for obs in list(_INSTANCES):
        try:
            obs.shutdown()
        except Exception:  # noqa: BLE001 - 逐个收尾，一个失败不影响其余
            pass
    _INSTANCES.clear()


# ==================== 小工具 ====================
def _step_key(step: Any) -> int:
    """把事件里的 step 归一化成 int（缺失 / 脏数据统一按 0）。"""
    try:
        return int(step)
    except (TypeError, ValueError):
        return 0


def _reply_text(reply: Any) -> str:
    """从 reply 里取文本；兼容 Message、str、None（事件可能是手工 emit 的）。"""
    if reply is None:
        return ''
    if isinstance(reply, str):
        return reply
    content = getattr(reply, 'content', '')
    return content if isinstance(content, str) else str(content or '')


def _reply_usage(reply: Any) -> Optional[Dict[str, int]]:
    """从 ``reply.extra['usage']`` 读真实 token 用量（有就优先于估算）。"""
    extra = getattr(reply, 'extra', None)
    if not isinstance(extra, dict):
        return None
    usage = extra.get('usage')
    if not isinstance(usage, dict):
        return None
    try:
        input_tokens = usage.get('input_tokens', usage.get('prompt_tokens'))
        output_tokens = usage.get('output_tokens', usage.get('completion_tokens'))
        if input_tokens is None or output_tokens is None:
            return None
        return {'input': int(input_tokens), 'output': int(output_tokens)}
    except (TypeError, ValueError):
        return None


def _reply_model(reply: Any) -> Optional[str]:
    extra = getattr(reply, 'extra', None)
    if isinstance(extra, dict):
        model = extra.get('model')
        if model:
            return str(model)
    return None


def _tool_result_failed(result: Any) -> bool:
    """按 mem_agent 的失败文案判断工具是否失败。

    mem_agent._execute 把异常和「工具不存在」都转成固定前缀的字符串 observation：
        ``工具 `xxx` 执行失败：...`` / ``错误：没有名为 `xxx` 的工具...``
    这里只认这两种前缀，避免把工具正常返回里出现的 "错误" 二字误判成失败。
    """
    text = str(result or '')
    return text.startswith('工具 `') or text.startswith(('错误：', '[MCP 错误]'))


def _short_text(value: Any, limit: int = _MAX_ATTR_TEXT) -> str:
    """把任意对象转成适合做 span 属性的短字符串。"""
    try:
        text = value if isinstance(value, str) else str(value)
    except Exception:  # noqa: BLE001
        text = f'<{type(value).__name__}>'
    return text if len(text) <= limit else text[: limit - 3] + '...'


def _set_attributes(span: Any, attributes: Dict[str, Any]) -> None:
    """批量写属性；单个坏值不能把整批（以及主流程）带崩。"""
    for key, value in attributes.items():
        if value is None:
            continue
        try:
            span.set_attribute(key, value)
        except Exception:  # noqa: BLE001
            pass


def _add_event(span: Any, name: str, attributes: Dict[str, Any]) -> None:
    try:
        span.add_event(name, {k: v for k, v in attributes.items() if v is not None})
    except Exception:  # noqa: BLE001
        pass


def _end_span(span: Any, status_code: StatusCode) -> None:
    """给 span 定状态并结束；已经结束的 span 不能二次 end（会告警 / 抛错）。

    已经通过 ``record_span_error`` 标成 ERROR 的 span 要保留那次的状态描述
    （异常消息比一个空 Status(ERROR) 有用），别用空状态把它抹掉。
    """
    try:
        if not span.is_recording():
            return
        existing = getattr(span, 'status', None)
        existing_code = getattr(existing, 'status_code', None)
        if not (status_code is StatusCode.ERROR and existing_code == StatusCode.ERROR):
            if not (status_code is StatusCode.UNSET and existing_code == StatusCode.ERROR):
                span.set_status(Status(status_code))
        span.end()
    except Exception:  # noqa: BLE001
        pass
