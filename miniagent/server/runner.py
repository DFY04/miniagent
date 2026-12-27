"""Runner：把「Agent 跑一轮」抽象成「一串结构化事件」。

【为什么要有 Runner 这层】
    Agent.run() 只会 yield Message；而 HTTP 的 SSE 需要的是
    run_start / delta / tool_call / tool_result / message / run_end 这种
    「带类型的事件」。直接在 app.py 里写转换逻辑，会让 HTTP 层知道太多
    Agent 内部结构（Message.calls、step…），以后换执行器就得改路由。

    抽成 Runner 协议后：
      - app.py 只负责「事件进队列 -> 出 SSE」，完全不懂 Agent；
      - 测试可以注入 FailingRunner 精确测错误路径；
      - 以后接异步/多智能体执行器，只要还产出 RunEvent 就行。

【为什么优先 StreamingAgent、还要看 LLM 会不会流式】
    L1 的 StreamingAgent 在有 chat_stream 的 LLM 上才能逐 token 回调。
    如果注入的是「只会 chat() 的假 LLM」（离线测试就是这么干的），
    StreamingAgent 也无法产生增量 —— 这时主动退回 core.agent.Agent，
    并把每条 assistant 消息的完整内容合成一个 delta 事件发出去。
    效果：接口的事件形状完全一致，只是 delta 的粒度退化成「一整段」。

【为什么 delta 用后台线程 + 队列泵】
    on_delta 是 StreamingAgent 在迭代过程中同步调用的；而 Runner.run 本身
    是生成器，只能在自己 yield 时把事件交给消费者。若直接把 delta 收进
    列表、等消息产出后再发，第一段 token 要等整轮回复完才到客户端 ——
    流式就名存实亡了。所以迭代 Agent 放到后台线程、delta 通过 Queue
    即时传出来，主生成器阻塞读队列，真正做到「来一个发一个」。
"""
from __future__ import annotations

import queue
import threading
from dataclasses import dataclass, field
from typing import Any, Callable, Iterator, Protocol, runtime_checkable

from miniagent.core.message import Message
from miniagent.server.sessions import SessionStore

DEFAULT_SYSTEM_MESSAGE = (
    '你是一个通过 HTTP 提供服务的智能助手。回答时优先依据工具返回的结果；'
    '不确定就直说，不要编造。'
)

# 事件类型白名单（app.py 的 SSE 契约就是这 7 种）
EVENT_KINDS: tuple[str, ...] = (
    'run_start',
    'delta',
    'tool_call',
    'tool_result',
    'message',
    'run_end',
    'error',
)


@dataclass
class RunEvent:
    """一个 SSE 事件。event 是事件名，data 是会被 json.dumps 的负载。"""

    event: str
    data: dict[str, Any] = field(default_factory=dict)


@runtime_checkable
class Runner(Protocol):
    """执行器协议：给问题 + 会话，产出一串事件。

    只要求「产出事件」这一件事，不规定内部用同步 Agent、异步 Agent 还是
    多智能体编排 —— app.py 对实现一无所知。
    """

    def run(self, question: str, session_id: str, max_steps: int) -> Iterator[RunEvent]: ...


# ---------------------------------------------------------------------------
#  内部哨兵：后台迭代线程和主生成器之间的控制消息
# ---------------------------------------------------------------------------
class _AgentFailure:
    """后台线程里 Agent 抛了异常：原样带回主线程再抛，让 app.py 统一兜。"""

    __slots__ = ('exc',)

    def __init__(self, exc: BaseException) -> None:
        self.exc = exc


_DONE = object()


def _load_streaming_agent_class() -> type | None:
    """尝试拿 L1 的 StreamingAgent；不存在（L1 未交付）就返回 None。

    这里要求「ImportError 才回退」而不是让 import 失败整个服务起不来：
    L2 必须能独立运行（TECH_STACK §2：不依赖 L1 也能跑）。
    """
    try:
        from miniagent.streaming import StreamingAgent  # type: ignore[import-not-found]
    except ImportError:
        return None
    return StreamingAgent


class DefaultRunner:
    """默认执行器：拼会话历史 -> 建 Agent -> 跑 -> 翻译成 RunEvent。

    参数:
        session_store: 会话历史读写（多轮对话的关键）。
        llm_factory:   ``() -> llm``；测试注入假 LLM。默认延迟构造真实
                       LLMClient（这样没有 API key 时 import 也不会炸，
                       只会在真正跑 run 时报错并被转成 error 事件）。
        tools:         Agent 要挂的工具（BaseTool 实例 / 名字 / dict）。
        system_message: 单条 system 人设，由 Agent 注入。
    """

    def __init__(
        self,
        session_store: SessionStore,
        *,
        llm_factory: Callable[[], Any] | None = None,
        tools: list[Any] | None = None,
        system_message: str = DEFAULT_SYSTEM_MESSAGE,
    ) -> None:
        self.session_store = session_store
        self.llm_factory = llm_factory or _default_llm_factory
        self.tools = list(tools) if tools else []
        self.system_message = system_message

    # ---------------- 主入口 ----------------
    def run(self, question: str, session_id: str, max_steps: int = 10) -> Iterator[RunEvent]:
        """跑一轮：产出 delta/tool_call/tool_result/message，最后一定产 run_end。

        事件顺序（单步、无工具时）::

            delta(content) -> message(assistant) -> run_end

        有工具时::

            tool_call -> tool_result -> delta -> message -> run_end
        """
        question = (question or '').strip()
        if not question:
            raise ValueError('question 不能为空')
        if max_steps < 1:
            raise ValueError(f'max_steps 必须 >= 1，收到 {max_steps!r}')

        # ① 先拼上下文：历史（不含 system）+ 本次用户问题
        history = self.session_store.history(session_id)
        user_message = Message.user(question)
        messages = [*history, user_message]

        # ② 建 Agent（每次 run 一个 LLM 实例：避免共享状态影响并发）
        agent, streaming = self._build_agent(max_steps)

        # ③ 用户消息先入库：即使本轮中途崩了，历史里也能看到「问过什么」
        self.session_store.append(session_id, [user_message])

        produced: list[Message] = []
        final_answer = ''
        steps = 0
        try:
            for item in self._iter_agent_items(agent, messages, streaming):
                # 流式 delta 是「半成品事件」，直接透传
                if isinstance(item, RunEvent):
                    yield item
                    continue

                message = item
                produced.append(message)
                if message.role == 'assistant' and message.content:
                    final_answer = message.content
                if message.step is not None:
                    steps = max(steps, int(message.step) + 1)
                yield from self._events_for_message(
                    message, synthesize_delta=not streaming
                )
        finally:
            # 无论成功/失败/客户端断开，把已经产出的消息写回会话；
            # 这样 trace 和真实对话历史不会因为半路异常丢一半。
            if produced:
                self.session_store.append(session_id, produced)

        # 正常耗尽生成器也可能是保护机制中止。只信最后一条消息的内部
        # 标记，不能凭步数或正文猜测（最后一步也能正常答完）。
        stop_reason = (produced[-1].extra.get('stop_reason') if produced else None) or 'done'
        yield RunEvent(
            'run_end',
            {
                'status': 'ok' if stop_reason == 'done' else 'error',
                'stop_reason': stop_reason,
                'final_answer': final_answer,
                'steps': steps,
                'session_id': session_id,
                'message_count': len(produced),
            },
        )

    # ---------------- Agent 装配 ----------------
    def _build_agent(self, max_steps: int) -> tuple[Any, bool]:
        """返回 (agent, 是否具备流式能力)。

        只有「L1 存在」且「LLM 真的实现了 chat_stream」才用 StreamingAgent；
        否则用 core.agent.Agent。CLI 的独立审批、预算和回滚配置不会自动传给 HTTP。
        """
        llm = self.llm_factory()
        streaming_class = _load_streaming_agent_class()
        if streaming_class is not None and hasattr(llm, 'chat_stream'):
            agent = streaming_class(
                llm=llm,
                system_message=self.system_message,
                tools=self.tools,
                max_steps=max_steps,
            )
            return agent, True

        from miniagent.core.agent import Agent

        agent = Agent(
            llm=llm,
            system_message=self.system_message,
            tools=self.tools,
            max_steps=max_steps,
        )
        return agent, False

    # ---------------- 迭代 Agent：同步 / 流式两条路 ----------------
    def _iter_agent_items(
        self, agent: Any, messages: list[Message], streaming: bool
    ) -> Iterator[Any]:
        """产出 Message；流式模式下还会夹带 delta 的 RunEvent。

        非流式直接迭代（简单、栈清晰）；流式起后台线程泵队列，见模块 docstring。
        """
        if not streaming:
            yield from agent.run(messages)
            return

        delta_queue: 'queue.Queue[Any]' = queue.Queue()

        def on_delta(text: str) -> None:
            delta_queue.put(RunEvent('delta', {'text': str(text)}))

        def worker() -> None:
            try:
                for message in agent.run(messages, on_delta=on_delta):
                    delta_queue.put(message)
            except BaseException as exc:  # noqa: BLE001 - 原样交给主线程处理
                delta_queue.put(_AgentFailure(exc))
            finally:
                delta_queue.put(_DONE)

        threading.Thread(
            target=worker, name='miniagent-stream-pump', daemon=True
        ).start()

        while True:
            item = delta_queue.get()
            if item is _DONE:
                return
            if isinstance(item, _AgentFailure):
                raise item.exc
            yield item

    # ---------------- Message -> RunEvent ----------------
    def _events_for_message(
        self, message: Message, *, synthesize_delta: bool
    ) -> Iterator[RunEvent]:
        """把一条 Message 翻译成事件。

        - assistant 的正文 -> delta（非流式时整段合成）+ message
        - assistant 的每个工具请求 -> tool_call（.calls 支持并行多工具）
        - function 结果 -> tool_result
        """
        if message.role == 'assistant':
            if message.content:
                if synthesize_delta:
                    yield RunEvent(
                        'delta', {'text': message.content, 'step': message.step}
                    )
                yield RunEvent(
                    'message',
                    {
                        'role': 'assistant',
                        'content': message.content,
                        'step': message.step,
                    },
                )
            for index, call in enumerate(message.calls):
                yield RunEvent(
                    'tool_call',
                    {
                        'name': call.name,
                        'arguments': call.arguments,
                        'step': message.step,
                        'index': index,
                    },
                )
            return

        if message.role == 'function':
            yield RunEvent(
                'tool_result',
                {
                    'name': message.name,
                    'content': message.content,
                    'step': message.step,
                },
            )
            return

        # system / user 一般不会从 Agent.run 里出来；出现了也照实透传
        yield RunEvent(
            'message',
            {'role': message.role, 'content': message.content, 'step': message.step},
        )


def _default_llm_factory() -> Any:
    """默认 LLM：延迟 import，避免「没装 key/依赖」时连模块都导入失败。

    为什么不在模块顶层 import LLMClient：
        server 包被测试/其他 lane import 时不应要求环境里有 API key；
        真正缺 key 时错误会发生在 run 线程里，被 app.py 转成 error 事件，
        客户端能拿到明确的失败原因（而不是进程起不来）。
    """
    from miniagent.llm import LLMClient, build_llm_cfg

    return LLMClient(build_llm_cfg())
