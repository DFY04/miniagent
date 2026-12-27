"""压缩时守住用户意图、完整的工具协议和原始检查点。"""
from copy import deepcopy

import pytest

from miniagent.checkpoint import Checkpoint
from miniagent.core import context
from miniagent.core.message import FunctionCall, Message
from miniagent.llm import _to_openai_messages
from miniagent.memory.short_term import ShortTermMemory


def _parallel(first='北京', second='杭州'):
    return [
        Message.assistant(function_calls=[FunctionCall('a', '{}'), FunctionCall('b', '{}')], step=1),
        Message.function('a', first, step=1),
        Message.function('b', second, step=1),
    ]


def test_parallel_results_stay_paired_in_current_and_old_turns():
    old = [Message.user('城市'), *_parallel(), Message.assistant('两地')]
    current = [Message.user('分别查销售额'), *_parallel()]
    msgs = [Message.system('答中文'), *old, *current]
    full = context.history_tokens(msgs)
    assert context.truncate(msgs, full) == msgs
    view = context.truncate(msgs, full - 1)
    assert view == [msgs[0], *current]
    wire = _to_openai_messages(view)
    assert [m['tool_call_id'] for m in wire[-2:]] == [c['id'] for c in wire[-3]['tool_calls']]


def test_large_call_arguments_count_even_when_content_is_empty():
    current = [Message.user('新问题')]
    call = Message.assistant(function_calls=[
        FunctionCall('a', '{}'), FunctionCall('b', '{"q":"' + '查' * 200 + '"}'),
    ])
    assert context.message_tokens(call) >= 200
    messages = [Message.user('旧问题'), call, *_parallel()[1:], *current]
    assert context.truncate(messages, 60) == current


def test_no_orphan_or_partial_results():
    call, first, second = _parallel()
    user = Message.user('查询')
    assert context.truncate([user, call, first], 100) == [user]
    assert context.truncate([user, call, second, first], 100) == [user]
    assert context.truncate([first, user, call, first, second], 100) == [user, call, first, second]


def test_recent_history_has_no_gaps():
    recent = [Message.user('上轮'), Message.assistant('杭州'), Message.user('本轮')]
    msgs = [Message.user('远'), Message.assistant('短'), Message.user('中'),
            Message.assistant('长' * 200), *recent]
    assert context.truncate(msgs, 50) == recent


def test_long_tool_output_reserves_short_results_and_preserves_checkpoint(tmp_path):
    mem = ShortTermMemory(80)
    mem.add(Message.user('比较两地'))
    for m in _parallel('表头' + '数' * 4096 + '合计', '完整结果'):
        mem.add(m)
    ckpt = Checkpoint(str(tmp_path), mem.message)
    ckpt.begin_step(1)
    raw = deepcopy(mem.message)
    view = mem.build(reserved_tokens=12)
    assert context.history_tokens(view) <= 68
    assert view[0] == raw[0] and view[-1] == raw[-1]
    assert view[-2].content.startswith('表头') and view[-2].content.endswith('合计')
    assert '已截断' in view[-2].content and view[-2].extra['truncated']
    assert view[-2].step == 1 and view[-2].name == 'a'
    assert ckpt.messages is mem.message and mem.message == raw
    ckpt.rollback(1)
    assert mem.build() == [raw[0]]


def test_impossibly_small_budget_keeps_user_and_latest_exchange():
    current = [Message.user('这条具体要求必须保留'), *_parallel('原' * 1000, '末' * 1000)]
    view = context.truncate([current[0], *_parallel(), *current[1:]], 1)
    assert view[:2] == current[:2]
    assert [m.content for m in view[2:]] == ['…', '…']


class _Summary:
    def __init__(self, text):
        self.text = text
        self.prompts = []

    def chat(self, messages, tools=None):
        self.prompts.append(messages[-1].content)
        return Message.assistant(self.text)


def test_summary_is_cached_by_content_and_never_becomes_a_system_instruction():
    llm = _Summary('杭州领先')
    mem = ShortTermMemory(180, llm)
    mem.message.extend([Message.system('中文'), Message.system('用万元'),
                        Message.user('旧' * 300), *_parallel(), Message.user('新问题')])
    original = deepcopy(mem.message)
    first = mem.build()
    assert first == mem.build()
    assert len(llm.prompts) == 1 and '新问题' not in llm.prompts[0]
    assert 'a({})' in llm.prompts[0] and '杭州' in llm.prompts[0]
    assert [m.role for m in first] == ['system', 'assistant', 'user']
    assert '中文' in first[0].content and '用万元' in first[0].content
    assert '杭州领先' in first[1].content
    assert mem.message == original
    # 同长度的历史可能已经被回滚和重写，旧摘要不能越过这一边界。
    mem.message[-2] = Message.function('b', '上海', step=1)
    llm.text = '上海领先'
    assert '上海领先' in mem.build()[1].content and len(llm.prompts) == 2


@pytest.mark.parametrize('summary', ['', '过长' * 5000])
def test_unusable_summary_falls_back_and_summary_input_is_bounded(summary):
    llm = _Summary(summary)
    msgs = [Message.user('旧' * 30000), Message.user('新问题')]
    assert context.compress(msgs, llm, 80) == context.truncate(msgs, 80)
    assert len(llm.prompts) == 1 and context.estimate_tokens(llm.prompts[0]) <= 80


def test_no_summary_call_for_only_current_tools():
    llm = _Summary('不应出现')
    msgs = [Message.user('对比'), *_parallel('甲' * 5000, '乙' * 5000)]
    view = context.compress(msgs, llm, 80)
    assert llm.prompts == []
    assert context.history_tokens(view) <= 80
    assert all('已截断' in m.content for m in view[-2:])


def test_unmodified_history_list_is_never_exposed():
    mem = ShortTermMemory(100)
    mem.add(Message.user('问题'))
    mem.build().clear()
    assert len(mem.message) == 1
