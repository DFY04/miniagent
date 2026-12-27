"""OTel tracing 装配 + GenAI 语义约定（L3 可观测性的「trace」这一半）。

【为什么不用 ``trace.set_tracer_provider()`` 全局注册】
    契约要求 ``setup_tracing()`` **显式返回** ``TracerProvider``，由 ``attach()`` 把它
    显式传进来。全局注册是一次性的（进程里第二次 ``set_tracer_provider`` 会被忽略），
    测试里多个用例各自建 provider 就必然互相串线；显式返回 + 显式传入既好测，
    也不去改宿主进程的全局状态（"不覆盖已有 provider"）。

【span 树】
    agent.run（整轮） > agent.step（一步，带 step 号） > llm.chat / tool.call
    父子关系靠 ``trace.set_span_in_context(parent)`` + ``start_span(context=...)``
    显式传递，而不是依赖 ``start_as_current_span`` 的隐式上下文 —— 因为事件回调
    并不天然嵌套（bus 是同步派发，但没有 with 块的层级），显式 parent 更稳。

【属性命名】
    采用 OTel GenAI 语义约定（``gen_ai.*``）而不是自造字段，这样导到 Jaeger /
    Langfuse / 云厂商 APM 时能直接被识别；成本这类约定之外的业务字段用
    ``cost.usd`` / ``agent.step`` 补充。
"""
from __future__ import annotations

from typing import Any, Iterable, Optional, Sequence

from opentelemetry import trace
from opentelemetry.context import Context
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import SimpleSpanProcessor
from opentelemetry.trace import Span, Status, StatusCode

__all__ = [
    'ATTR_AGENT_STEP',
    'ATTR_COST_USD',
    'ATTR_INPUT_TOKENS',
    'ATTR_OPERATION_NAME',
    'ATTR_OUTPUT_TOKENS',
    'ATTR_REQUEST_MODEL',
    'ATTR_RUN_REASON',
    'ATTR_TOOL_NAME',
    'ATTR_TOOL_TYPE',
    'SPAN_AGENT_RUN',
    'SPAN_AGENT_STEP',
    'SPAN_LLM_CHAT',
    'SPAN_TOOL_CALL',
    'TRACER_NAME',
    'format_span_tree',
    'get_tracer',
    'record_span_error',
    'setup_tracing',
]

TRACER_NAME = 'miniagent.observability'

# ---- span 名（契约，别改） ----
SPAN_AGENT_RUN = 'agent.run'
SPAN_AGENT_STEP = 'agent.step'
SPAN_LLM_CHAT = 'llm.chat'
SPAN_TOOL_CALL = 'tool.call'

# ---- OTel GenAI 语义约定字段 ----
ATTR_OPERATION_NAME = 'gen_ai.operation.name'
ATTR_REQUEST_MODEL = 'gen_ai.request.model'
ATTR_INPUT_TOKENS = 'gen_ai.usage.input_tokens'
ATTR_OUTPUT_TOKENS = 'gen_ai.usage.output_tokens'
ATTR_TOOL_NAME = 'gen_ai.tool.name'
ATTR_TOOL_TYPE = 'gen_ai.tool.type'
ATTR_SYSTEM = 'gen_ai.system'
# ---- 语义约定之外的业务字段 ----
ATTR_COST_USD = 'cost.usd'
ATTR_AGENT_STEP = 'agent.step'
ATTR_RUN_REASON = 'agent.run.reason'


def setup_tracing(service_name: str = 'miniagent', exporter: Any = None) -> TracerProvider:
    """装配一个独立的 ``TracerProvider``：``SimpleSpanProcessor`` + 指定 exporter。

    Args:
        service_name: 写进 resource 的 ``service.name``，在 Jaeger 里就是「服务名」。
        exporter: 自定义 exporter。默认 ``ConsoleSpanExporter``（离线、零配置）；
            测试注入 ``InMemorySpanExporter``，生产可换 ``OTLPSpanExporter``。

    Returns:
        ``TracerProvider``。**不会**调用 ``trace.set_tracer_provider``，
        调用方拿到后显式传给 ``attach()``。

    为什么用 ``SimpleSpanProcessor`` 而不是 ``BatchSpanProcessor``：
        前者 span 一结束就同步导出，测试断言不用等、demo 结束就能打印；
        batch 会起后台线程，进程退出前必须 flush，对最小可观测层是纯负担。
    """
    if exporter is None:
        # 延迟 import：只有真的要「默认导出到控制台」时才需要它，
        # 让测试路径（注入 InMemorySpanExporter）不依赖 Console exporter 的初始化。
        from opentelemetry.sdk.trace.export import ConsoleSpanExporter

        exporter = ConsoleSpanExporter()

    resource = Resource.create(
        {
            'service.name': service_name,
            'service.version': _miniagent_version(),
            'telemetry.sdk.name': 'miniagent.observability',
        }
    )
    provider = TracerProvider(resource=resource)
    provider.add_span_processor(SimpleSpanProcessor(exporter))
    return provider


def get_tracer(provider: TracerProvider, name: str = TRACER_NAME) -> trace.Tracer:
    """从显式传入的 provider 取 tracer（避免误用全局 provider）。"""
    return provider.get_tracer(name, instrumenting_library_version=_miniagent_version())


def record_span_error(span: Span, exc: BaseException) -> None:
    """把异常记到 span 上：``record_exception`` + ``set_status(ERROR)``。

    Agent 主循环会把「工具失败」转成字符串 observation（不抛异常），
    bridge 会把这种失败重新构造成异常对象再走这里 —— 这样在 trace UI 里
    才能看到红色的 error span 和异常堆栈，而不是一个看起来"成功"的 span。
    """
    try:
        span.record_exception(exc)
    except Exception:  # noqa: BLE001 - 可观测性绝不能反过来把主流程搞挂
        pass
    try:
        span.set_status(Status(StatusCode.ERROR, f'{type(exc).__name__}: {exc}'))
    except Exception:  # noqa: BLE001
        pass


def _miniagent_version() -> str:
    try:
        from miniagent import __version__

        return __version__
    except Exception:  # noqa: BLE001 - 循环 import / 打包异常时不该影响 tracing
        return 'unknown'


# 打印 span 树时默认展示的「关键属性」：只挑能一眼看出"这步在干什么、花了多少"的字段，
# 全量属性交给导出后端去看，控制台刷屏没意义。
_DEFAULT_TREE_ATTRS: Sequence[str] = (
    ATTR_OPERATION_NAME,
    ATTR_REQUEST_MODEL,
    ATTR_AGENT_STEP,
    ATTR_TOOL_NAME,
    ATTR_INPUT_TOKENS,
    ATTR_OUTPUT_TOKENS,
    ATTR_COST_USD,
    ATTR_RUN_REASON,
)


def format_span_tree(
    spans: Iterable[Any],
    attr_keys: Optional[Sequence[str]] = None,
) -> str:
    """把一批 ``ReadableSpan`` 渲染成缩进的 span 树（demo / 排障用）。

    为什么不用 exporter 的原始输出：``ConsoleSpanExporter`` 是按结束顺序平铺的，
    LLM 比 step 先结束，肉眼根本看不出父子关系；这里按 ``span.parent`` 重建树，
    并把耗时和关键属性压到一行。

    容错：父 span 不在传入列表里（比如只取了一部分 span）时，该 span 当根节点打印，
    绝不因为 ``None`` 父节点而崩。
    """
    spans = list(spans)
    if not spans:
        return '(no spans)'

    by_id = {span.context.span_id: span for span in spans}
    children: dict[int, list[Any]] = {span.context.span_id: [] for span in spans}
    roots: list[Any] = []
    for span in spans:
        parent = span.parent
        parent_id = getattr(parent, 'span_id', None) if parent is not None else None
        if parent_id in children:
            children[parent_id].append(span)
        else:
            roots.append(span)

    def _sort_key(span: Any) -> tuple[int, str]:
        return (span.start_time or 0, span.name)

    for bucket in children.values():
        bucket.sort(key=_sort_key)
    roots.sort(key=_sort_key)

    keys = tuple(attr_keys) if attr_keys else _DEFAULT_TREE_ATTRS
    lines: list[str] = []

    def _duration_ms(span: Any) -> Optional[float]:
        if span.start_time is None or span.end_time is None:
            return None
        return (span.end_time - span.start_time) / 1e6

    def _label(span: Any) -> str:
        duration = _duration_ms(span)
        head = span.name + (f' ({duration:.1f}ms)' if duration is not None else '')
        attrs = dict(span.attributes or {})
        shown = [f'{key}={attrs[key]!r}' for key in keys if key in attrs]
        if not shown:
            return head
        return f'{head}  [{", ".join(shown)}]'

    def _walk(span: Any, depth: int) -> None:
        lines.append('  ' * depth + _label(span))
        for child in children.get(span.context.span_id, []):
            _walk(child, depth + 1)

    for root in roots:
        _walk(root, 0)
    return '\n'.join(lines)
