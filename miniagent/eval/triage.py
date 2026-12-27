"""P12.5 · 评测归因（triage）—— 把 detailed_results 变成「下一步改哪里」。

════════════════════════════════════════════════════════════════════
【一句话】
    跑评测 → 把失败按"责任环节"分堆 → 排优先级 → 存回归子集 → 改完只跑子集。

    accuracy 只知道"行不行"，failures 只知道"哪种错多"，
    只有 detailed_results 能告诉你"该改代码还是改 prompt"。
    本文件就是干这件事的一个固定流程。

════════════════════════════════════════════════════════════════════
【四种归因桶】（决定你该动哪里）

    ┌──────────────┬───────────────────────────────────────────────┐
    │ BUG（改代码） │ invalid_json、wrong_arg 的类型错（'10' vs 10） │
    │              │ → 适配层/schema 转换有 bug，与模型能力无关      │
    ├──────────────┼───────────────────────────────────────────────┤
    │ PROMPT       │ wrong_name、wrong_arg 的值错、缺参/多参          │
    │              │ → system prompt / 参数 description 没写清      │
    ├──────────────┼───────────────────────────────────────────────┤
    │ NO_PROMPT    │ no_call、unexpected_call                        │
    │              │ → 靠提示词拦不住，得动 tool_choice / 工具筛选     │
    ├──────────────┼───────────────────────────────────────────────┤
    │ DATA         │ bad_ground_truth、too_few_calls / extra_call     │
    │              │ → 题目或数据本身的问题，别硬改                    │
    └──────────────┴───────────────────────────────────────────────┘

    铁律：先把 BUG 桶清零，再去调 PROMPT。
    否则你会把"代码 bug"当成"模型笨"，调半天 prompt 也调不上去。

    ★ 还有一个只有本文件能看到的信号：**自研判分比官方宽松**。
      bfcl.py 的 values_equal 在最后有一句 `str(a) == str(b)` 兜底，
      所以 `base="10"`（字符串）对 `base=[10]`（数字）**会被判过**；
      但官方 ast_checker 会判错。于是自研分虚高、官方分掉下来。
      本文件会把这类"判过了但类型不对"的题单独列成「宽松判分风险」。

════════════════════════════════════════════════════════════════════
【用法】

    # ① 全量跑 + 自动归因（会存一份回归子集）
    .venv\\Scripts\\python.exe -X utf8 -m miniagent.eval.triage --category multiple --limit 50

    # ② 改完一处后，只复测上次失败的题，写入独立 replay_* 子目录
    .venv\\Scripts\\python.exe -X utf8 -m miniagent.eval.triage --category multiple --replay

    # ③ 只分析已经跑过的结果（不调模型、不花钱）
    .venv\\Scripts\\python.exe -X utf8 -m miniagent.eval.triage --analyze evaluation_reports/triage_rows_multiple.json

    # 换 Agent 类型 / 换提示词
    ... --agent mem --system-message "先想清楚再决定要不要调用工具"

输出：
    evaluation_reports/triage_rows_<category>.json      全部逐题记录（可 --analyze）
    evaluation_reports/triage_regression_<category>.jsonl  失败子集（可 --replay）
"""
from __future__ import annotations

import argparse
import json
import sys
from uuid import uuid4
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any, Dict, List, Optional

from miniagent.eval.bfcl_tool import BFCLEvaluationTool
from miniagent.core.message import FunctionCall

OUT_DIR = Path('evaluation_reports')

#: reason 前缀 → (归因桶, 该动哪里)
RULES: Dict[str, tuple[str, str]] = {
    'invalid_json':   ('BUG', '工具参数不是合法 JSON → 查 llm.py:_from_openai_message / tool.py:parse_params'),
    'wrong_name':     ('PROMPT', '选错工具 → system prompt 写清"什么情况用哪个"，或拉开工具 description 的区分度'),
    'missing_arg':    ('PROMPT', '漏必填参数 → 参数 description / required 说明'),
    'extra_arg':      ('PROMPT', '多传参数 → prompt 明确"只传 schema 里有的参数"'),
    'no_call':        ('NO_PROMPT', '该调不调 → 改 tool_choice 策略或主循环终止条件，提示词基本无效'),
    'unexpected_call': ('NO_PROMPT', '不该调却调 → 同上，靠"先判断要不要给工具"的架构，而非 prompt'),
    'too_few_calls':  ('DATA', '调用条数少于标准答案 → 先确认 parallel 链路（Message.function_calls）是否通'),
    'extra_call':     ('DATA', '调用条数多于标准答案 → 先确认 Agent 是不是重复执行了同一个调用'),
    'bad_ground_truth': ('DATA', '数据本身有问题（不是你代码/提示词的错）'),
}

BUCKET_ORDER = [
    ('BUG', '改代码（确定性 bug，改完必涨）'),
    ('PROMPT', '改提示词（模型理解对了，表达没对齐）'),
    ('NO_PROMPT', '改架构（提示词拦不住，别浪费时间）'),
    ('DATA', '查数据（可能是题目本身的问题）'),
]


# ============================================================================
#  序列化：detailed_results 里 calls 是 FunctionCall 对象，落盘要转
# ============================================================================

def rows_to_json(rows: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    out = []
    for d in rows:
        out.append({
            'index': d['index'],
            'id': d['id'],
            'question': d['question'],
            'ok': d['ok'],
            'reason': d['reason'],
            'latency': d['latency'],
            'calls': [{'name': c.name, 'arguments': c.arguments} for c in d['calls']],
            'args': d['args'],
            'expected': d['expected'],
        })
    return out


def rows_from_json(data: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    out = []
    for d in data:
        row = dict(d)
        row['calls'] = [FunctionCall(name=c['name'], arguments=c['arguments'])
                        for c in d.get('calls') or []]
        out.append(row)
    return out


# ============================================================================
#  归因
# ============================================================================

def _allowed_values(row: Dict[str, Any], param: str) -> Optional[List[Any]]:
    """从 ground_truth 里取某个参数的可接受值列表。"""
    for gt in row.get('expected') or []:
        for _name, params in gt.items():
            if isinstance(params, dict) and param in params:
                allowed = params[param]
                return allowed if isinstance(allowed, list) else [allowed]
    return None


def _predicted_value(row: Dict[str, Any], param: str) -> Any:
    for args in row.get('args') or []:
        if isinstance(args, dict) and param in args:
            return args[param]
    return None


def classify(row: Dict[str, Any]) -> tuple[str, str]:
    """返回 (细分类型, 归因桶)。细分类型比 reason 更细：wrong_arg 拆成 type / value。"""
    reason = row.get('reason') or ''
    kind = reason.split(':')[0]

    if kind == 'wrong_arg':
        param = reason.split(':', 1)[1] if ':' in reason else ''
        allowed = _allowed_values(row, param)
        pred = _predicted_value(row, param)
        if allowed is not None:
            allowed_types = {type(v) for v in allowed if v != ''}
            if allowed_types and type(pred) not in allowed_types:
                return f'wrong_arg:type({param})', 'BUG'
        return f'wrong_arg:value({param})', 'PROMPT'

    bucket, _advice = RULES.get(kind, ('PROMPT', ''))
    return kind, bucket


def _type_mismatches(row: Dict[str, Any]) -> List[tuple[str, Any, List[Any]]]:
    """找"类型不一致"的参数：(参数名, 预测值, 可接受值列表)。

    用于两处：
      ① 失败行 → wrong_arg 拆成 type / value
      ② 通过行 → 找出"自研判过、官方会判错"的宽松判分风险
    """
    out: List[tuple[str, Any, List[Any]]] = []
    calls = row.get('calls') or []
    args = row.get('args') or []
    expected = row.get('expected') or []
    for i, gt in enumerate(expected):
        if i >= len(calls):
            break
        name, params = next(iter(gt.items()))
        if calls[i].name != name or not isinstance(params, dict):
            continue
        got = args[i] if i < len(args) and isinstance(args[i], dict) else {}
        for param, allowed in params.items():
            if param not in got:
                continue
            allowed_list = allowed if isinstance(allowed, list) else [allowed]
            allowed_types = {type(v) for v in allowed_list if v != ''}
            if allowed_types and type(got[param]) not in allowed_types:
                out.append((param, got[param], allowed_list))
    return out


def loose_pass_risks(rows: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """自研判分通过了、但参数类型和标准答案不一致的题。

    这些题在 bfcl.py 的 values_equal 里靠 `str(a) == str(b)` 兜底通过，
    官方 ast_checker 却会判错 → 自研分虚高的来源。
    """
    risks = []
    for d in rows:
        if not d['ok']:
            continue
        mismatches = _type_mismatches(d)
        if mismatches:
            risks.append({'id': d['id'], 'question': d['question'],
                          'mismatches': mismatches})
    return risks


def analyze(rows: List[Dict[str, Any]], category: str, top: int = 2) -> Dict[str, Any]:
    failed = [d for d in rows if not d['ok']]
    total = len(rows)
    passed = total - len(failed)

    print('=' * 72)
    print(f'归因报告  category={category}  {passed}/{total} 通过  准确率 '
          f'{(passed / total):.1%}' if total else '没有数据')
    print('=' * 72)

    risks: List[Dict[str, Any]] = []
    buckets_raw: Dict[str, Counter] = defaultdict(Counter)

    if not failed:
        print('\n✅ 没有失败样本。想找病灶：加大 --limit，或换更难的类别（multiple / irrelevance）。')
    else:
        for d in failed:
            sub, bucket = classify(d)
            buckets_raw[bucket][sub] += 1

        for bucket, title in BUCKET_ORDER:
            counter = buckets_raw.get(bucket)
            if not counter:
                continue
            n = sum(counter.values())
            print(f'\n【{bucket}】{title}  —— {n} 条')
            for sub, cnt in counter.most_common():
                advice = RULES.get(sub.split(':')[0], ('', ''))[1]
                print(f'   {sub:28} {cnt:3} 条   {advice}')
                # 每类给几条样本，方便肉眼看
                samples = [d for d in failed if classify(d)[0] == sub][:top]
                for d in samples:
                    print(f'      · {d["id"]}: {str(d["question"])[:70]}')
                    print(f'        期望 {_brief_expected(d)}')
                    print(f'        实际 {_brief_calls(d)}')

    # ---- 宽松判分风险：自研过、官方可能判错 ----
    risks = loose_pass_risks(rows)
    if risks:
        print(f'\n【宽松判分风险】{len(risks)} 条：自研判过了，但参数类型和标准答案不一致')
        print('   来源：bfcl.py 的 values_equal 有 `str(a) == str(b)` 兜底')
        print('   后果：自研分虚高，官方 ast_checker 会判错')
        for item in risks[:top]:
            shown = []
            for param, value, allowed in item['mismatches'][:2]:
                want = [type(x).__name__ for x in allowed if x != '']
                shown.append(f'{param}={value!r}(期望 {want})')
            print(f'      · {item["id"]}: ' + ', '.join(shown))
        print('   处理：在 export / to_tool_schema 处做类型强制（str→int 等），')
        print('        或在 prompt 里明确“数值参数传 JSON number，不要加引号”')

    # ---- 下一步建议：按桶顺序给出唯一动作 ----
    print('\n' + '-' * 72)
    print('下一步（按顺序，一次只做一件）')
    print('-' * 72)
    if buckets_raw.get('BUG'):
        print('1. 【先修代码】BUG 桶非空。这些失败和模型无关，改完直接涨分：')
        print('   python -m miniagent.eval.triage --category %s --replay' % category)
    elif buckets_raw.get('PROMPT'):
        print('1. 【改提示词】挑 PROMPT 桶里数量最多的那一类，只改一处，然后 --replay。')
    elif buckets_raw.get('NO_PROMPT'):
        print('1. 【别改 prompt】只剩 no_call / unexpected_call：改 tool_choice 策略或工具筛选。')
    else:
        print('1. 只剩数据问题，确认是否为官方数据错误，别硬改。')

    return {
        'category': category,
        'total': total,
        'passed': passed,
        'buckets': {b: dict(c) for b, c in buckets_raw.items()},
        'buckets_raw': buckets_raw,
        'rows': rows,
        'failed': failed,
        'loose_risks': risks,
    }


def _brief_expected(row: Dict[str, Any]) -> str:
    parts = []
    for gt in row.get('expected') or []:
        for name, params in gt.items():
            shown = {k: v for k, v in list(params.items())[:4]}
            parts.append(f'{name}{json.dumps(shown, ensure_ascii=False)}')
    return ' | '.join(parts)[:110] or '(期望不调用任何工具)'


def _brief_calls(row: Dict[str, Any]) -> str:
    calls = row.get('calls') or []
    args = row.get('args') or []
    parts = []
    for i, c in enumerate(calls[:3]):
        a = args[i] if i < len(args) else {}
        parts.append(f'{c.name}{json.dumps(a, ensure_ascii=False)}')
    return ' | '.join(parts)[:110] or '(没有发起任何调用)'


# ============================================================================
#  回归子集
# ============================================================================

def save_regression(rows: List[Dict[str, Any]], category: str,
                    path: Optional[str | Path] = None) -> Path:
    path = Path(path) if path else OUT_DIR / f'triage_regression_{category}.jsonl'
    path.parent.mkdir(parents=True, exist_ok=True)
    n = 0
    with path.open('w', encoding='utf-8') as f:
        for d in rows:
            if d['ok']:
                continue
            n += 1
            f.write(json.dumps({
                'id': d['id'],
                'reason': d['reason'],
                'bucket': classify(d)[1],
                'kind': classify(d)[0],
                'question': d['question'],
                'expected': d['expected'],
                'predicted': [{'name': c.name, 'arguments': c.arguments}
                              for c in d['calls']],
                'args': d['args'],
            }, ensure_ascii=False) + '\n')
    print(f'\n回归子集已写入：{path}（{n} 条）')
    return path


def load_regression_ids(path: str | Path) -> List[str]:
    ids = []
    for line in Path(path).read_text(encoding='utf-8').splitlines():
        line = line.strip()
        if line:
            ids.append(json.loads(line)['id'])
    return ids


def diff_regression(before: str | Path, after: str | Path) -> None:
    """对比两次回归集的失败原因分布，看改对了没有。"""
    def load(p):
        c = Counter()
        for line in Path(p).read_text(encoding='utf-8').splitlines():
            if line.strip():
                kind = json.loads(line).get('kind')
                c[kind if isinstance(kind, str) and kind else 'unclassified'] += 1
        return c

    b, a = load(before), load(after)
    print('\n' + '=' * 72)
    print(f'回归对比：{Path(before).name} → {Path(after).name}')
    print('=' * 72)
    print(f'{"失败类型":32}{"改前":>6}{"改后":>6}{"变化":>8}')
    for kind in sorted(set(b) | set(a)):
        delta = a[kind] - b[kind]
        flag = '✅' if delta < 0 else ('❌' if delta > 0 else '  ')
        print(f'{kind:32}{b[kind]:>6}{a[kind]:>6}{delta:>+8}  {flag}')
    print(f'{"合计":32}{sum(b.values()):>6}{sum(a.values()):>6}'
          f'{sum(a.values()) - sum(b.values()):>+8}')


# ============================================================================
#  Agent / LLM 构造
# ============================================================================

def build_agent_factory(agent_kind: str, system_message: str,
                        provider: str, model: str):
    from miniagent.llm import LLMClient, build_llm_cfg

    llm = LLMClient(build_llm_cfg(provider=provider, model=model))

    if agent_kind == 'base':
        from miniagent.core.agent import Agent
        cls = Agent
    elif agent_kind == 'mem':
        from miniagent.core.mem_agent import Agent
        cls = Agent
    elif agent_kind == 'hooks':
        from miniagent.core.hooks_agent import Agent
        cls = Agent
    else:
        raise ValueError(f'未知的 --agent：{agent_kind}')

    return lambda: cls(llm=llm, system_message=system_message)


# ============================================================================
#  CLI
# ============================================================================

def main(argv: Optional[List[str]] = None) -> int:
    p = argparse.ArgumentParser(
        prog='python -m miniagent.eval.triage',
        description='跑 BFCL 评测并把失败按"该改哪里"归因')
    p.add_argument('--category', default='multiple',
                   help='类别（默认 multiple，因为这一类最容易出错）')
    p.add_argument('--limit', type=int, default=50, help='样本数（默认 50；0 = 全部）')
    p.add_argument('--replay', nargs='?', const='auto', default=None,
                   metavar='REGRESSION_JSONL',
                   help='只复测上次失败的题（默认读 triage_regression_<category>.jsonl）')
    p.add_argument('--analyze', default=None,
                   metavar='ROWS_JSON',
                   help='只分析已保存的逐题记录（不调模型）')
    p.add_argument('--diff', nargs=2, default=None, metavar=('BEFORE', 'AFTER'),
                   help='对比两份回归集的失败分布')
    p.add_argument('--agent', default='base', choices=('base', 'mem', 'hooks'))
    p.add_argument('--system-message', default='', help='system prompt')
    p.add_argument('--provider', default='dashscope')
    p.add_argument('--model', default='qwen-plus')
    p.add_argument('--no-save', action='store_true', help='不写 rows / regression 文件')
    p.add_argument('-q', '--quiet', action='store_true', help='不打逐题日志')
    args = p.parse_args(argv)

    # ---- 只做 diff ----
    if args.diff:
        diff_regression(*args.diff)
        return 0

    # ---- 只做分析 ----
    if args.analyze:
        data = json.loads(Path(args.analyze).read_text(encoding='utf-8'))
        rows = rows_from_json(data)
        analyze(rows, args.category)
        return 0

    if args.limit < 0:
        p.error("--limit 不能为负数")
    # ---- 决定跑哪些题 ----
    output = OUT_DIR
    case_ids = None
    regression_path = None
    if args.replay is not None:
        regression_path = (OUT_DIR / f'triage_regression_{args.category}.jsonl'
                           if args.replay == 'auto' else Path(args.replay))
        if not regression_path.is_file():
            print(f'找不到回归集：{regression_path}', file=sys.stderr)
            print('先跑一次全量：python -m miniagent.eval.triage '
                  f'--category {args.category} --limit 50', file=sys.stderr)
            return 2
        try:
            case_ids = load_regression_ids(regression_path)
            if any(not isinstance(key, str) or not key.strip() for key in case_ids):
                raise ValueError("回归样本必须有非空字符串 id")
            if len(set(case_ids)) != len(case_ids):
                raise ValueError("回归样本 id 重复")
            if args.limit and len(case_ids) > args.limit:
                raise ValueError("回归集超过 --limit，不能比较不同样本集。确认调用预算后设 --limit 0 跑完整回归集")
        except (ValueError, TypeError, KeyError, OSError) as exc:
            print(f"无法复测：{exc}", file=sys.stderr)
            return 2
        if not case_ids:
            print("回归集为空，未调用模型。")
            return 0
        output = OUT_DIR / f"replay_{uuid4().hex}"
        print(f'复测回归集 {regression_path.name}：{len(case_ids)} 条')

    # ---- 跑评测 ----
    factory = build_agent_factory(args.agent, args.system_message,
                                  args.provider, args.model)
    # 复测的 BFCL 报告、官方格式导出、逐题记录、失败子集都与基线分开。
    tool = BFCLEvaluationTool(project_root=output) if regression_path else BFCLEvaluationTool()
    results = tool.run(agent_factory=factory,
                       category=args.category,
                       max_samples=0 if args.limit == 0 else args.limit,
                       case_ids=case_ids,
                       run_official_eval=False,      # 归因只看自研分
                       verbose=not args.quiet)

    rows = results.get('detailed_results') or []
    if not rows:
        print('没跑出任何样本，检查数据/参数。', file=sys.stderr)
        return 1

    if case_ids is not None and Counter(row["id"] for row in rows) != Counter(case_ids):
        print("实际返回的题号与回归集不一致，停止对比。", file=sys.stderr)
        return 1

    # ---- 落盘 ----
    if not args.no_save:
        output.mkdir(parents=True, exist_ok=True)
        rows_path = output / f'triage_rows_{args.category}.json'
        rows_path.write_text(json.dumps(rows_to_json(rows), ensure_ascii=False, indent=1),
                             encoding='utf-8')
        print(f'逐题记录：{rows_path}')

    # ---- 归因 ----
    analyze(rows, args.category)

    if not args.no_save:
        # 全部通过时也要写出零行文件，防止下一次误用旧失败记录。
        new_path = save_regression(rows, args.category,
                                   output / f'triage_regression_{args.category}.jsonl')
        if args.replay and regression_path and regression_path.is_file():
            diff_regression(regression_path, new_path)

    return 0


if __name__ == '__main__':
    sys.exit(main())
