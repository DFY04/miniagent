"""开发者运行时集成回归。使用本地临时文件、脚本回复及模拟 HTTP。"""
import io
import json
from unittest.mock import patch

import pytest

from miniagent import cli
from miniagent.checkpoint import Checkpoint
from miniagent.core.hooks import EventBus, EventType
from miniagent.core.mem_agent import Agent
from miniagent.core.message import FunctionCall, Message
from miniagent.eval.harness import run_eval
from miniagent.memory.short_term import ShortTermMemory
from miniagent.runtime.approval import ApprovalGate
from miniagent.runtime.rollback import RollbackGate
from miniagent.tools import demo_tools, file_tools  # noqa: F401


class Script:
    def __init__(self, *responses):
        self.responses = iter(responses)
        self.prompts = []

    def chat(self, messages, tools=None):
        self.prompts.append(list(messages))
        reply = next(self.responses)
        if isinstance(reply, BaseException):
            raise reply
        return reply


def write(text):
    args = json.dumps({'path': 'config.txt', 'content': text})
    return Message.assistant(function_call=FunctionCall('write_file', args))


def build(tmp_path, script, **kwargs):
    mem = ShortTermMemory(128)
    ckpt = Checkpoint(tmp_path, mem.message)
    return Agent(llm=Script(*script), mem=mem, ckpt=ckpt, rollback_on_abort=True,
                 tools=[{'name': 'write_file', 'root': str(tmp_path)}], max_retries=0,
                 **kwargs)


def test_new_run_does_not_rollback_previous_answer_or_writes(tmp_path):
    agent = build(tmp_path, [write('good'), Message.assistant('完成'), write('bad')])
    list(agent.run([Message.user('第一轮')]))
    before = list(agent.mem.message)
    agent.max_steps = 1
    result = list(agent.run([Message.user('第二轮')]))
    assert result[-1].extra == {'stop_reason': 'max_steps', 'rolled_back_to': 2}
    assert (tmp_path / 'config.txt').read_text() == 'good'
    assert agent.mem.message == before + [Message.user('第二轮')]


@pytest.mark.parametrize('error', [TimeoutError('模型超时'), KeyboardInterrupt()])
def test_rollback_on_error_and_interrupt(tmp_path, error):
    events = []
    bus = EventBus()
    bus.subscribe_all(lambda event, **data: events.append((event, data)))
    agent = build(tmp_path, [write('temp'), error], bus=bus)
    with pytest.raises(type(error)):
        list(agent.run([Message.user('任务')]))
    assert not (tmp_path / 'config.txt').exists()
    assert [m.role for m in agent.mem.message] == ['user']
    assert [e for e, _ in events[-2:]] == [EventType.ROLLBACK, EventType.RUN_END]
    assert events[-1][1]['reason'] == 'exception'


def test_close_generator_undoes_partial_run(tmp_path):
    agent = build(tmp_path, [write('temp')])
    stream = agent.run([Message.user('任务')])
    next(stream)
    assert next(stream).role == 'function'
    assert (tmp_path / 'config.txt').is_file()
    stream.close()
    assert not (tmp_path / 'config.txt').exists()


def test_snapshot_failure_blocks_write(tmp_path, monkeypatch):
    path = tmp_path / 'config.txt'
    path.write_text('V0')
    agent = build(tmp_path, [write('V1')])
    def fail(path):
        raise OSError('disk full')
    monkeypatch.setattr(agent.ckpt, 'snapshot_file', fail)
    out = list(agent.run([Message.user('任务')]))
    assert out[-1].extra['stop_reason'] == 'checkpoint_error'
    assert path.read_text() == 'V0'
    assert not any(m.role == 'function' for m in out)


def test_missing_restore_does_not_claim_success(tmp_path, monkeypatch):
    agent = build(tmp_path, [write('temp')], max_steps=1)
    def fail(step):
        raise FileNotFoundError('snapshot missing')
    monkeypatch.setattr(agent.ckpt, 'rollback', fail)
    out = list(agent.run([Message.user('任务')]))
    assert out[-1].extra == {'stop_reason': 'checkpoint_error'}
    assert 'snapshot missing' in out[-1].content


@pytest.mark.parametrize('cap, expected', [(2, 'max_steps'), (1, 'tool_budget')])
def test_manual_rollback_does_not_refill_limits(tmp_path, cap, expected):
    agent = build(tmp_path, [write('a'), write('b')], max_steps=2, max_tool_calls=cap,
                  rollback_gate=RollbackGate(policy=lambda _: 0))
    row = run_eval(lambda: agent, [{'input': 'go', 'expected': 2, 'scorer': 'numeric'}],
                   verbose=False)['rows'][0]
    assert not row['ok'] and row['stop_reason'] == expected
    assert len(agent.llm.prompts) == row['steps'] == 2
    assert not (tmp_path / 'config.txt').exists()


def test_approval_policy_failure_blocks_writes(tmp_path):
    def unavailable(*args):
        raise EOFError('no console')
    bus = EventBus()
    ApprovalGate(policy=unavailable).attach(bus)
    agent = build(tmp_path, [write('temp')], bus=bus)
    out = list(agent.run([Message.user('任务')]))
    assert out[-1].extra['stop_reason'] == 'rejected'
    assert not (tmp_path / 'config.txt').exists()


def test_no_persistent_memory_still_passes_tool_results():
    call = FunctionCall('add', '{"a":1,"b":2}')
    llm = Script(Message.assistant(function_call=call), Message.assistant('3'))
    original = [Message.user('计算')]
    list(Agent(llm, tools=['add']).run(original))
    assert [m.role for m in llm.prompts[1]] == ['user', 'assistant', 'function']
    assert ' = 3' in llm.prompts[1][-1].content
    assert original == [Message.user('计算')]


def _http(message):
    return io.BytesIO(json.dumps({'choices': [{'message': message}]}).encode())


@pytest.mark.parametrize('policy', ['ask', 'deny', 'auto'])
def test_real_cli_uses_runtime_status_and_closes_trace(tmp_path, policy):
    trace = tmp_path / 'trace.jsonl'
    response = _http({'tool_calls': [{'function': write('bad').calls[0].to_dict()}]})
    with (patch('dotenv.load_dotenv', return_value=False),
          patch.dict('os.environ', {'DASHSCOPE_API_KEY': 'offline'}),
          patch('urllib.request.urlopen', return_value=response) as network,
          patch('builtins.input', side_effect=EOFError())):
        code = cli.main(['run', 'edit', '--approve', policy, '--workdir', str(tmp_path),
                         '--max-steps', '1', '--rollback-on-abort', '--trace', str(trace)])
    assert code == 2 and network.call_count == 1
    assert not (tmp_path / 'config.txt').exists()
    last = json.loads(trace.read_text(encoding='utf-8').splitlines()[-1])
    assert last['type'] == 'run_end'
    assert last['data']['reason'] == ('max_steps' if policy == 'auto' else 'rejected')
    trace.rename(tmp_path / 'closed.jsonl')


def test_cli_eval_reports_and_exit_status(tmp_path):
    report, result = tmp_path / 'report.md', tmp_path / 'result.json'
    with patch('urllib.request.urlopen', side_effect=AssertionError('offline')):
        assert cli.main(['eval', '--report', str(report), '--json', str(result)]) == 0
    data = json.loads(result.read_text(encoding='utf-8'))
    assert data['mode'] == 'offline' and data['passed'] == data['total'] >= 10
    assert '多工具配对' in report.read_text(encoding='utf-8')
    with patch('miniagent.eval.reliability.run_suite', return_value={
            'mode': 'offline', 'passed': 0, 'total': 1, 'rows': []}):
        assert cli.main(['eval']) == 1


def test_live_eval_path_is_opt_in_and_reports_real_tool_turns(tmp_path):
    cases, result = tmp_path / 'cases.jsonl', tmp_path / 'result.json'
    cases.write_text('{"input":"1+2","expected":3,"scorer":"exact"}', encoding='utf-8')
    resp = [_http({'tool_calls': [{'function': {'name': 'add', 'arguments': '{"a":1,"b":2}'}}]}),
            _http({'content': '3'})]
    with (patch('dotenv.load_dotenv', return_value=False),
          patch.dict('os.environ', {'DASHSCOPE_API_KEY': 'offline'}),
          patch('urllib.request.urlopen', side_effect=resp) as network):
        assert cli.main(['eval', '--live-cases', str(cases), '--json', str(result)]) == 0
    assert network.call_count == 2
    data = json.loads(result.read_text(encoding='utf-8'))
    assert data['mode'] == 'live' and data['rows'][0]['steps'] == 2


def test_cli_local_mcp_approval_and_teardown(tmp_path, capsys):
    pytest.importorskip('mcp')
    config = tmp_path / 'trusted.json'
    config.write_text(json.dumps({'command': '{python}', 'args': ['-B', '-m', 'miniagent.mcp.fake_server'],
                                  'allowed_tools': ['add']}))
    request = {'function': {'name': 'mcp_add', 'arguments': '{"a":37, "b":58}'}}
    with (patch('dotenv.load_dotenv', return_value=False),
          patch.dict('os.environ', {'DASHSCOPE_API_KEY': 'offline'}),
          patch('urllib.request.urlopen', side_effect=[
              _http({'tool_calls': [request]}), _http({'content': 'ok'})]),
          patch('builtins.input', return_value='y') as prompt):
        assert cli.main(['run', 'test', '--mcp-config', str(config)]) == 0
    prompt.assert_called_once()
    assert 'function> 95.0' in capsys.readouterr().out

