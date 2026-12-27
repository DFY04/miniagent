"""端到端评测只对正常完成的最终回答判分。"""
from types import SimpleNamespace

import pytest

from miniagent.core.agent import Agent
from miniagent.core.message import FunctionCall, Message
from miniagent.eval.harness import run_eval, score, write_report


CITIES = {'input': '数据库里一共有几个不同的城市？', 'expected': 3, 'scorer': 'numeric'}


def _evaluate(*replies):
    return run_eval(lambda: SimpleNamespace(run=lambda _: iter(replies)), [CITIES], verbose=False)


def test_max_steps_is_not_the_number_of_cities(tmp_path):
    class LoopLLM:
        def chat(self, messages, tools=None):
            return Message.assistant(function_call=FunctionCall('list_tables', '{}'))

    result = run_eval(lambda: Agent(llm=LoopLLM(), max_steps=3), [CITIES], verbose=False)
    row = result['rows'][0]
    assert '3' in row['answer']
    assert row['stop_reason'] == 'max_steps'
    assert row['steps'] == 3
    assert result['passed'] == 0
    assert result['failures'] == {'max_steps': 1}
    report = write_report(result, tmp_path / 'report.md').read_text(encoding='utf-8')
    assert '结束原因' in report and '`max_steps`' in report


@pytest.mark.parametrize('reason', ['loop', 'rejected', 'budget', 'rollback_budget', 'checkpoint_error'])
def test_stop_reason_takes_precedence_over_text(reason):
    final = Message.stopped(reason, '3')
    assert final.to_dict()['extra']['stop_reason'] == reason
    result = _evaluate(final)
    assert result['rows'][0]['stop_reason'] == reason
    assert result['failures'] == {reason: 1}
    assert result['accuracy'] == 0


@pytest.mark.parametrize('replies', [
    [],
    [Message.function('sql_query', '3')],
    [Message.assistant('3', function_call=FunctionCall('sql_query', '{}'))],
    [Message.assistant('3'), Message.user('3')],
])
def test_no_final_answer(replies):
    result = _evaluate(*replies)
    assert result['failures'] == {'incomplete': 1}
    assert result['rows'][0]['answer'] == ''


def test_exception_retains_partial_steps_and_continues():
    def run(messages):
        if messages[0].content == CITIES['input']:
            yield Message.assistant(function_call=FunctionCall('sql_query', '{}'), step=0)
            yield Message.function('sql_query', '查到 3 个城市', step=0)
            yield Message.assistant('3', step=1)
            raise RuntimeError('中途断流')
        yield Message.assistant('杭州')

    result = run_eval(lambda: SimpleNamespace(run=run),
                      [CITIES, {'input': '哪个城市第一？', 'expected': '杭州'}], verbose=False)
    failed, passed = result['rows']
    assert failed['kind'] == 'exception'
    assert failed['steps'] == 2 and failed['tokens'] > 0
    assert '中途断流' in failed['error']
    assert failed['answer'] == ''
    assert passed['ok'] and passed['stop_reason'] == 'done'
    assert result['accuracy'] == 0.5


def test_success_and_answer_classification():
    final = Message.assistant('一共有 3 个城市')
    final.extra['stop_reason'] = 'done'
    assert _evaluate(Message.function('sql_query', '3'), final)['passed'] == 1
    assert _evaluate(Message.assistant(' '))['failures'] == {'empty_answer': 1}
    assert _evaluate(Message.assistant('2'))['failures'] == {'wrong_answer': 1}


def test_zero_empty_and_exact_scoring():
    assert score('合计 0', 0)
    assert not score('合计 3', 0)
    assert not score('任意回答', '  ')
    assert score(' 0 ', 0, 'exact')
    assert not score('杭州不是第一，上海才是。', '杭州', 'exact')
    assert score('3620', 3650, 'numeric')
    assert not score('3620', 3650, 'exact')
    assert score('2024,2023', '2023,2024', 'set_match')
