"""P18 · 并行工具调用（一条 assistant 消息里多个 function_call）。

覆盖三件事：
  1. Message：function_calls / function_call / calls 的兼容关系
  2. Agent：一条回复里的多个调用按顺序执行、各自回填 function 消息
  3. OpenAI 适配器：多个 tool_calls 的解析与 tool_call_id 配对
"""
from __future__ import annotations

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

from miniagent.core.agent import Agent  # noqa: E402
from miniagent.core.message import FunctionCall, Message  # noqa: E402
from miniagent.core.tool import BaseTool  # noqa: E402
from miniagent.llm import _from_openai_message, _to_openai_messages  # noqa: E402


class _EchoTool(BaseTool):
    """把参数原样返回，方便断言执行顺序。"""

    def __init__(self, name: str):
        self.name = name
        self.description = f'echo {name}'
        self.parameters = {'type': 'object', 'properties': {}, 'required': []}
        super().__init__(cfg=None)

    def call(self, params, **kwargs) -> str:
        return f'{self.name}:{params}'


class ScriptedLLM:
    """第一次返回带多个 function_call 的 assistant，之后返回普通文本。"""

    def __init__(self, reply: Message):
        self.reply = reply
        self.calls = 0

    def chat(self, messages, tools=None):
        self.calls += 1
        if self.calls == 1:
            return self.reply
        return Message.assistant('done')


# ==================== Message ====================

def test_message_calls_property_falls_back_to_single():
    fc = FunctionCall('now', '{}')
    assert Message.assistant(function_call=fc).calls == [fc]
    assert Message.assistant(function_calls=[fc]).calls == [fc]
    assert Message.assistant('hi').calls == []


def test_message_assistant_normalizes_first_call():
    a, b = FunctionCall('a', '{}'), FunctionCall('b', '{}')
    msg = Message.assistant(function_calls=[a, b])
    assert msg.function_call is a          # 老字段 = 第一个，兼容旧代码
    assert msg.function_calls == [a, b]


def test_message_to_dict_keeps_multi_calls():
    a, b = FunctionCall('a', '{}'), FunctionCall('b', '{}')
    d = Message.assistant(function_calls=[a, b]).to_dict()
    assert [x['name'] for x in d['function_calls']] == ['a', 'b']


# ==================== Agent ====================

def test_agent_executes_parallel_calls_in_order():
    a = FunctionCall('echo_a', '{"x": 1}')
    b = FunctionCall('echo_b', '{"y": 2}')
    agent = Agent(
        llm=ScriptedLLM(Message.assistant(function_calls=[a, b])),
        tools=[_EchoTool('echo_a'), _EchoTool('echo_b')],
        max_steps=1,
    )
    produced = list(agent.run([Message.user('go')]))

    roles = [m.role for m in produced[:3]]
    assert roles == ['assistant', 'function', 'function']
    assert produced[0].step == produced[1].step == produced[2].step == 0
    assert produced[1].name == 'echo_a' and 'echo_a' in produced[1].content
    assert produced[2].name == 'echo_b' and 'echo_b' in produced[2].content


def test_agent_single_call_still_works():
    fc = FunctionCall('echo_a', '{}')
    agent = Agent(llm=ScriptedLLM(Message.assistant(function_call=fc)),
                  tools=[_EchoTool('echo_a')], max_steps=1)
    produced = list(agent.run([Message.user('go')]))
    assert [m.role for m in produced[:2]] == ['assistant', 'function']


# ==================== OpenAI 适配器 ====================

def test_from_openai_message_parses_all_tool_calls():
    msg = _from_openai_message({
        'content': '',
        'tool_calls': [
            {'id': 'c1', 'function': {'name': 'a', 'arguments': '{"x":1}'}},
            {'id': 'c2', 'function': {'name': 'b', 'arguments': '{"y":2}'}},
        ],
    })
    assert [c.name for c in msg.calls] == ['a', 'b']
    assert msg.function_call.name == 'a'


def test_to_openai_messages_pairs_ids_for_parallel():
    a, b = FunctionCall('a', '{}'), FunctionCall('b', '{}')
    msgs = [
        Message.user('go'),
        Message.assistant(function_calls=[a, b], step=0),
        Message.function('a', 'ra', step=0),
        Message.function('b', 'rb', step=0),
    ]
    out = _to_openai_messages(msgs)
    assistant = out[1]
    assert len(assistant['tool_calls']) == 2
    ids = [c['id'] for c in assistant['tool_calls']]
    tool_msgs = [m for m in out if m['role'] == 'tool']
    assert [m['tool_call_id'] for m in tool_msgs] == ids   # 一一对应、不重复


def main() -> None:
    tests = [(k, v) for k, v in sorted(globals().items())
             if k.startswith('test_') and callable(v)]
    for name, fn in tests:
        fn()
        print(f'  ✅ {name}')
    print(f'\n✅ {len(tests)} 个并行调用测试通过')


if __name__ == '__main__':
    main()
