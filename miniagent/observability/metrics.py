"""OTel metrics 装配 + 指标定义（L3 可观测性的「指标」这一半）。

【metrics 和 tracing 的分工】
    trace 回答「这一轮具体发生了什么」（可下钻到某一次调用、某一步）；
    metrics 回答「整体跑得怎么样」（聚合、告警、看板）。两者数据源都是 EventBus，
    但指标要有稳定的名字和维度，所以单独一个模块定义。

【指标清单（契约，别改名）】
    miniagent.llm.tokens      Counter    维度 model / type(input|output)
    miniagent.llm.duration    Histogram  单位秒，维度 model
    miniagent.tool.duration   Histogram  单位秒，维度 tool
    miniagent.run.duration    Histogram  单位秒，维度 reason
    miniagent.cost.usd        Counter    单位 USD，维度 model

【为什么默认用 InMemoryMetricReader】
    离线可用、不开后台线程、不往用户目录落盘 —— 测试 / demo 直接读 reader 断言，
    不需要起 Prometheus / OTLP collector。生产环境把 reader 换成
    ``PeriodicExportingMetricReader(OTLPMetricExporter())`` 即可，指标定义不用改。
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Optional

from opentelemetry.metrics import Counter, Histogram, Meter
from opentelemetry.sdk.metrics import MeterProvider
from opentelemetry.sdk.metrics.export import InMemoryMetricReader
from opentelemetry.sdk.resources import Resource

from .tracing import _miniagent_version

__all__ = [
    'METER_NAME',
    'Instruments',
    'Metrics',
    'build_instruments',
    'setup_metrics',
]

METER_NAME = 'miniagent.observability'

# 指标名常量：bridge 和测试都从这里取，避免"改了一处名字、另一处静默失效"。
METRIC_LLM_TOKENS = 'miniagent.llm.tokens'
METRIC_LLM_DURATION = 'miniagent.llm.duration'
METRIC_TOOL_DURATION = 'miniagent.tool.duration'
METRIC_RUN_DURATION = 'miniagent.run.duration'
METRIC_COST_USD = 'miniagent.cost.usd'


@dataclass
class Instruments:
    """一个 Meter 上创建出来的全部指标对象（按名字一一对应）。"""

    tokens: Counter
    llm_duration: Histogram
    tool_duration: Histogram
    run_duration: Histogram
    cost_usd: Counter


def setup_metrics(
    service_name: str = 'miniagent',
    reader: Any = None,
) -> MeterProvider:
    """装配一个独立的 ``MeterProvider``。

    Args:
        service_name: 写进 resource 的 ``service.name``。
        reader: 可注入的 metric reader（测试传 ``InMemoryMetricReader`` 并据此断言；
            不传则新建一个内存 reader —— 离线、无后台线程、不落盘）。

    Returns:
        ``MeterProvider``（显式返回，不碰全局 provider）。
    """
    if reader is None:
        reader = InMemoryMetricReader()
    resource = Resource.create(
        {
            'service.name': service_name,
            'service.version': _miniagent_version(),
        }
    )
    return MeterProvider(metric_readers=[reader], resource=resource)


def build_instruments(meter: Meter) -> Instruments:
    """在给定 Meter 上创建全部指标（名字 / 单位 / 描述集中在这里）。"""
    return Instruments(
        tokens=meter.create_counter(
            METRIC_LLM_TOKENS,
            unit='{token}',
            description='LLM 消耗的 token 数（按 model 与 type=input/output 拆分）',
        ),
        llm_duration=meter.create_histogram(
            METRIC_LLM_DURATION,
            unit='s',
            description='单次 LLM 调用耗时（秒）',
        ),
        tool_duration=meter.create_histogram(
            METRIC_TOOL_DURATION,
            unit='s',
            description='单次工具调用耗时（秒）',
        ),
        run_duration=meter.create_histogram(
            METRIC_RUN_DURATION,
            unit='s',
            description='整轮 agent.run 耗时（秒）',
        ),
        cost_usd=meter.create_counter(
            METRIC_COST_USD,
            unit='USD',
            description='LLM 调用累计成本（美元，按 model 拆分）',
        ),
    )


class Metrics:
    """把 ``Observability`` 收到的数字写进 OTel metrics。

    单独一层的好处：bridge 只关心「事件 -> 数字」，具体指标名字 / 单位 / 维度的
    细节都在这里，将来加指标不用动桥接逻辑。
    """

    def __init__(
        self,
        meter_provider: Optional[MeterProvider] = None,
        *,
        service_name: str = 'miniagent',
        reader: Any = None,
    ) -> None:
        if meter_provider is None:
            meter_provider = setup_metrics(service_name, reader=reader)
        self.provider: MeterProvider = meter_provider
        self.meter: Meter = meter_provider.get_meter(
            METER_NAME, version=_miniagent_version()
        )
        self.instruments: Instruments = build_instruments(self.meter)

    def record_llm(
        self,
        model: str,
        input_tokens: int,
        output_tokens: int,
        duration_s: float,
        cost_usd: float,
    ) -> None:
        """一次 LLM 调用结束：token（入/出各一条）、耗时、成本。"""
        model = model or 'unknown'
        self.instruments.tokens.add(max(0, int(input_tokens)), {'model': model, 'type': 'input'})
        self.instruments.tokens.add(max(0, int(output_tokens)), {'model': model, 'type': 'output'})
        self.instruments.llm_duration.record(max(0.0, float(duration_s)), {'model': model})
        self.instruments.cost_usd.add(max(0.0, float(cost_usd)), {'model': model})

    def record_tool(self, name: str, duration_s: float) -> None:
        self.instruments.tool_duration.record(
            max(0.0, float(duration_s)), {'tool': name or 'unknown'}
        )

    def record_run(self, duration_s: float, reason: str = 'unknown') -> None:
        self.instruments.run_duration.record(
            max(0.0, float(duration_s)), {'reason': reason or 'unknown'}
        )
