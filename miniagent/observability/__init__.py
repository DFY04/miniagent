"""miniagent.observability —— L3 可观测性（OTel span / metrics / 成本记账）。

设计要点（详见 TECH_STACK.md §3.3 与各模块 docstring）：
    1. **只做桥接，不改 core**：订阅既有 ``EventBus``，把事件翻成标准 OTel span/metrics；
    2. **不碰全局状态**：``setup_tracing`` 显式返回 provider，由 ``attach`` 显式传入，
       不调用 ``trace.set_tracer_provider``（全局注册是一次性的，测试必串线）；
    3. **可选依赖**：OpenTelemetry SDK 缺失时，本包仍可 import，只有真正要
       trace / metrics 的入口会给出清楚的报错（核心 ``cost_of`` 不依赖 OTel）。

对外契约：``setup_tracing`` / ``attach`` / ``shutdown`` / ``cost_of`` / ``Observability``
/ ``MODEL_PRICES``。
"""
from __future__ import annotations

from typing import Any, Dict, Optional

from .cost import CNY_PER_USD, MODEL_PRICES, USD_PER_CNY, Cost, cost_of, price_of

__all__ = [
    'CNY_PER_USD',
    'MODEL_PRICES',
    'Observability',
    'USD_PER_CNY',
    'Cost',
    'attach',
    'cost_of',
    'price_of',
    'setup_metrics',
    'setup_tracing',
    'shutdown',
]

# OTel 是 optional-dependency：核心包 import 不能因为少装 SDK 而失败。
# 真实项目里通常用 try/except ImportError + 明确的安装提示，而不是让 traceback 停在
# 一个和用户代码无关的第三方 import 行上。
try:
    from .bridge import Observability, attach, shutdown
    from .metrics import Metrics, setup_metrics
    from .tracing import format_span_tree, setup_tracing

    OTEL_AVAILABLE = True
except ImportError as _otel_import_error:  # pragma: no cover - 环境里装了 OTel 时不会走
    OTEL_AVAILABLE = False
    OTEL_IMPORT_ERROR: Optional[BaseException] = _otel_import_error

    def _missing_otel() -> None:
        raise RuntimeError(
            '缺少 OpenTelemetry SDK，无法使用 tracing / metrics。'
            '请安装：pip install "miniagent[observe]"（或 opentelemetry-sdk）。'
        ) from OTEL_IMPORT_ERROR

    def setup_tracing(*args: Any, **kwargs: Any):  # type: ignore[misc]
        _missing_otel()

    class Observability:  # type: ignore[no-redef]
        """OTel 缺失时的占位类：构造即给出可操作的安装提示，而不是神秘的 ImportError。"""

        def __init__(self, *args: Any, **kwargs: Any) -> None:
            _missing_otel()

    def attach(*args: Any, **kwargs: Any):  # type: ignore[misc]
        _missing_otel()

    def shutdown(*args: Any, **kwargs: Any) -> None:  # type: ignore[misc]
        _missing_otel()

    def setup_metrics(*args: Any, **kwargs: Any):  # type: ignore[misc]
        _missing_otel()

    def format_span_tree(*args: Any, **kwargs: Any) -> str:  # type: ignore[misc]
        _missing_otel()
else:
    OTEL_IMPORT_ERROR = None
