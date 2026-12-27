"""模型价格表 + 成本估算（L3 可观测性的「钱」这一半）。

【为什么要自己维护一张价格表】
    可观测性里最有业务价值的数字不是「调了几次模型」，而是「这轮到底跑了多少钱」。
    OTel 的 GenAI 语义约定只规定了 token 字段（``gen_ai.usage.*``），**不提供价格**；
    OpenLLMetry / Langfuse 等主流方案都是自带一张价格表，再按 token 折算成本。
    所以这里也保留一张可读、可改、可注入（``cost_table``）的表 —— 改价时只动数据，
    估算公式一个字不用改。

【口径（很重要，别混着用）】
    - ``MODEL_PRICES`` 的单位是 **元 / 千 token（人民币）**，输入、输出分开。
      这是国内厂商（DashScope / DeepSeek）控制台报价的统一口径。
    - ``cost_of()`` 返回 **美元（USD）**：span 属性叫 ``cost.usd``、指标叫
      ``miniagent.cost.usd``，统一用美元方便和 OTel / 云账单对齐。
      换算用固定汇率 ``USD_PER_CNY``，只做量级估算，不做财务结算。
    - 表中的价格是**参考价**（按公开定价整理），真实账单以厂商控制台为准；
      它只影响成本估算的绝对值，不影响 span / metrics 的结构。
"""
from __future__ import annotations

from typing import Dict, Mapping, Optional

__all__ = [
    'CNY_PER_USD',
    'MODEL_PRICES',
    'USD_PER_CNY',
    'Cost',
    'cost_of',
    'price_of',
]

# 固定汇率。不联网取实时汇率：可观测性要的是「量级对」，不是「财务精确」，
# 而实时汇率会让同一份代码在两次运行里算出不同成本，测试也没法断言。
CNY_PER_USD: float = 7.2
USD_PER_CNY: float = 1.0 / CNY_PER_USD

# 单位：元 / 千 token（输入、输出分开）。
# 数据来源：DashScope（qwen-*）与 DeepSeek 官方公开定价的参考值。
MODEL_PRICES: Dict[str, Dict[str, float]] = {
    'qwen-max': {'input': 0.02, 'output': 0.06},
    'qwen-plus': {'input': 0.0008, 'output': 0.002},
    'qwen-turbo': {'input': 0.0003, 'output': 0.0006},
    'deepseek-chat': {'input': 0.002, 'output': 0.008},
}


class Cost(float):
    """带「价格是否已知」标记的金额（float 子类）。

    为什么不在 ``cost_of`` 里返回 ``(value, known)`` 二元组：
        接口契约（TECH_STACK §3.3）要求 ``cost_of(...) -> float``，直接返回 tuple
        会破坏调用方；用 float 子类则「还是数字、照常参与运算和断言」，同时多带
        两个属性供调用方判断。

    为什么要有 ``known``：
        未知模型静默返回 0.0 是最容易把成本算成 0 的坑（模型名拼错、新模型上线、
        别名没登记）。调用方看到 ``known is False`` 就能告警而不是把 0 当真。
    """

    known: bool
    model: str

    def __new__(cls, value: float, *, known: bool = True, model: str = '') -> 'Cost':
        obj = super().__new__(cls, float(value))
        obj.known = known
        obj.model = model
        return obj


def _normalize(model: object) -> str:
    return str(model or '').strip().lower()


def price_of(model: object, table: Optional[Mapping[str, Mapping[str, float]]] = None
             ) -> Optional[Mapping[str, float]]:
    """查模型的单价（元 / 千 token）；查不到返回 ``None``。

    匹配顺序：精确匹配 → 前缀匹配（兼容 ``qwen-max-latest`` / ``qwen-plus-2025-01-25``
    这类带日期后缀的别名）。前缀必须落在 ``-`` 边界上，避免 ``qwen-maxx`` 被误配。
    """
    key = _normalize(model)
    prices = table if table is not None else MODEL_PRICES
    if key in prices:
        return prices[key]
    for name, price in prices.items():
        if key.startswith(name + '-'):
            return price
    return None


def cost_of(
    model: object,
    input_tokens: int,
    output_tokens: int,
    *,
    table: Optional[Mapping[str, Mapping[str, float]]] = None,
) -> Cost:
    """估算一次 LLM 调用花多少钱，返回 **美元** 金额。

    Args:
        model: 模型名（``qwen-plus`` / ``qwen-max-latest`` …），大小写不敏感。
        input_tokens: 输入 token 数（负数按 0 处理，防止上游脏数据把成本算成负数）。
        output_tokens: 输出 token 数。
        table: 可选的自定义价格表（覆盖 ``MODEL_PRICES``），便于测试和统一改价。

    Returns:
        ``Cost``（``float`` 子类）。未知模型返回 ``0.0`` 且 ``known is False``。
    """
    price = price_of(model, table)
    if price is None:
        return Cost(0.0, known=False, model=_normalize(model))

    tokens_in = max(0, int(input_tokens or 0))
    tokens_out = max(0, int(output_tokens or 0))
    price_in = float(price.get('input', 0.0) or 0.0)
    price_out = float(price.get('output', 0.0) or 0.0)

    # 先按「元/千 token」算人民币，再换算成美元：
    #   price_in 已经含「每千 token」= (tokens / 1000) * price
    cny = tokens_in / 1000.0 * price_in + tokens_out / 1000.0 * price_out
    return Cost(cny * USD_PER_CNY, known=True, model=_normalize(model))
