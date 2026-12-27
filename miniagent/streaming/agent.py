"""流式 Agent：主循环与 core.agent.Agent 完全一致，只把「拿 reply」换成逐帧读。

【为什么用继承 + 覆写 run，而不是新写一个循环】
    Agent.run 里藏着三件容易写错、又极关键的事：
      1. system message 只在历史开头没有 system 时插入；
      2. 每次 assistant 回复盖上 step 编号（function 消息与它共享同一个 step）；
      3. 一条回复里的多个 tool_calls 要逐个执行、逐个 yield function 消息。
    流式版如果复制一遍，以后任何一处逻辑改动都会和同步版漂移。继承之后
    tool_schemas / register_tool / _execute 全部复用，只剩「拿 reply」这一步不同。

【回退策略】
    如果注入的 llm 没有 chat_stream（老 LLMClient、测试假对象、第三方实现），
    自动退回 chat()。这样 StreamingAgent 可以和任何 LLM 搭配，L2 服务化时
    只需换一个类名，不必强依赖流式模型。

【契约】
    run(messages, on_delta=None) 的 yield 语义与 Agent.run 完全一致：
    yield Message（assistant / function，含 step），最后一个 assistant 即最终答案。
    额外行为只有两个：
      - 每个 content 增量回调 on_delta(text)（顺序与模型输出一致）；
      - 流里的 tool_call 碎片按 index 合并回 FunctionCall，并行调用不丢。
"""
from __future__ import annotations

from typing import Any, Callable, Dict, Iterable, Iterator, List, Optional

from miniagent.core.agent import Agent
from miniagent.core.message import FunctionCall, Message
from miniagent.streaming.sse import StreamDelta


def collect_message(deltas: Iterable[StreamDelta]) -> Message:
    """把一串 StreamDelta 还原成 Agent 能直接消费的 assistant Message。

    为什么放在 agent.py 而不是 client.py：
        client 层的职责是「拿到帧」，拼装成 Message 属于语义装配，和 Agent 的
        消费方式强相关。放在这里，client 保持薄，demo / server 也能直接 import
        这个函数来复用「流 -> 消息」的还原逻辑。

    拼装规则（也就是 SSE 碎片的对齐规则）：
        - content 增量按到达顺序拼接成 content；
        - tool_call 增量按 index 分组，name / arguments 都是碎片，直接累加；
        - usage / finish_reason 不参与 Message 的必需字段，但放进 extra 里保留，
          免得上层想记账时发现流式路径把统计信息丢了。
    """
    content_parts: List[str] = []
    # index -> {id, name, arguments}。用 dict 而不是 list 是因为并行工具调用的
    # 碎片可能乱序到达（index=1 的帧先到也合法），最后按 index 排序还原顺序。
    slots: Dict[int, Dict[str, Any]] = {}
    extra: Dict[str, Any] = {}

    for delta in deltas:
        if delta.kind == 'content':
            content_parts.append(delta.text)
        elif delta.kind == 'tool_call':
            slot = slots.setdefault(
                delta.index, {'id': None, 'name': '', 'arguments': ''})
            data = delta.data or {}
            if data.get('id'):
                slot['id'] = data['id']
            if data.get('name'):
                # name 也可能是碎片（部分服务端会逐字符吐函数名），按契约累加。
                slot['name'] += data['name']
            if data.get('arguments'):
                slot['arguments'] += data['arguments']
        elif delta.kind == 'usage':
            extra['usage'] = dict(delta.data or {})
        elif delta.kind == 'finish':
            finish_reason = (delta.data or {}).get('finish_reason')
            if finish_reason:
                extra['finish_reason'] = finish_reason

    calls: List[FunctionCall] = []
    for index in sorted(slots):
        slot = slots[index]
        if not slot['name']:
            # 只有 arguments 碎片、没有 name 的槽位是坏帧；宁可丢掉也不能构造
            # 一个名字为空的工具调用（Agent 执行时只会得到「没有名为 `` 的工具」）。
            continue
        # 与 llm._from_openai_message 保持一致：空 arguments 兜底成 '{}'，
        # 否则无参工具会拿到空串，json.loads('') 直接抛异常。
        calls.append(FunctionCall(name=slot['name'],
                                  arguments=slot['arguments'] or '{}'))

    message = Message.assistant(''.join(content_parts), function_calls=calls)
    message.extra.update(extra)
    return message


class StreamingAgent(Agent):
    """与 Agent 同签名、同 run() 语义，额外支持 on_delta 回调的 Agent。"""

    def run(self, messages: List[Message],
            on_delta: Optional[Callable[[str], None]] = None) -> Iterator[Message]:
        """跑一次任务，逐个 yield 本轮新产生的消息（与 Agent.run 一致）。

        Args:
            messages: 历史消息；前插 system message 的规则与父类相同。
            on_delta: 可选回调；每收到一个 content 增量就调用一次 on_delta(text)，
                用来把 token 实时推给 CLI / SSE 端点。工具调用帧不回调。
        """
        messages = list(messages)
        if self.system_message and (not messages or messages[0].role != 'system'):
            messages.insert(0, Message.system(self.system_message))

        for step in range(self.max_steps):
            # ---- 与父类唯一的区别：拿 reply 的方式 ----
            stream = getattr(self.llm, 'chat_stream', None)
            if callable(stream):
                collected: List[StreamDelta] = []
                # 边收边回调，但不影响完整消息的组装：收集完再 collect_message，
                # 这样 on_delta 只负责「实时展示」，最终 Message 仍是一次性完整的。
                for delta in stream(messages, tools=self.tool_schemas):
                    collected.append(delta)
                    if delta.kind == 'content' and on_delta is not None:
                        on_delta(delta.text)
                reply = collect_message(collected)
            else:
                # 老 LLM 没有流式接口：静默回退，行为与 Agent.run 完全一致。
                reply = self.llm.chat(messages, tools=self.tool_schemas)

            reply.step = step
            messages.append(reply)
            yield reply

            calls = reply.calls
            if not calls:
                return

            # 并行工具调用：与父类一样逐条执行、逐条 yield，不合并、不丢。
            for fc in calls:
                observation = self._execute(fc)
                fn_msg = Message.function(name=fc.name, content=observation, step=step)
                messages.append(fn_msg)
                yield fn_msg

        yield Message.stopped('max_steps', f'[已达到最大步数 {self.max_steps}，任务中止]')
