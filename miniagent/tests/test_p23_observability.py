"""test_p23_observability.py —— L3 可观测性验收测试（全离线，不联网、不落盘）。

跑法：
    .venv\\Scripts\\python.exe -m pytest miniagent/tests/test_p23_observability.py -q

验收点（对应 TECH_STACK.md §3.3）：
    [x] span 树：agent.run > agent.step > llm.chat / tool.call，父子关系正确
    [x] GenAI 语义属性：gen_ai.operation.name / request.model / usage.* / tool.name / cost.usd
    [x] token 与成本数值：用 estimate_tokens 复算后逐一对照
    [x] 未知模型：成本 0 且 cost.known=False（防止"静默算成 0"）
    [x] 异常路径：工具失败标 ERROR；LLM 重试记 event；被预算中止的 run 标 ERROR
    [x] metrics：token counter / 三类 duration histogram / cost counter
    [x] attach 后 Agent 行为逐字节不变；重复 attach / shutdown 安全
    [x] 事件乱序 / 缺失不崩，桥仍可用

为什么全用 InMemory  exporter / reader：
    可观测性测试最容易犯的错是"依赖一个跑着的 collector 或往 $HOME 写 span 文件"，
    在 CI 和 Windows 上都不稳。InMemory 版本既能断言完整 span，又不产生任何副作用。
"""
from __future__ import annotations

import os
import sys
from typing import Any, List, Optional

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

# OTel 是 optional-dependency：没装时整份测试 skip，而不是让 collection 失败。
pytest.importorskip('opentelemetry.sdk')
pytest.importorskip('opentelemetry.sdk.trace.export.in_memory_span_exporter')
pytest.importorskip('opentelemetry.sdk.metrics.export')

from opentelemetry.sdk.metrics import MeterProvider  # noqa: E402
from opentelemetry.sdk.metrics.export import InMemoryMetricReader  # noqa: E402
from opentelemetry.sdk.trace.export.in_memory_span_exporter import (  # noqa: E402
    InMemorySpanExporter,
)
from opentelemetry.trace import StatusCode  # noqa: E402

from miniagent.core.context import estimate_tokens  # noqa: E402
from miniagent.core.hooks import EventBus, EventType  # noqa: E402
from miniagent.core.mem_agent import Agent  # noqa: E402
from miniagent.core.message import FunctionCall, Message  # noqa: E402
from miniagent.core.tool import BaseTool  # noqa: E402
from miniagent.memory.short_term import ShortTermMemory  # noqa: E402
from miniagent.observability import (  # noqa: E402
    MODEL_PRICES,
    Observability,
    attach,
    cost_of,
    setup_tracing,
)
from miniagent.observability import shutdown as shutdown_all  # noqa: E402
from miniagent.observability.tracing import format_span_tree  # noqa: E402


# ==================== 假零件（和 test_p06_budget.py 同风格） ====================

class EchoTool(BaseTool):
    name = 'echo'
    description = '回显'
    parameters = {'type': 'object', 'properties': {}, 'required': []}

    def call(self, args: Any, **kwargs: Any) -> str:
        return 'ok'


class BoomTool(BaseTool):
    name = 'boom'
    description = '一定失败'
    parameters = {'type': 'object', 'properties': {}, 'required': []}

    def call(self, args: Any, **kwargs: Any) -> str:
        raise RuntimeError('工具内部炸了')


class OneToolThenAnswerLLM:
    """第一步调工具、第二步收尾 —— 造出完整的 run > step > llm/tool 树。"""

    def __init__(self) -> None:
        self.calls = 0

    def chat(self, messages: List[Message], tools: Any = None) -> Message:
        self.calls += 1
        if self.calls == 1:
            return Message.assistant(
                '', function_call=FunctionCall(name='echo', arguments='{"text": "hi"}')
            )
        return Message.assistant('回显完了，ok。')


class AnswerOnceLLM:
    def chat(self, messages: List[Message], tools: Any = None) -> Message:
        return Message.assistant('好了')


class LoopForeverLLM:
    """永远要求调工具 —— 用来触发 Budget 中止。"""

    def chat(self, messages: List[Message], tools: Any = None) -> Message:
        return Message.assistant('', function_call=FunctionCall(name='echo', arguments='{}'))


class FlakyLLM:
    """第一次调用失败、第二次成功 —— 用来验证 LLM_RETRY 被记到 llm.chat span 上。"""

    def __init__(self) -> None:
        self.calls = 0

    def chat(self, messages: List[Message], tools: Any = None) -> Message:
        self.calls += 1
        if self.calls == 1:
            raise TimeoutError('第一次网络抖了')
        return Message.assistant('重试之后成功了')


def _make_agent(
    llm: Any,
    bus: EventBus,
    *,
    tools: Optional[List[BaseTool]] = None,
    max_steps: int = 10,
    max_retries: int = 0,
    budget: Any = None,
) -> Agent:
    return Agent(
        llm=llm,
        system_message='测试助手',
        tools=tools if tools is not None else [EchoTool()],
        max_steps=max_steps,
        mem=ShortTermMemory(max_tokens=100000),
        bus=bus,
        budget=budget,
        max_retries=max_retries,
        base_delay=0.0,
        sleep=lambda _s: None,  # 测试里不真等
    )


# ==================== 测试夹具：一套内存 OTel 后端 ====================

class Harness:
    """一个用例一套独立的 provider/exporter/reader/bus，用完整体 shutdown。

    为什么每个用例都要新建 provider：全局 provider 只能设置一次，共享会让 span
    串到别的用例里；显式返回 + 显式传入正是 ``setup_tracing`` 的设计目的。
    """

    def __init__(self, model: str = 'qwen-plus') -> None:
        self.exporter = InMemorySpanExporter()
        self.provider = setup_tracing(service_name='miniagent-test', exporter=self.exporter)
        self.reader = InMemoryMetricReader()
        self.meter_provider = MeterProvider(metric_readers=[self.reader])
        self.bus = EventBus()
        self.obs = Observability(self.provider, self.meter_provider, model=model)
        self.obs.attach(self.bus)

    # ---- span ----
    def spans(self) -> List[Any]:
        return list(self.exporter.get_finished_spans())

    def spans_named(self, name: str) -> List[Any]:
        return [span for span in self.spans() if span.name == name]

    def span(self, name: str) -> Any:
        matches = self.spans_named(name)
        assert len(matches) == 1, f'期望恰好 1 个 {name}，实际 {[s.name for s in matches]}'
        return matches[0]

    # ---- metrics ----
    def metric_points(self, name: str) -> List[Any]:
        points: List[Any] = []
        data = self.reader.get_metrics_data()
        if data is None:
            return points
        for resource_metric in data.resource_metrics:
            for scope_metric in resource_metric.scope_metrics:
                for metric in scope_metric.metrics:
                    if metric.name == name:
                        points.extend(metric.data.data_points)
        return points

    def shutdown(self) -> None:
        # obs.shutdown 本身幂等，也会关掉两个 provider；夹具兜底再吞一次异常。
        try:
            self.obs.shutdown()
        except Exception:  # noqa: BLE001 - 测试收尾不该盖住真正的断言失败
            pass


@pytest.fixture()
def make_harness():
    """工厂夹具：允许一个用例按需创建多个 Harness（比如对比有无观测）。"""
    created: List[Harness] = []

    def _make(model: str = 'qwen-plus') -> Harness:
        harness = Harness(model)
        created.append(harness)
        return harness

    yield _make
    for harness in created:
        harness.shutdown()


# ==================== cost.py ====================

def test_cost_known_model_uses_cny_table_returns_usd():
    """价格表是「元/千 token」，cost_of 返回美元：按固定汇率逐一对照。"""
    cost = cost_of('qwen-plus', 1000, 1000)
    expected_cny = MODEL_PRICES['qwen-plus']['input'] + MODEL_PRICES['qwen-plus']['output']
    assert isinstance(cost, float)
    assert cost.known is True
    assert float(cost) == pytest.approx(expected_cny / 7.2)
    # 输入 / 输出分开计价：只给输入，就只有输入的钱
    assert float(cost_of('qwen-max', 1000, 0)) == pytest.approx(
        MODEL_PRICES['qwen-max']['input'] / 7.2
    )
    assert float(cost_of('qwen-max', 0, 1000)) == pytest.approx(
        MODEL_PRICES['qwen-max']['output'] / 7.2
    )


def test_cost_zero_or_negative_tokens_are_zero():
    """0 token 或脏数据（负数）都必须是 0，不能算出负数成本。"""
    zero = cost_of('qwen-turbo', 0, 0)
    assert float(zero) == 0.0
    assert zero.known is True
    assert float(cost_of('qwen-turbo', -100, -100)) == 0.0


def test_cost_unknown_model_returns_zero_with_known_flag():
    """未知模型不能静默返回 0 就完事：必须带 known=False 让调用方能告警。"""
    unknown = cost_of('gpt-4o-unknown', 1000, 1000)
    assert float(unknown) == 0.0
    assert unknown.known is False
    assert unknown.model == 'gpt-4o-unknown'


def test_cost_model_alias_and_custom_table():
    """带日期后缀的别名要能命中；自定义价格表（测试 / 私有部署）要能整体覆盖。"""
    assert float(cost_of('qwen-max-latest', 1000, 1000)) == pytest.approx(
        float(cost_of('qwen-max', 1000, 1000))
    )
    custom = {'my-model': {'input': 1.0, 'output': 2.0}}
    cost = cost_of('my-model', 1000, 1000, table=custom)
    assert cost.known is True
    assert float(cost) == pytest.approx((1.0 + 2.0) / 7.2)


def test_cost_table_contains_required_models_with_split_prices():
    for model in ('qwen-max', 'qwen-plus', 'qwen-turbo', 'deepseek-chat'):
        assert model in MODEL_PRICES, f'价格表缺模型 {model}'
        price = MODEL_PRICES[model]
        assert set(price) == {'input', 'output'}
        assert price['input'] >= 0 and price['output'] >= 0


# ==================== tracing：span 树 / 属性 ====================

def test_span_tree_names_and_parent_relations(make_harness):
    """span 树结构：1 个 run、2 个 step、2 个 llm.chat、1 个 tool.call，父子关系对齐。"""
    harness = make_harness()
    agent = _make_agent(OneToolThenAnswerLLM(), harness.bus)
    list(agent.run([Message.user('你好，echo 一下')]))

    assert len(harness.spans_named('agent.run')) == 1
    assert len(harness.spans_named('agent.step')) == 2
    assert len(harness.spans_named('llm.chat')) == 2
    assert len(harness.spans_named('tool.call')) == 1

    run = harness.span('agent.run')
    assert run.parent is None, 'agent.run 必须是根 span'
    step_ids = {span.context.span_id for span in harness.spans_named('agent.step')}
    for step in harness.spans_named('agent.step'):
        assert step.parent.span_id == run.context.span_id
    for child in harness.spans_named('llm.chat') + harness.spans_named('tool.call'):
        assert child.parent.span_id in step_ids, f'{child.name} 没挂到任何 agent.step 下'
    # 同一轮 trace_id 一致（导出到后端才能被归到一条 trace）
    assert len({span.context.trace_id for span in harness.spans()}) == 1


def test_span_attributes_follow_genai_semantic_conventions(make_harness):
    """属性用 gen_ai 语义约定：model / token / tool.name / tool.type / cost.usd / agent.step。"""
    harness = make_harness()
    agent = _make_agent(OneToolThenAnswerLLM(), harness.bus)
    list(agent.run([Message.user('你好，echo 一下')]))

    llm_spans = sorted(harness.spans_named('llm.chat'), key=lambda span: span.start_time)
    attrs = dict(llm_spans[0].attributes)
    assert attrs['gen_ai.operation.name'] == 'chat'
    assert attrs['gen_ai.request.model'] == 'qwen-plus'
    assert attrs['agent.step'] == 0
    assert attrs['gen_ai.usage.input_tokens'] > 0
    # 第一轮回复只有 tool_call、没有文本 → output token 必须是 0（不能凭空造 token）
    assert attrs['gen_ai.usage.output_tokens'] == 0
    assert attrs['cost.usd'] > 0
    assert attrs['cost.known'] is True

    second_attrs = dict(llm_spans[1].attributes)
    assert second_attrs['agent.step'] == 1
    assert second_attrs['gen_ai.usage.input_tokens'] > 0
    assert second_attrs['gen_ai.usage.output_tokens'] > 0

    tool_attrs = dict(harness.span('tool.call').attributes)
    assert tool_attrs['gen_ai.operation.name'] == 'execute_tool'
    assert tool_attrs['gen_ai.tool.name'] == 'echo'
    assert tool_attrs['gen_ai.tool.type'] == 'function'
    assert tool_attrs['miniagent.tool.success'] is True
    assert tool_attrs['agent.step'] == 0

    run_attrs = dict(harness.span('agent.run').attributes)
    assert run_attrs['gen_ai.operation.name'] == 'invoke_agent'
    assert run_attrs['agent.run.reason'] == 'done'
    assert run_attrs['agent.run.steps'] == 2


def test_token_and_cost_numbers_match_estimate(make_harness):
    """token 不是拍脑袋写的：用 estimate_tokens 复算 LLM_START 的 prompt 与 LLM_END 的输出。"""
    harness = make_harness()
    captured: List[tuple] = []
    # ★ 必须在事件发生的【当下】把 messages 拷一份：ShortTermMemory.build() 在没超预算时
    #   返回的就是内部那个 list，后续 mem.add() 会原地追加 —— 存引用的话测试算的是"最终历史"，
    #   会跟桥在事件时刻估出来的 token 对不上（这正是"快照 vs 引用"的经典坑）。
    harness.bus.subscribe(
        EventType.LLM_START,
        lambda **kw: captured.append(('start', list(kw.get('messages') or []))),
    )
    harness.bus.subscribe(
        EventType.LLM_END, lambda **kw: captured.append(('end', kw.get('reply')))
    )

    agent = _make_agent(OneToolThenAnswerLLM(), harness.bus)
    list(agent.run([Message.user('你好，echo 一下')]))

    starts = [messages for kind, messages in captured if kind == 'start']
    ends = [reply for kind, reply in captured if kind == 'end']
    assert len(starts) == len(ends) == 2

    first_input = sum(estimate_tokens(m.content or '') for m in starts[0])
    first_output = estimate_tokens(ends[0].content)
    first_llm = sorted(harness.spans_named('llm.chat'), key=lambda span: span.start_time)[0]
    attrs = dict(first_llm.attributes)
    assert attrs['gen_ai.usage.input_tokens'] == first_input
    assert attrs['gen_ai.usage.output_tokens'] == first_output
    expected_cost = cost_of('qwen-plus', first_input, first_output)
    assert attrs['cost.usd'] == pytest.approx(float(expected_cost))

    summary = harness.obs.summary()
    expected_input = sum(sum(estimate_tokens(m.content or '') for m in messages) for messages in starts)
    expected_output = sum(estimate_tokens(reply.content) for reply in ends)
    assert summary['input_tokens'] == expected_input
    assert summary['output_tokens'] == expected_output
    assert summary['cost_usd'] == pytest.approx(float(cost_of('qwen-plus', expected_input, expected_output)))


def test_unknown_model_costs_zero_and_is_marked_unknown(make_harness):
    """模型名没登记：span 上 cost.usd=0 且 cost.known=False，汇总成本 0（但要能看出原因）。"""
    harness = make_harness(model='mystery-model-2026')
    agent = _make_agent(AnswerOnceLLM(), harness.bus)
    list(agent.run([Message.user('你好')]))

    attrs = dict(harness.span('llm.chat').attributes)
    assert attrs['gen_ai.request.model'] == 'mystery-model-2026'
    assert attrs['cost.usd'] == 0.0
    assert attrs['cost.known'] is False
    assert harness.obs.summary()['cost_usd'] == 0.0


def test_aborted_run_is_marked_error(make_harness):
    """被预算中止的 run 不是「正常完成」：run span 标 ERROR + reason 属性。"""
    from miniagent.runtime.budget import Budget

    harness = make_harness()
    reasons: List[Any] = []
    harness.bus.subscribe(EventType.RUN_END, lambda **kw: reasons.append(kw.get('reason')))
    budget = Budget(max_steps=1)
    budget.attach(harness.bus)

    agent = _make_agent(LoopForeverLLM(), harness.bus, max_steps=10, budget=budget)
    list(agent.run([Message.user('一直干下去')]))

    assert reasons[-1] == 'budget'
    run_span = harness.span('agent.run')
    assert run_span.status.status_code == StatusCode.ERROR
    attrs = dict(run_span.attributes)
    assert attrs['agent.run.reason'] == 'budget'
    assert attrs['agent.run.aborted'] is True


# ==================== 异常路径 ====================

def test_tool_failure_marks_error_span_but_agent_survives(make_harness):
    """工具抛异常被 Agent 转成 observation（主循环照常跑），但 trace 上必须是 ERROR。"""
    harness = make_harness()

    class BoomThenAnswerLLM:
        def __init__(self) -> None:
            self.calls = 0

        def chat(self, messages: List[Message], tools: Any = None) -> Message:
            self.calls += 1
            if self.calls == 1:
                return Message.assistant(
                    '', function_call=FunctionCall(name='boom', arguments='{}')
                )
            return Message.assistant('工具失败了，但任务还能收尾。')

    agent = _make_agent(BoomThenAnswerLLM(), harness.bus, tools=[BoomTool()])
    messages = list(agent.run([Message.user('跑一下 boom')]))
    assert messages, 'Agent 不该因为工具失败而崩'

    tool_span = harness.span('tool.call')
    assert tool_span.status.status_code == StatusCode.ERROR
    assert dict(tool_span.attributes)['miniagent.tool.success'] is False
    assert any(event.name == 'exception' for event in tool_span.events), \
        '异常路径必须 record_exception（trace UI 里才能看到堆栈）'

    run_attrs = dict(harness.span('agent.run').attributes)
    assert run_attrs['agent.run.reason'] == 'done', '工具失败不该把整轮 run 标成中止'


def test_llm_retry_is_recorded_as_span_event(make_harness):
    """LLM_RETRY 是「同一次 llm.chat 内部的事」：记 event + retry.count，不新开 span。"""
    harness = make_harness()
    agent = _make_agent(FlakyLLM(), harness.bus, max_retries=1)
    list(agent.run([Message.user('问点东西')]))

    assert len(harness.spans_named('llm.chat')) == 1, '重试不应产生第二个 llm.chat span'
    llm_span = harness.span('llm.chat')
    event_names = [event.name for event in llm_span.events]
    assert 'llm.retry' in event_names
    assert dict(llm_span.attributes)['llm.retry.count'] == 1
    assert harness.obs.summary()['retries'] == 1


# ==================== metrics ====================

def test_metric_token_counter_and_cost_counter(make_harness):
    """miniagent.llm.tokens（model/type 维度）与 miniagent.cost.usd counter。"""
    harness = make_harness()
    agent = _make_agent(OneToolThenAnswerLLM(), harness.bus)
    list(agent.run([Message.user('你好，echo 一下')]))

    token_points = harness.metric_points('miniagent.llm.tokens')
    by_type = {
        dict(point.attributes)['type']: point.value
        for point in token_points
        if dict(point.attributes).get('model') == 'qwen-plus'
    }
    assert by_type['input'] == harness.obs.summary()['input_tokens'] > 0
    assert by_type['output'] == harness.obs.summary()['output_tokens'] > 0

    cost_points = harness.metric_points('miniagent.cost.usd')
    assert cost_points, '没有采集到 miniagent.cost.usd'
    total_cost = sum(point.value for point in cost_points)
    assert total_cost == pytest.approx(harness.obs.summary()['cost_usd'])
    assert total_cost > 0


def test_metric_duration_histograms(make_harness):
    """llm / tool / run 三类 duration histogram 都要有数据，且单位是秒（值合理 >= 0）。"""
    harness = make_harness()
    agent = _make_agent(OneToolThenAnswerLLM(), harness.bus)
    list(agent.run([Message.user('你好，echo 一下')]))

    expectations = {
        'miniagent.llm.duration': 2,
        'miniagent.tool.duration': 1,
        'miniagent.run.duration': 1,
    }
    for name, expected_count in expectations.items():
        points = harness.metric_points(name)
        assert len(points) == 1, f'{name} 期望 1 个数据点，实际 {points}'
        point = points[0]
        assert point.count == expected_count, f'{name} 次数不对：{point.count} != {expected_count}'
        assert point.sum >= 0.0
    # run duration 只记一次；tool duration 的维度是工具名
    assert dict(harness.metric_points('miniagent.tool.duration')[0].attributes)['tool'] == 'echo'


# ==================== 挂载行为 / 幂等 / 容错 ====================

def test_attach_does_not_change_agent_behavior(make_harness):
    """挂上可观测性之后，Agent yield 出来的消息必须和裸跑逐字段一致。"""
    harness = make_harness()
    reasons_with: List[Any] = []
    harness.bus.subscribe(EventType.RUN_END, lambda **kw: reasons_with.append(kw.get('reason')))
    agent_with = _make_agent(OneToolThenAnswerLLM(), harness.bus)
    out_with = [m.to_dict() for m in agent_with.run([Message.user('问题')])]

    bare_bus = EventBus()
    reasons_without: List[Any] = []
    bare_bus.subscribe(EventType.RUN_END, lambda **kw: reasons_without.append(kw.get('reason')))
    agent_without = _make_agent(OneToolThenAnswerLLM(), bare_bus)
    out_without = [m.to_dict() for m in agent_without.run([Message.user('问题')])]

    assert out_with == out_without
    assert reasons_with == reasons_without


def test_attach_is_idempotent(make_harness):
    """同一个 bus 重复 attach：不能重复订阅、不能重复记账/重复导 span。"""
    harness = make_harness()
    harness.obs.attach(harness.bus)  # 第二次 attach
    agent = _make_agent(AnswerOnceLLM(), harness.bus)
    list(agent.run([Message.user('你好')]))

    summary = harness.obs.summary()
    assert summary['llm_calls'] == 1
    assert len(harness.spans_named('agent.run')) == 1
    assert len(harness.spans_named('llm.chat')) == 1
    assert len(harness.spans_named('agent.step')) == 1


def test_shutdown_is_idempotent_and_closes_open_spans(make_harness):
    """shutdown 两次不炸；且会把没收到 END 事件的 span 全部收尾（不泄漏）。"""
    harness = make_harness()
    harness.bus.emit(EventType.RUN_START)
    harness.bus.emit(EventType.LLM_START, step=0, messages=[Message.user('半路停掉')])
    harness.bus.emit(EventType.TOOL_START, name='echo', args='{}')

    harness.obs.shutdown()
    harness.obs.shutdown()  # 幂等：第二次是 no-op

    spans = harness.spans()
    names = {span.name for span in spans}
    assert {'agent.run', 'agent.step', 'llm.chat', 'tool.call'} <= names
    assert all(span.end_time is not None for span in spans), 'shutdown 后不能留下未结束的 span'
    assert harness.obs.summary()['open_spans'] == 0


def test_module_level_attach_and_shutdown_are_safe():
    """契约入口 attach()/shutdown()：模块级 shutdown 幂等，不抛异常。"""
    exporter = InMemorySpanExporter()
    provider = setup_tracing('miniagent-test', exporter=exporter)
    bus = EventBus()
    obs = attach(bus, provider=provider)
    assert isinstance(obs, Observability)
    bus.emit(EventType.RUN_START)
    bus.emit(EventType.RUN_END, reason='done')

    shutdown_all()
    shutdown_all()  # 幂等
    assert all(span.end_time is not None for span in exporter.get_finished_spans())


def test_event_stream_missing_or_out_of_order_does_not_crash(make_harness):
    """缺事件 / 乱序事件：桥必须懒补父 span 并 fail-open，之后还能正常跑。"""
    harness = make_harness()
    bus = harness.bus
    # 全是「没有 START 的 END」：LLM_END / TOOL_END / STEP_END / RUN_END
    bus.emit(EventType.LLM_END, reply=Message.assistant('孤立的输出'))
    bus.emit(EventType.TOOL_END, name='echo', result='ok')
    bus.emit(EventType.STEP_END, step=3)
    bus.emit(EventType.RUN_END, reason='done')
    # 再来一轮正常事件
    bus.emit(EventType.RUN_START)
    bus.emit(EventType.LLM_START, step=0, messages=[Message.user('hi')])
    bus.emit(EventType.RUN_END, reason='done')

    assert harness.obs.errors == [], f'桥内部异常被吞掉了：{harness.obs.errors}'
    assert harness.spans_named('llm.chat'), '孤立的 LLM_END 也要补出 llm.chat span'

    # 桥还活着：再跑一轮真实 Agent 仍能出完整 span 树（取 start_time 最大的那个 run）
    agent = _make_agent(OneToolThenAnswerLLM(), bus)
    list(agent.run([Message.user('再跑一轮')]))
    last_run = sorted(harness.spans_named('agent.run'), key=lambda span: span.start_time)[-1]
    assert last_run.status.status_code == StatusCode.OK
    assert len(harness.spans_named('llm.chat')) >= 3


def test_setup_tracing_does_not_override_global_provider():
    """setup_tracing 只返回 provider，不碰全局（否则测试之间必然串线）。"""
    from opentelemetry import trace

    before = trace.get_tracer_provider()
    exporter = InMemorySpanExporter()
    provider = setup_tracing('miniagent-test', exporter=exporter)
    after = trace.get_tracer_provider()
    assert provider is not before
    assert after is before, 'setup_tracing 覆盖了全局 TracerProvider'
    provider.shutdown()


def test_format_span_tree_renders_hierarchy(make_harness):
    """demo 用的 span 树渲染：根在第一行、step 缩进 2 格、llm/tool 缩进 4 格。"""
    harness = make_harness()
    agent = _make_agent(OneToolThenAnswerLLM(), harness.bus)
    list(agent.run([Message.user('你好')]))

    tree = format_span_tree(harness.spans())
    lines = tree.splitlines()
    assert lines[0].startswith('agent.run')
    # 按「行首缩进 + span 名」判断层级：step 行是 2 空格开头，子 span 是 4 空格开头
    step_lines = [line for line in lines if line.lstrip().startswith('agent.step')]
    child_lines = [
        line for line in lines
        if line.lstrip().startswith(('llm.chat', 'tool.call'))
    ]
    assert step_lines and all(line.startswith('  agent.step') for line in step_lines)
    assert child_lines and all(line.startswith('    ') for line in child_lines)
    assert any('cost.usd' in line for line in child_lines)


def test_demo_runs_offline_and_prints_span_tree(capsys):
    """`python -m miniagent.observability.demo` 的核心：无 API key、无 collector 也能打印。"""
    from miniagent.observability import demo

    demo.main()
    output = capsys.readouterr().out
    assert 'agent.run' in output
    assert 'agent.step' in output
    assert 'llm.chat' in output
    assert 'tool.call' in output
    assert 'miniagent.llm.tokens' in output
    assert '成本' in output and 'USD' in output
    assert demo.FakeLLM.model in output
