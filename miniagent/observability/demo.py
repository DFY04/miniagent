"""L3 可观测性 demo —— 离线跑一轮假 LLM，打印 span 树 + token/成本汇总。

跑法（项目根目录）::

    .\\.venv\\Scripts\\python.exe -m miniagent.observability.demo

为什么 demo 必须离线：
    「可观测性」这层的价值要在**没有 API key、没有 collector** 的情况下也能演示 ——
    假 LLM 造出一轮真实的 think → act → observe，桥把它翻成 span 树；
    span 只进 ``InMemorySpanExporter``，metrics 只进 ``InMemoryMetricReader``，
    不联网、不落盘、不留后台线程。这正是测试里断言的那条链路，demo 只是把它打印出来。

输出三块：
    1. span 树（名字 + 耗时 + 关键 GenAI 属性）；
    2. OTel metrics 的采集结果（token / 耗时 / 成本）；
    3. Observability 自己汇总的 token 与成本。
"""
from __future__ import annotations

from typing import Any, Dict, List

from opentelemetry.sdk.metrics import MeterProvider
from opentelemetry.sdk.metrics.export import InMemoryMetricReader
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter

from miniagent.core.hooks import EventBus
from miniagent.core.mem_agent import Agent
from miniagent.core.message import FunctionCall, Message
from miniagent.core.tool import BaseTool
from miniagent.memory.short_term import ShortTermMemory

from .bridge import attach
from .tracing import format_span_tree, setup_tracing


class EchoTool(BaseTool):
    """最小的工具：`echo(text)` 原样返回，用来演示 tool.call span。"""

    name = 'echo'
    description = '把输入文本原样返回（demo 用）'
    parameters = {
        'type': 'object',
        'properties': {'text': {'type': 'string', 'description': '要回显的文本'}},
        'required': ['text'],
    }

    def call(self, params: Any, **kwargs: Any) -> str:
        return f'echo: {params}'


class FakeLLM:
    """假 LLM：第一步要调 echo，第二步给最终答案（两轮 = 两个 agent.step）。

    故意在回复里写 ``extra={'usage': ...}`` 吗？不写 —— demo 想展示的是
    「没有真实 usage 时，桥用 estimate_tokens 估算」这条降级路径；
    如果适配器透传了 API 的真实 usage，桥会优先用它（见 bridge._reply_usage）。
    """

    model = 'qwen-plus'

    def __init__(self) -> None:
        self.calls = 0

    def chat(self, messages: List[Message], tools: Any = None) -> Message:
        self.calls += 1
        if self.calls == 1:
            return Message.assistant(
                '我先 echo 一下 hello 看看工具通不通。',
                function_call=FunctionCall(name='echo', arguments='{"text": "hello"}'),
            )
        return Message.assistant('工具正常，echo 返回了 hello。任务完成。')


def _metric_points(reader: InMemoryMetricReader) -> Dict[str, List[Any]]:
    """把 InMemoryMetricReader 采到的指标摊平成 {指标名: [数据点]}。"""
    points: Dict[str, List[Any]] = {}
    data = reader.get_metrics_data()
    if data is None:
        return points
    for resource_metric in data.resource_metrics:
        for scope_metric in resource_metric.scope_metrics:
            for metric in scope_metric.metrics:
                points.setdefault(metric.name, []).extend(metric.data.data_points)
    return points


def _format_metric_points(name: str, points: List[Any]) -> List[str]:
    """把数据点格式化成一行一条（counter 用 value，histogram 用 sum/count）。"""
    lines: List[str] = []
    for point in points:
        attrs = dict(getattr(point, 'attributes', {}) or {})
        attr_text = ', '.join(f'{k}={v}' for k, v in sorted(attrs.items()))
        if hasattr(point, 'sum') and hasattr(point, 'count'):
            lines.append(
                f"  {name}  [{attr_text}]  count={point.count} sum={point.sum:.6f}"
            )
        else:
            lines.append(f"  {name}  [{attr_text}]  value={getattr(point, 'value', '?')}")
    return lines


def main() -> None:
    """跑一轮假 LLM 并把 trace / metrics / 成本汇总打印出来（无需 API key）。"""
    exporter = InMemorySpanExporter()
    provider = setup_tracing(service_name='miniagent-demo', exporter=exporter)
    reader = InMemoryMetricReader()
    meter_provider = MeterProvider(metric_readers=[reader])

    bus = EventBus()
    obs = attach(
        bus,
        provider=provider,
        meter_provider=meter_provider,
        model=FakeLLM.model,  # 事件 payload 里没有模型名，单价由调用方告诉桥
    )

    agent = Agent(
        llm=FakeLLM(),
        system_message='你是一个只做回显的演示助手。',
        tools=[EchoTool()],
        max_steps=5,
        mem=ShortTermMemory(max_tokens=10000),
        bus=bus,
    )
    messages = list(agent.run([Message.user('请 echo 一下 hello，然后告诉我结果')]))
    summary = obs.summary()
    spans = list(exporter.get_finished_spans())
    metrics = _metric_points(reader)
    obs.shutdown()  # 关掉 provider；in-memory exporter/reader 里的数据已经拿到

    print('=== 1. span 树（agent.run > agent.step > llm.chat / tool.call）===')
    print(format_span_tree(spans))

    print('\n=== 2. OTel metrics（InMemoryMetricReader 采集）===')
    for name in (
        'miniagent.llm.tokens',
        'miniagent.llm.duration',
        'miniagent.tool.duration',
        'miniagent.run.duration',
        'miniagent.cost.usd',
    ):
        for line in _format_metric_points(name, metrics.get(name, [])):
            print(line)

    print('\n=== 3. Token / 成本汇总（Observability.summary）===')
    print(f"  模型            : {summary['model']}")
    print(f"  run / step      : {summary['runs']} 轮 / {summary['steps']} 步")
    print(f"  LLM 调用        : {summary['llm_calls']} 次（重试 {summary['retries']} 次）")
    print(f"  工具调用        : {summary['tool_calls']} 次")
    print(f"  输入 token      : {summary['input_tokens']}")
    print(f"  输出 token      : {summary['output_tokens']}")
    print(f"  合计 token      : {summary['total_tokens']}")
    print(f"  成本            : ${summary['cost_usd']:.8f} USD")
    print(f"  结束原因        : {summary['last_run_reason']}")
    print(f"  最后一条回复    : {messages[-1].content if messages else '(无)'}")

    if summary['errors']:
        # 正常情况下恒为空：桥内部异常只记录、不抛给主流程。
        print(f"\n  [warn] 观测内部异常：{summary['errors']}")


if __name__ == '__main__':
    main()
