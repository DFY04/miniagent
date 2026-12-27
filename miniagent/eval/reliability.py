"""用脚本模型注入可重复的故障，实际执行工具、恢复文件并检查终止状态。"""
from __future__ import annotations

import io
import json
import sys
from contextlib import redirect_stdout
from pathlib import Path
from tempfile import TemporaryDirectory

from miniagent.checkpoint import Checkpoint
from miniagent.core.context import history_tokens
from miniagent.core.hooks import EventBus, EventType
from miniagent.core.mem_agent import Agent
from miniagent.core.message import FunctionCall, Message
from miniagent.eval.harness import run_eval
from miniagent.memory.short_term import ShortTermMemory
from miniagent.runtime.approval import ApprovalGate
from miniagent.runtime.retry import LoopDetector
from miniagent.tools import demo_tools, file_tools  # noqa: F401
from miniagent.tools.sandbox import PythonSandbox


class _Script:
    def __init__(self, *replies):
        self.replies = iter(replies)

    def chat(self, messages, tools=None):
        return next(self.replies)


def _ask(*calls):
    return Message.assistant(function_calls=list(calls))


def _call(name, **args):
    return FunctionCall(name, json.dumps(args, ensure_ascii=False))


def _files(root, *, new=False, deny=False):
    path = root / 'config.txt'
    if not new:
        path.write_text('V0', encoding='utf-8')
    mem = ShortTermMemory(1024)
    ckpt = Checkpoint(root, mem.message)
    bus = EventBus()
    reasons = []
    bus.subscribe(EventType.RUN_END, lambda reason: reasons.append(reason))
    ApprovalGate(policy=lambda *_: not deny).attach(bus)
    first = _call('write_file', path=path.name, content='V1')
    second = _call('write_file', path=path.name, content='V2')
    # 一条回复覆盖同一路径两次，下一轮再请求写入直至触发重复调用上限。
    agent = Agent(llm=_Script(_ask(first, second), _ask(second), _ask(second)),
                  mem=mem, bus=bus, ckpt=ckpt, rollback_on_abort=True,
                  loop_detector=LoopDetector(3), tools=[{'name': 'write_file', 'root': str(root)}])
    seen = []
    for message in agent.run([Message.user('更新本地配置')]):
        if message.role == 'function':
            seen.append(path.read_text(encoding='utf-8'))
    end = path.read_text(encoding='utf-8') if path.exists() else '不存在'
    expected = 'rejected' if deny else 'loop'
    ok = (seen == ([] if deny else ['V1', 'V2', 'V2'])
          and end == ('不存在' if new else 'V0')
          and [m.role for m in mem.message] == ['user']
          and reasons == [expected] and message.extra.get('stop_reason') == expected
          and message.extra.get('rolled_back_to') == 0)
    return ok, (f"写入 {' → '.join(seen) or '0 次'}，结束 {','.join(reasons)}，"
                f"最终文件 {end}，历史剩 {len(mem.message)} 条")


def _guard(alternate=False):
    a = _call('add', a=1, b=2)
    b = _call('add', a=2, b=3)
    calls = [a, b] * 3 if alternate else [a, FunctionCall('add', '{"b":2, "a":1}'), a]
    agent = Agent(llm=_Script(*(_ask(c) for c in calls)), tools=['add'],
                  loop_detector=LoopDetector(3, max_period=2))
    out = list(agent.run([Message.user('计算')]))
    count = sum(m.role == 'function' for m in out)
    reason = out[-1].extra.get('stop_reason')
    return reason == 'loop' and count == len(calls) - 1, f'{len(calls)} 次请求，执行 {count} 次，{reason}'


def _batch():
    batch = _ask(_call('add', a=1, b=2), _call('add', a=2, b=3))
    out = list(Agent(_Script(batch), tools=['add'], max_tool_calls=1).run([Message.user('计算')]))
    count = sum(m.role == 'function' for m in out)
    reason = out[-1].extra.get('stop_reason')
    return reason == 'tool_budget' and not count, f'预算 1 次，整批请求 2 次，实际执行 {count} 次，{reason}'


def _false_pass():
    def factory():
        return Agent(_Script(*[_ask(_call('now')) for _ in range(3)]),
                     tools=['now'], max_steps=3)
    row = run_eval(factory, [{'input': '有几个城市？', 'expected': 3, 'scorer': 'numeric'}],
                   verbose=False)['rows'][0]
    return (not row['ok'] and row['kind'] == 'max_steps',
            f"期望 3，收到「{row['answer']}」，判分 {row['kind']}")


def _context():
    mem = ShortTermMemory(128)
    answer = '表头' + '样例数据' * 2500 + '合计'
    short = '北京 1050 万元'
    for m in [Message.user('查两个城市'), _ask(_call('query', city='上海'), _call('query', city='北京')),
              Message.function('query', answer), Message.function('query', short)]:
        mem.add(m)
    view = mem.build()
    before, after = history_tokens(mem.message), history_tokens(view)
    ok = (after <= 128 and len(view) == 4 and len(view[1].calls) == 2 and
          view[2].content.startswith('表头') and view[2].content.endswith('合计')
          and view[3].content == short and mem.message[2].content == answer)
    return ok, f'本地估算 {before} → {after} tokens，保留 {sum(m.role == "function" for m in view)} 个结果'


def _sandbox(code, status, expect=''):
    result = json.loads(PythonSandbox().call({'code': code, 'timeout': 2}))
    return (result['status'] == status and expect in result.get('stdout', ''),
            f"预期 {status}，实际 {result['status']}，{(result.get('stdout') or result.get('reason') or '').strip()[:48]}")


def _mcp():
    from miniagent.mcp import MCPClient
    with MCPClient.stdio(sys.executable, ['-B', '-m', 'miniagent.mcp.fake_server'],
                         cwd=str(Path(__file__).resolve().parents[2]), prefix='local_',
                         allowed_tools=['add', 'boom']) as client:
        agent = Agent(_Script(_ask(_call('local_add', a=37, b=58), _call('local_boom')),
                              Message.assistant('完成')), tools=client.tools)
        out = [m.content for m in agent.run([Message.user('验证 MCP')]) if m.role == 'function']
        allowed = sorted(client.tool_names()) == ['local_add', 'local_boom']
    ok = allowed and len(out) == 2 and float(out[0]) == 95 and out[1].startswith('[MCP 错误]')
    return ok, f'实连本地 stdio，白名单 {allowed}，求和 {out[0]}，错误已标记 {out[1].startswith("[MCP 错误]")}'


def run_suite(*, include_mcp=False):
    checks = [
        ('重复调用与 JSON 键顺序', _guard),
        ('交替循环 ABABAB', lambda: _guard(True)),
        ('整批工具配额', _batch),
        ('重复写入后恢复原文件', _file_case),
        ('回滚新建文件', lambda: _file_case(new=True)),
        ('拒绝写入', lambda: _file_case(deny=True)),
        ('阻止中止文案误计分', _false_pass),
        ('长结果压缩与多工具配对', _context),
        ('沙箱正常计算', lambda: _sandbox('print(sum(range(11)))', 'ok', '55')),
        ('沙箱执行前拒绝', lambda: _sandbox('import os', 'rejected')),
    ]
    if include_mcp:
        checks.append(('MCP 工具与错误回传', _mcp))
    rows = []
    for name, check in checks:
        try:
            with redirect_stdout(io.StringIO()):
                ok, detail = check()
        except Exception as exc:
            ok, detail = False, f'{type(exc).__name__}: {exc}'
        rows.append(dict(name=name, ok=bool(ok), detail=detail))
    return dict(mode='offline', total=len(rows), passed=sum(r['ok'] for r in rows), rows=rows)


def _file_case(**kwargs):
    with TemporaryDirectory(prefix='miniagent-eval-') as folder:
        return _files(Path(folder), **kwargs)


def render_report(result):
    lines = ['# MiniAgent 开发者可靠性评测', '',
             f"**{result['passed']} / {result['total']} 个场景通过**", '',
             '本次使用脚本模型模拟工具请求，实际执行本地工具、文件读写和恢复。'
             '当预期行为为拦截时，只有正确中止且副作用符合预期，场景才通过。'
             '结果仅说明这些固定场景的运行时行为。', '',
             '| 场景 | 验收 | 观测结果 |', '|---|---|---|']
    for row in result['rows']:
        detail = row['detail'].replace('|', r'\|').replace('\n', ' ')
        lines.append(f"| {row['name']} | {'通过' if row['ok'] else '未通过'} | {detail} |")
    return '\n'.join(lines) + '\n'

