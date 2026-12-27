"""Agent 主循环（带事件埋点版）。

和 core/agent.py 是同一套 think → act → observe 循环，区别只在于这里会在关键节点
emit 事件：tracer / budget / retry / approval / rollback 这些横切能力都以订阅者
的形式挂到 EventBus 上，主循环本身不写死它们。

埋点位置（7 处）：
    RUN_START   → run() 开头
    LLM_START   → 每次问模型之前
    LLM_END     → 模型回话之后
    TOOL_START  → 每次执行工具之前
    TOOL_END    → 工具返回之后
    STEP_END    → 一步结束
    RUN_END     → 任务结束和终止原因
"""
from __future__ import annotations

from typing import Dict, Iterator, List, Optional, Union

import time
from miniagent.core.context import estimate_tokens
from miniagent.core.hooks import ApprovalRejected, EventBus, EventType
from miniagent.core.message import FunctionCall, Message
from miniagent.core.tool import TOOL_REGISTRY, BaseTool

from miniagent.memory.short_term import ShortTermMemory
from miniagent.runtime.budget import BudgetExceeded
from miniagent.runtime.retry import LoopDetected, with_retry  # ★ P07：重试 + 死循环检测


class CheckpointError(RuntimeError):
    """存档或恢复不完整，不能把本次任务报告为成功。"""


class Agent:
    """一个最小的工具调用 Agent（带 hooks）。

    llm 需要实现 `chat(messages, tools=None) -> Message`。
    bus 不传也能用 —— 那样就一个事件都不发。
    """

    def __init__(
        self,
        llm,
        system_message: str = '',
        tools: Optional[List[Union[str, dict, BaseTool]]] = None,
        max_steps: int = 10,
        mem=None,
        approve=None,
        bus=None,
        rag=None,
        budget=None,                             # ★ P06：预算（不传 = 不限制）
        loop_detector=None,                      # ★ P07：死循环检测器（不传 = 不检测）
        max_retries: int = 3,                    # ★ P07：LLM 调用失败最多重试几次（0 = 一次都不重试）
        base_delay: float = 1.0,                 # ★ P07：退避基数（1 → 2 → 4 秒）
        sleep=time.sleep,                        # ★ P07：可注入的睡眠函数（测试传假的，免得真等）
        ckpt=None,                               # ★ P10：检查点（不传 = 不存档、不回滚）
        rollback_gate=None,                      # ★ P10：回滚决策来源（不传 = 不问、不回滚）
        max_rollbacks: int = 3,                  # ★ P10：最多回滚几次（防"滚回开头又跑一遍"）
        max_tool_calls: Optional[int] = None,
        rollback_on_abort: bool = False,
    ):
        if rollback_on_abort and ckpt is None:
            raise ValueError('自动回滚需要 Checkpoint 和独立工作目录')
        if max_tool_calls is not None and max_tool_calls < 0:
            raise ValueError('max_tool_calls 必须非负')
        self.rollback_on_abort = rollback_on_abort
        self.max_tool_calls = max_tool_calls
        self.approve = approve
        self.mem = mem
        self.llm = llm
        self.system_message = system_message
        self.max_steps = max_steps
        self.bus = bus if bus is not None or budget is None else EventBus()
        self.budget = budget
        self.rag = rag
        self.loop_detector = loop_detector       # ★ P07：只要有 .check(tool_name, args) 就行（鸭子类型）
        self.max_retries = max_retries
        self.base_delay = base_delay
        self.sleep = sleep
        # ★ P10：两个都默认 None —— 不传 = 整套回滚能力彻底不参与，老行为一字不变
        self.ckpt = ckpt
        self.rollback_gate = rollback_gate
        self.max_rollbacks = max_rollbacks
        self.tool_map: Dict[str, BaseTool] = {}
        for t in (tools or []):
            self.register_tool(t)
        # ★ 注意：system_message 不在这里处理了。
        #   以前是 `if self.mem is not None: self.mem.add(Message.system(...))`，
        #   后果是不传 mem 时这句提示词被【静默丢弃】，模型根本看不到
        #   （bfcl 评测 Agent(llm=llm, system_message='...') 就踩了这个坑）。
        #   现在统一在 run() 里注入，和 core/agent.py、core/hooks_agent.py 一致。
        if self.rag is not None:                 # ★ 判空：不传 rag 就不建库
            self.rag.add_documents()
        if self.budget is not None and self.bus is not None:
            self.budget.attach(self.bus)
    # ---------------- 工具挂载（第二级注册表） ----------------
    def register_tool(self, t: Union[str, dict, BaseTool]) -> None:
        if isinstance(t, BaseTool):
            self.tool_map[t.name] = t
        elif isinstance(t, str):
            self.tool_map[t] = self._instantiate(t, cfg=None)
        elif isinstance(t, dict):
            name = t.get('name')
            if not name:
                raise ValueError(f'工具配置缺少 name 字段: {t}')
            self.tool_map[name] = self._instantiate(name, cfg=t)
        else:
            raise TypeError(f'不支持的工具类型: {type(t)}')

    @staticmethod
    def _instantiate(name: str, cfg: Optional[dict]) -> BaseTool:
        if name not in TOOL_REGISTRY:
            raise ValueError(f'工具 `{name}` 未注册。请确认已 import 对应模块。')
        return TOOL_REGISTRY[name](cfg)

    @property
    def tool_schemas(self) -> List[dict]:
        return [t.schema for t in self.tool_map.values()]

    # ---------------- 发事件的小助手 ----------------
    def _emit(self, event_type: EventType, **data) -> None:
        """★ 没传 bus 就什么都不做。
        有了它，run() 里就不用到处写 `if self.bus:`，可读性高很多。"""
        if self.bus:
            self.bus.emit(event_type, **data)

    def _history(self, messages, docs):
        """仅在送给模型的副本上压缩，并为外部指令和参考资料预留空间。"""
        reference = ''
        if docs:
            reference = '参考资料：\n' + '\n'.join(f'[{i}] {d}' for i, d in enumerate(docs, 1))
        if isinstance(self.mem, ShortTermMemory):
            reserved = estimate_tokens(self.system_message) + estimate_tokens(reference)
            history = self.mem.build(reserved_tokens=reserved)
        elif self.mem is not None:
            history = self.mem.build()
        else:
            history = list(messages)
        instructions = [m.content for m in history if m.role == 'system']
        if not instructions and self.system_message:
            instructions.append(self.system_message)
        if reference:
            instructions.append(reference)
        if instructions:
            return [Message.system('\n\n'.join(instructions)),
                    *(m for m in history if m.role != 'system')]
        return history

    def _rollback(self, target: int) -> None:
        step = self.ckpt.step
        try:
            self.ckpt.rollback(target)
        except Exception as exc:
            self._emit(EventType.CKPT_ERROR, where='rollback', error=str(exc), target=target)
            raise CheckpointError(f'回滚到第 {target} 步失败，需检查文件和快照：{exc}') from exc
        self._emit(EventType.ROLLBACK, step=step, target=target)

    def run(self, messages: List[Message]) -> Iterator[Message]:
        """一次任务的生命周期。中止原因同时提供给事件订阅者和消息消费者。"""
        messages = list(messages)
        start = 0
        if self.ckpt is not None:
            history = self.mem.message if self.mem is not None else messages
            # 上轮最终回答没有工具日志，也要避免误删。新旧工作目录都按实际进度起步。
            prior = max((m.step + 1 for m in history if m.step is not None), default=0)
            start = max(self.ckpt.next_step(), prior)
            self.ckpt.bind(history)
            self.ckpt.begin_step(start)
        self._emit(EventType.RUN_START)
        try:
            outcome = yield from self._run_steps(messages, start)
        except (Exception, KeyboardInterrupt, GeneratorExit):
            # 生成器被显式关闭、模型报错或用户中断，也走同一套清理逻辑。
            try:
                if self.rollback_on_abort:
                    self._rollback(start)
            except CheckpointError:
                self._emit(EventType.RUN_END, reason='checkpoint_error')
                raise
            self._emit(EventType.RUN_END, reason='exception')
            raise

        if outcome is None:
            self._emit(EventType.RUN_END, reason='done')
            return
        if self.rollback_on_abort:
            try:
                self._rollback(start)
                outcome.extra['rolled_back_to'] = start
                outcome.content += f' 已撤销本轮已登记的文件改动，回到第 {start} 步之前。'
            except CheckpointError as exc:
                outcome = Message.stopped('checkpoint_error', f'{outcome.content} {exc}')
        self._emit(EventType.RUN_END, reason=outcome.extra['stop_reason'])
        yield outcome

    def _run_steps(self, messages, start):
        if self.loop_detector is not None:
            self.loop_detector.reset()
        query = messages[-1].content if messages else ''
        self._emit(EventType.RAG_START, query=query)
        docs = []
        try:
            if self.rag is not None and query:
                docs = (self.rag.search(query).get('documents') or [[]])[0]
        except Exception as exc:
            self._emit(EventType.RAG_END, query=query, hits=0, error=str(exc))
        else:
            self._emit(EventType.RAG_END, query=query, hits=len(docs))

        if self.mem is not None:
            for message in messages:
                self.mem.add(message)
        remember = self.mem.add if self.mem is not None else messages.append
        step = start
        rollbacks = tool_count = 0
        # 逻辑步号允许回退，模型轮数和工具次数始终单调增加。
        for _ in range(self.max_steps):
            if self.ckpt is not None:
                self.ckpt.begin_step(step)
            if self.budget is not None:
                try:
                    self.budget.check()
                except BudgetExceeded as exc:
                    return Message.stopped('budget', f'[已超出预算，任务中止] {exc}')

            history = self._history(messages, docs)
            self._emit(EventType.LLM_START, step=step, messages=history)
            reply = with_retry(
                lambda: self.llm.chat(history, tools=self.tool_schemas),
                max_retries=self.max_retries, base_delay=self.base_delay,
                sleep=self.sleep, on_retry=self._on_llm_retry,
            )
            reply.step = step
            self._emit(EventType.LLM_END, reply=reply)
            remember(reply)
            yield reply
            calls = reply.calls
            if not calls:
                return None

            # 整批检查数量，不能先写了一半才发现本轮预算不足。
            if self.max_tool_calls is not None and tool_count + len(calls) > self.max_tool_calls:
                return Message.stopped('tool_budget', f'[工具调用上限 {self.max_tool_calls}，本批未执行]')
            for fc in calls:
                try:
                    if self.loop_detector is not None:
                        self.loop_detector.check(fc.name, fc.arguments)
                    tool = self.tool_map.get(fc.name)
                    self._emit(EventType.TOOL_START, name=fc.name, args=fc.arguments,
                               requires_approval=getattr(tool, 'requires_approval', False))
                    tool_count += 1
                    observation = self._execute(fc)
                except ApprovalRejected as exc:
                    return Message.stopped('rejected', f'[操作被拒绝] {exc}')
                except LoopDetected as exc:
                    return Message.stopped('loop', f'[检测到重复调用，已中止] {exc}')
                except CheckpointError as exc:
                    return Message.stopped('checkpoint_error', f'[存档失败] {exc}')
                self._emit(EventType.TOOL_END, name=fc.name, result=observation)
                result = Message.function(name=fc.name, content=observation, step=step)
                remember(result)
                yield result
            self._emit(EventType.STEP_END, step=step)

            if self.ckpt is not None and self.rollback_gate is not None:
                target = self.rollback_gate.decide(step)
                if target is not None:
                    if self.rollback_on_abort and target < start:
                        return Message.stopped('checkpoint_error', '自动回滚模式不允许撤销更早的任务。')
                    rollbacks += 1
                    if rollbacks > self.max_rollbacks:
                        return Message.stopped('rollback_budget',
                                               f'[回滚次数已达上限 {self.max_rollbacks}，任务中止]')
                    try:
                        self._rollback(target)
                    except CheckpointError as exc:
                        return Message.stopped('checkpoint_error', str(exc))
                    step = target
                    continue
            step += 1
        return Message.stopped('max_steps', f'[已达到最大步数 {self.max_steps}，任务中止]')

    def _on_llm_retry(self, attempt: int, wait: float, err: BaseException) -> None:
        self._emit(EventType.LLM_RETRY, attempt=attempt, wait=wait, error=str(err))

    def _snapshot_writes(self, tool, args) -> bool:
        if self.ckpt is None:
            return True
        try:
            paths = list(tool.declare_writes(args) or [])
        except Exception as exc:
            self._emit(EventType.CKPT_ERROR, name=tool.name, error=str(exc), where='declare_writes')
            if self.rollback_on_abort:
                raise CheckpointError(f'{tool.name} 无法声明写入范围，已阻止执行') from exc
            return False
        for path in paths:
            try:
                self.ckpt.snapshot_file(path)
            except Exception as exc:
                self._emit(EventType.CKPT_ERROR, name=tool.name, path=str(path),
                           error=str(exc), where='snapshot_file')
                raise CheckpointError(f'{tool.name} 快照失败，已阻止执行：{exc}') from exc
        return True

    def _execute(self, fc: FunctionCall) -> str:
        """普通工具错误可反馈给模型。缺失快照时不能继续写入。"""
        tool = self.tool_map.get(fc.name)
        if tool is None:
            return f'错误：没有名为 {fc.name} 的工具。可用工具：{list(self.tool_map)}'
        if not self._snapshot_writes(tool, fc.arguments):
            return f'工具 {fc.name} 无法声明写入范围，本次未执行'
        try:
            observation = str(tool.call(fc.arguments))
        except Exception as exc:
            observation = (f'工具 `{fc.name}` 执行失败：{type(exc).__name__}: {exc}'
                           '（请换参数或换工具）')
        if self.ckpt is not None:
            try:
                self.ckpt.log_tool_call(fc.name, fc.arguments, observation)
            except Exception as exc:
                self._emit(EventType.CKPT_ERROR, name=fc.name, error=str(exc), where='log_tool_call')
                raise CheckpointError(f'{fc.name} 执行后记账失败：{exc}') from exc
        return observation
