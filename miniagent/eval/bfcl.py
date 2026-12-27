"""BFCL v4 适配器 —— 用 Berkeley Function-Calling Leaderboard 的数据测 MiniAgent。

════════════════════════════════════════════════════════════════════
【支持哪些类别】

    simple_python      单函数调用（400 条）
    simple_java        单函数调用，Java 风格（100 条）
    simple_javascript  单函数调用，JS 风格（100 条）
    multiple           给 2~4 个函数，选一个调用（200 条）
    irrelevance        不该调用任何函数（240 条）
    parallel          一条 assistant 消息里并行调 2~8 个函数（200 条）★
    parallel_multiple 并行 + 多函数组合（200 条）★

    ★ parallel 依赖「一条消息多个 function_call」，对应 Message.function_calls
      和 Agent 的并行执行；单调用路径完全不变（Message.function_call 仍然可用）。

════════════════════════════════════════════════════════════════════
【完整流程（对照 HelloAgents 的 BFCLEvaluationTool）】

    ① 读数据（load_cases）
    ② 转 tool schema（to_tool_schema / SchemaTool）
    ③ 用 MiniAgent 跑（run_case：Agent + LLMClient，抓 function_call）
    ④ 判分（check_case：函数名 + 参数值 + 可选参数 + 多余参数）
    ⑤ 导出官方格式（export_official：result/<model>/BFCL_v4_<cat>_result.json 的内容）
    ⑥ 可选：调用 `bfcl` 官方命令（--run-official）
    ⑦ 出报告（write_report）

════════════════════════════════════════════════════════════════════
【数据格式提醒】

    · 文件后缀是 .json，内容其实是 JSONL（一行一条）。
    · possible_answer 里每个参数是「可接受值列表」，如 {"base": [10]}；
      "" 表示"这个可选参数不传也算对"。
    · 参数类型是 Python 风格（dict/float/tuple/any），转成 JSON Schema
      （object/number/array），"any" 直接去掉 type。
    · irrelevance 没有 possible_answer：期望"一个函数都不调"。

════════════════════════════════════════════════════════════════════
【判分是简化版，不是官方分数】

    官方 checker 还处理类型转换器、日期特例、并行调用等。本文件覆盖：
      函数名完全一致；参数命中可接受值（字符串按官方 standardize_string
      去空格和 ,./-_*^、转小写；嵌套 dict/list 递归；数值容差）；
      可选参数用 "" 语义；多传参数判错。
    用途是"同一套数据、同一套判法，改 prompt/工具描述后看涨跌"。
"""
from __future__ import annotations

import argparse
import json
import re
import shutil
import sys
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

from miniagent.core.message import FunctionCall, Message
from miniagent.core.tool import BaseTool

HERE = Path(__file__).resolve().parent
DATA_DIR = HERE.parent / 'datasets' / 'bfcl'
DEFAULT_REPORT = HERE / 'bfcl_report.md'

#: 类别 -> (测试数据文件名, 答案文件名；None = 没有标准答案，期望"不调用")
CATEGORY_FILES: Dict[str, Tuple[str, Optional[str]]] = {
    'simple_python': ('BFCL_v4_simple_python.json',
                      'BFCL_v4_simple_python_possible_answer.json'),
    'simple_java': ('BFCL_v4_simple_java.json',
                    'BFCL_v4_simple_java_possible_answer.json'),
    'simple_javascript': ('BFCL_v4_simple_javascript.json',
                          'BFCL_v4_simple_javascript_possible_answer.json'),
    'multiple': ('BFCL_v4_multiple.json',
                 'BFCL_v4_multiple_possible_answer.json'),
    'irrelevance': ('BFCL_v4_irrelevance.json', None),
    # ★ 并行调用：一条 assistant 消息里请求多个函数（Message.function_calls）
    'parallel': ('BFCL_v4_parallel.json',
                 'BFCL_v4_parallel_possible_answer.json'),
    'parallel_multiple': ('BFCL_v4_parallel_multiple.json',
                          'BFCL_v4_parallel_multiple_possible_answer.json'),
}
SUPPORTED = tuple(CATEGORY_FILES)


# ============================================================================
#  ① 读数据
# ============================================================================

def load_jsonl(path: str | Path) -> List[Dict[str, Any]]:
    """读 JSONL（一行一个 JSON）。空行跳过。"""
    path = Path(path)
    if not path.is_file():
        raise FileNotFoundError(f'文件不存在：{path}')
    rows = []
    for lineno, line in enumerate(path.read_text(encoding='utf-8').splitlines(), 1):
        line = line.strip()
        if not line:
            continue
        try:
            rows.append(json.loads(line))
        except json.JSONDecodeError as exc:
            raise ValueError(f'{path.name} 第 {lineno} 行不是合法 JSON：{exc}') from exc
    return rows


def _messages_of(item: Dict[str, Any]) -> List[Message]:
    """把 question（轮次 → 消息 的两层结构）转成 MiniAgent 的 Message 列表。"""
    messages: List[Message] = []
    for turn in item.get('question') or []:
        for m in turn:
            role = m.get('role', 'user')
            content = m.get('content', '') or ''
            if role == 'user':
                messages.append(Message.user(content))
            elif role == 'system':
                messages.append(Message.system(content))
            else:
                messages.append(Message.assistant(content))
    return messages


def load_cases(category: str = 'simple_python',
               data_path: Optional[str | Path] = None,
               answer_path: Optional[str | Path] = None) -> List[Dict[str, Any]]:
    """按类别加载 BFCL case（测试数据和 possible_answer 按 id 合并）。

    返回的 case：
        {
          'id': 'simple_python_0',
          'messages': [Message.user(...)],
          'functions': [BFCL 原始函数定义, ...],
          'ground_truth': [ {函数名: {参数: [可接受值...]}}, ... ],   # irrelevance 为空
        }
    """
    if category not in CATEGORY_FILES:
        raise ValueError(f'不支持的类别 {category!r}。可选：{list(CATEGORY_FILES)}')

    data_name, answer_name = CATEGORY_FILES[category]
    data_file = Path(data_path) if data_path else DATA_DIR / data_name
    answer_file = Path(answer_path) if answer_path else (
        DATA_DIR / answer_name if answer_name else None)

    answers: Dict[str, Any] = {}
    if answer_file is not None:
        answers = {a['id']: a for a in load_jsonl(answer_file)}

    cases = []
    for item in load_jsonl(data_file):
        cid = item['id']
        raw_gt = answers[cid].get('ground_truth') if cid in answers else None
        cases.append({
            'id': cid,
            'messages': _messages_of(item),
            'functions': item.get('function') or [],
            'ground_truth': raw_gt if raw_gt is not None else [],
        })
    return cases


class BFCLDataset:
    """HelloAgents `BFCLDataset` 的 MiniAgent 兼容包装。

        dataset = BFCLDataset(category="simple_python")
        cases = dataset.load()              # 400 条
        dataset.ground_truth                # 对应的 standard answer 列表

    数据目录默认 miniagent/datasets/bfcl；也可以用 bfcl_data_dir 指到别处。
    """

    def __init__(self,
                 bfcl_data_dir: Optional[str | Path] = None,
                 category: str = 'simple_python'):
        self.data_dir = Path(bfcl_data_dir) if bfcl_data_dir else DATA_DIR
        self.category = category
        self.data: List[Dict[str, Any]] = []
        self.ground_truth: List[Any] = []

    def load(self) -> List[Dict[str, Any]]:
        data_name, answer_name = CATEGORY_FILES[self.category]
        data_path = self.data_dir / data_name
        answer_path = self.data_dir / answer_name if answer_name else None
        self.data = load_cases(self.category, data_path, answer_path)
        self.ground_truth = [c['ground_truth'] for c in self.data]
        return self.data

    @staticmethod
    def get_available_categories() -> List[str]:
        return list(CATEGORY_FILES)


# ============================================================================
#  ② 把 BFCL 的函数定义转成 tool schema
# ============================================================================

_TYPE_MAP = {
    'dict': 'object',
    'float': 'number',
    'tuple': 'array',
    # Java / JS 风格的类型名（BFCL 的 simple_java / simple_javascript 用）
    'String': 'string',
    'Boolean': 'boolean',
    'Array': 'array',
    'ArrayList': 'array',
    'List': 'array',
    'HashMap': 'object',
    'Map': 'object',
    'int': 'integer',
    'long': 'integer',
    'short': 'integer',
    'byte': 'integer',
    'Integer': 'integer',
    'Long': 'integer',
    'double': 'number',
    'Double': 'number',
}


def _norm_type(node: Dict[str, Any]) -> Dict[str, Any]:
    """递归把 BFCL 的非标准类型名改成 JSON Schema 类型名。

    "any" / "Object" 没有对应 JSON Schema 类型，直接删掉 type（只留 description）。
    """
    node = dict(node)
    t = node.get('type')
    mapped = _TYPE_MAP.get(t, t)
    if mapped in (None, '', 'any', 'Object'):
        node.pop('type', None)
    else:
        node['type'] = mapped

    props = node.get('properties')
    if isinstance(props, dict):
        node['properties'] = {k: _norm_type(v) for k, v in props.items()}
    items = node.get('items')
    if isinstance(items, dict):
        node['items'] = _norm_type(items)
    return node


def to_tool_schema(fn: Dict[str, Any]) -> Dict[str, Any]:
    """BFCL 函数定义 → MiniAgent 的 tool schema（name/description/parameters）。"""
    params = fn.get('parameters') or {'type': 'object', 'properties': {}, 'required': []}
    return {
        'name': fn['name'],
        'description': fn.get('description', ''),
        'parameters': _norm_type(params),
    }


class SchemaTool(BaseTool):
    """只有 schema、没有真实实现（BFCL 只判"调得对不对"，不需要真执行）。

    ★ BaseTool 的构造函数会校验 name，所以 name/description/parameters
      必须在 super().__init__ 之前赋值。
    """

    def __init__(self, schema: Dict[str, Any]):
        self.name = schema['name']
        self.description = schema.get('description', '')
        self.parameters = schema.get('parameters') or {
            'type': 'object', 'properties': {}, 'required': []}
        super().__init__(cfg=None)

    def call(self, params, **kwargs) -> str:
        return '（BFCL 评测模式：工具不真正执行，这次调用会被判分器拿去比对）'


def build_tools(functions: Sequence[Dict[str, Any]]) -> List[SchemaTool]:
    return [SchemaTool(to_tool_schema(fn)) for fn in functions]


# ============================================================================
#  ③ 跑一个 case：复用 miniagent 的 Agent 主循环
# ============================================================================

def run_case(llm, case: Dict[str, Any],
             max_steps: Optional[int] = None) -> Tuple[List[FunctionCall], float]:
    """跑一条 BFCL 题，返回 (模型给出的所有 function_call（按顺序）, 耗时秒)。

    ★ 用 Agent 而不是直接 llm.chat：测的是 MiniAgent 这条链路——
      消息格式转换、tool schema 注入、主循环、function_call 解析全在里面。
    ★ max_steps：single 类默认 1（只问一轮），这样"多调一次"会被如实记成
      extra_call；multiple 类也只需要 1 轮（官方 v4 的 multiple 是
      "给多个函数、选一个调"，不是"调多个"）。
    """
    from miniagent.core.agent import Agent

    agent = Agent(llm=llm, tools=build_tools(case['functions']),
                  max_steps=max_steps or 1)
    t0 = time.time()
    produced = list(agent.run(list(case['messages'])))
    elapsed = round(time.time() - t0, 4)

    calls: List[FunctionCall] = []
    for m in produced:
        if m.role == 'assistant':
            calls.extend(m.calls)
    return calls, elapsed


# ============================================================================
#  ④ 判分
# ============================================================================

def _is_number(x: Any) -> bool:
    return isinstance(x, (int, float)) and not isinstance(x, bool)


# BFCL 官方 checker 的字符串归一化：去掉空格和 ",./-_*^"、转小写、
# 单引号转双引号。所以 "3x^2 + 2x - 1" 和 "3x**2 + 2x - 1" 在官方判法里一样。
_STRIP_RE = re.compile(r"[ \,\.\/\-\_\*\^]")


def _standardize_string(s: str) -> str:
    return _STRIP_RE.sub('', s).lower().replace("'", '"')


def values_equal(a: Any, b: Any) -> bool:
    """宽松比较两个参数值：数值容差、字符串按官方规则归一化、容器递归。"""
    if isinstance(a, bool) or isinstance(b, bool):
        return a is b
    if _is_number(a) and _is_number(b):
        return abs(float(a) - float(b)) <= 1e-6 * max(1.0, abs(float(b)))
    if isinstance(a, str) and isinstance(b, str):
        if _standardize_string(a) == _standardize_string(b):
            return True
        try:
            return abs(float(a) - float(b)) <= 1e-6 * max(1.0, abs(float(b)))
        except (TypeError, ValueError):
            return False
    if isinstance(a, list) and isinstance(b, list):
        return len(a) == len(b) and all(values_equal(x, y) for x, y in zip(a, b))
    if isinstance(a, dict) and isinstance(b, dict):
        return (set(a) == set(b)
                and all(values_equal(a[k], b[k]) for k in a))
    return str(a).strip() == str(b).strip()


def _has_empty(allowed: Any) -> bool:
    """可接受值里有没有 ""（= 允许不传这个参数）。"""
    return isinstance(allowed, list) and any(v == '' for v in allowed)


def param_matches(pred: Any, allowed: Any) -> bool:
    """判断一个参数值是否命中「可接受值」。

    ground truth 的形状不统一，必须递归：
        "base": [10]                                  ← 标量备选列表
        "conditions": [{"department": ["Science"]}]    ← dict 结构，叶子才是备选
        "interval": [[1.0, 3.0]]                       ← list 结构
        "function": ["x**2", "lambda x: x**2"]         ← 字符串备选
    """
    if isinstance(allowed, dict):
        if not isinstance(pred, dict):
            return False
        if set(pred) - set(allowed):
            return False
        for k, sub in allowed.items():
            if k in pred:
                if not param_matches(pred[k], sub):
                    return False
            elif not _has_empty(sub):
                return False
        return True

    if isinstance(allowed, list):
        # 先按"备选值列表"试
        if any(values_equal(pred, v) for v in allowed):
            return True
        # 再按"单个结构化值"试：[{"a": ["x"]}] 外面多包了一层
        if len(allowed) == 1 and isinstance(allowed[0], (list, dict)):
            return param_matches(pred, allowed[0])
        # 最后按"元素级结构"试
        if (isinstance(pred, list) and len(pred) == len(allowed)
                and all(isinstance(v, (list, dict)) for v in allowed)):
            return all(param_matches(p, a) for p, a in zip(pred, allowed))
        return False

    return values_equal(pred, allowed)


def parse_arguments(fc: FunctionCall) -> Optional[Dict[str, Any]]:
    """把 function_call.arguments（JSON 字符串）解析成 dict；失败返回 None。"""
    raw = fc.arguments
    if isinstance(raw, dict):
        return raw
    try:
        data = json.loads(raw or '{}')
    except json.JSONDecodeError:
        return None
    return data if isinstance(data, dict) else None


def match_once(pred_name: str, pred_args: Dict[str, Any],
               gt_call: Dict[str, Any]) -> Tuple[bool, str]:
    """和一个 ground truth 调用比对。返回 (是否通过, 失败原因)。"""
    if len(gt_call) != 1:
        return False, 'bad_ground_truth'
    gt_name, gt_params = next(iter(gt_call.items()))
    if pred_name != gt_name:
        return False, 'wrong_name'

    for param, allowed in gt_params.items():
        if param in pred_args:
            if not param_matches(pred_args[param], allowed):
                return False, f'wrong_arg:{param}'
        else:
            if not _has_empty(allowed):
                return False, f'missing_arg:{param}'

    extra = set(pred_args) - set(gt_params)
    if extra:
        return False, 'extra_arg:' + ','.join(sorted(extra))
    return True, 'ok'


def check_case(calls: Sequence[FunctionCall],
               ground_truth: Sequence[Dict[str, Any]]) -> Tuple[bool, str, List[Dict[str, Any]]]:
    """判一条题。返回 (是否通过, 失败原因, 预测参数列表)。

    规则：
        · irrelevance（ground_truth 为空）：不调用任何函数才对；
        · 调用个数必须和 ground_truth 一致（simple/multiple 都是 1）；
        · 逐个比对函数名和参数。
    """
    parsed: List[Dict[str, Any]] = []
    for fc in calls:
        args = parse_arguments(fc)
        parsed.append(args if args is not None else {})

    if any(parse_arguments(fc) is None for fc in calls):
        return False, 'invalid_json', parsed

    if not ground_truth:
        return (len(calls) == 0, 'ok' if not calls else 'unexpected_call', parsed)

    if not calls:
        return False, 'no_call', parsed
    if len(calls) < len(ground_truth):
        return False, 'too_few_calls', parsed
    if len(calls) > len(ground_truth):
        return False, 'extra_call', parsed

    for fc, args, gt in zip(calls, parsed, ground_truth):
        ok, reason = match_once(fc.name, args, gt)
        if not ok:
            return False, reason, parsed
    return True, 'ok', parsed


# ============================================================================
#  ⑤ 导出官方格式
# ============================================================================

def _bfcl_result_item(fc) -> Dict[str, str]:
    """把一个 function_call 转成官方 result 列表里的一项。

    官方 FC 模型的格式是：{函数名: arguments 的 JSON 字符串}，例如：
        {"calculate_triangle_area": "{\"base\": 10, \"height\": 5}"}
    官方 handler.decode_ast 会对 arguments 做 json.loads —— 所以必须是字符串，
    不能是 dict，否则报 "expected string or bytes-like object, got 'dict'"。
    """
    args = parse_arguments(fc)
    return {fc.name: json.dumps(args or {}, ensure_ascii=False)}


def export_official(rows: Sequence[Dict[str, Any]], path: str | Path,
                    category: str) -> Path:
    """把结果写成 BFCL 官方 result 文件的格式（JSONL）。

    每行：{"id": "simple_python_0",
           "result": [{"calculate_triangle_area": "{\\"base\\": 10, \\"height\\": 5}"}]}

    ★ 这是官方 FC 模型的格式：result 是列表，每项是 {函数名: JSON 字符串}。
      官方用 handler.decode_ast 反序列化 arguments，所以值必须是字符串。
    """
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open('w', encoding='utf-8') as f:
        for r in rows:
            result = [_bfcl_result_item(c) for c in r['calls']]
            f.write(json.dumps({'id': r['id'], 'result': result},
                               ensure_ascii=False) + '\n')
    return path


# ============================================================================
#  ⑥ 批量跑 + 报告
# ============================================================================

@dataclass
class BFCLResult:
    category: str = 'simple_python'
    total: int = 0
    passed: int = 0
    accuracy: float = 0.0
    avg_latency: float = 0.0
    failures: Dict[str, int] = field(default_factory=dict)
    rows: List[Dict[str, Any]] = field(default_factory=list)
    started_at: str = ''


def run_bfcl(llm_factory, cases: Sequence[Dict[str, Any]],
             category: str = 'simple_python',
             limit: Optional[int] = None, verbose: bool = True) -> BFCLResult:
    """跑全部（或前 limit 条）case。llm_factory: 零参函数，每题返回一个新的 llm。"""
    from datetime import datetime

    chosen = list(cases)[:limit] if limit else list(cases)
    result = BFCLResult(category=category, total=len(chosen),
                        started_at=datetime.now().strftime('%Y-%m-%d %H:%M:%S'))
    latencies = []

    for i, case in enumerate(chosen, 1):
        llm = llm_factory()
        try:
            calls, elapsed = run_case(llm, case)
        except Exception as exc:                              # noqa: BLE001
            calls, elapsed = [], 0.0
            error = f'{type(exc).__name__}: {exc}'
        else:
            error = ''

        ok, reason, args = check_case(calls, case['ground_truth'])
        ok = ok and not error
        latencies.append(elapsed)
        result.passed += int(ok)
        if not ok:
            key = error or reason
            result.failures[key] = result.failures.get(key, 0) + 1

        result.rows.append({
            'index': i,
            'id': case['id'],
            'question': case['messages'][0].content if case['messages'] else '',
            'expected': case['ground_truth'],
            'calls': calls,
            'args': args,
            'ok': ok,
            'reason': error or reason,
            'latency': elapsed,
        })
        if verbose:
            mark = 'ok  ' if ok else 'FAIL'
            names = [c.name for c in calls]
            print(f'  [{mark}] {i:>3}. {case["id"]:<20} {elapsed:>5.2f}s  '
                  f'pred={names}  reason={error or reason}')

    result.accuracy = round(result.passed / result.total, 4) if result.total else 0.0
    result.avg_latency = round(sum(latencies) / len(latencies), 4) if latencies else 0.0
    return result


def _meaning(key: str) -> str:
    meanings = {
        'no_call': '模型没调工具',
        'unexpected_call': '不该调却调了（irrelevance 专用）',
        'invalid_json': 'function_call 的参数不是合法 JSON',
        'wrong_name': '选错了函数',
        'missing_arg': '漏了必填参数',
        'extra_arg': '多传了 ground truth 没有的参数',
        'too_few_calls': '调用次数少于标准答案',
        'extra_call': '调用次数多于标准答案',
        'wrong_arg': '参数值不在可接受范围',
    }
    base = key.split(':')[0]
    return meanings.get(base, '—')


def write_report(result: BFCLResult, path: str | Path = DEFAULT_REPORT,
                 *, model: str = '', source: str = '') -> Path:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    acc = result.accuracy * 100

    lines = [
        f'# BFCL v4 · {result.category} 评测报告',
        '',
        f'> 生成时间：{result.started_at}　｜　用例 {result.total} 条　｜　模型 `{model}`',
        f'> 数据来源：{source or "BFCL v4 官方仓库"}（{result.category}）',
        '',
        '## 总体指标',
        '',
        '| 指标 | 值 | 说明 |',
        '|---|---|---|',
        f'| **函数调用准确率** | **{acc:.1f}%** ({result.passed}/{result.total}) | 简化判分，规则见 `eval/bfcl.py` |',
        f'| 平均延迟 | {result.avg_latency}s | 单题一次 Agent.run |',
        '',
        '## 失败分类',
        '',
    ]
    if result.failures:
        lines += ['| 类型 | 条数 | 含义 |', '|---|---|---|']
        for kind, cnt in sorted(result.failures.items(), key=lambda kv: -kv[1]):
            lines.append(f'| `{kind}` | {cnt} | {_meaning(kind)} |')
    else:
        lines.append('全部通过。')

    failed = [r for r in result.rows if not r['ok']]
    if failed:
        lines += ['', '## 失败明细', '']
        for r in failed:
            pred = [{c.name: a} for c, a in zip(r['calls'], r['args'])] or '（没有调用工具）'
            lines += [
                f"### #{r['index']}　{r['id']}",
                '',
                f"- 问题：{r['question']}",
                f"- 期望：`{json.dumps(r['expected'], ensure_ascii=False)}`",
                f"- 预测：`{json.dumps(pred, ensure_ascii=False)}`",
                f"- 原因：`{r['reason']}`　耗时：{r['latency']}s",
                '',
            ]

    lines += ['', '## 全部用例', '',
              '| # | id | 问题 | 期望函数 | 预测函数 | 结果 | 原因 | 耗时 |',
              '|---|---|---|---|---|---|---|---|']
    for r in result.rows:
        exp = next(iter(r['expected'][0]), '?') if r['expected'] else '（不调用）'
        pred = ','.join(c.name for c in r['calls']) or '—'
        q = r['question'][:24].replace('|', '/').replace('\n', ' ')
        lines.append(f'| {r["index"]} | {r["id"]} | {q} | `{exp}` | `{pred}` | '
                     f'{"✅" if r["ok"] else "❌"} | {r["reason"]} | {r["latency"]}s |')

    lines += [
        '',
        '---',
        '',
        '## 局限（必须知道）',
        '',
        '- 简化判分：官方 checker 还处理类型转换器、日期特例、并行调用等。',
        '- 只测「选函数 + 填参数」，不测工具执行结果；single 类只问一轮。',
        '- parallel 依赖模型在一条回复里给全所有调用；如果模型分多轮给，会判 too_few_calls。',
        '- 每题只跑一次（LLM 有随机性），严肃评测应跑 3 次取均值。',
    ]
    path.write_text('\n'.join(lines), encoding='utf-8')
    return path


# ============================================================================
#  ⑦ 离线自检 + 假 LLM（验证管线，不烧 API）
# ============================================================================

def _gt_calls(case: Dict[str, Any]) -> List[FunctionCall]:
    """用 ground truth 构造"完美答案"的 FunctionCall 列表。"""
    calls = []
    for gt in case['ground_truth']:
        name, params = next(iter(gt.items()))
        args = {}
        for p, allowed in params.items():
            for v in allowed:
                if v != '':
                    args[p] = v
                    break
        calls.append(FunctionCall(name=name,
                                  arguments=json.dumps(args, ensure_ascii=False)))
    return calls


def selftest() -> None:
    """用 ground truth 自己构造"完美预测"，验证判分器；再验证几种错误。"""
    total = 0
    for category in ('simple_python', 'simple_java', 'simple_javascript',
                     'multiple', 'irrelevance', 'parallel', 'parallel_multiple'):
        cases = load_cases(category)
        for case in cases[:10]:
            calls = _gt_calls(case)
            passed, reason, _ = check_case(calls, case['ground_truth'])
            assert passed, f'{category}/{case["id"]} 应该通过，实际 {reason}'
            total += 1
    print(f'✅ selftest：{total} 条 ground truth 自匹配通过（7 个类别）')

    simple = load_cases('simple_python')
    bad_name = FunctionCall(name='__not_a_function__', arguments='{}')
    assert check_case([bad_name], simple[0]['ground_truth'])[1] == 'wrong_name'
    bad_json = FunctionCall(name='calculate_triangle_area', arguments='{oops')
    assert check_case([bad_json], simple[0]['ground_truth'])[1] == 'invalid_json'
    assert check_case([], simple[0]['ground_truth'])[1] == 'no_call'

    irr = load_cases('irrelevance')
    assert check_case([], irr[0]['ground_truth'])[0] is True
    fake_call = FunctionCall(name='now', arguments='{}')
    assert check_case([fake_call], irr[0]['ground_truth'])[1] == 'unexpected_call'
    print('✅ selftest：wrong_name / invalid_json / no_call / unexpected_call 都能识别')


class FakeLLM:
    """假的 chat 模型：按顺序吐出给定的 function_call，吐完返回普通文本。

    用来在**不联网**的情况下跑通整条链路（Agent → 判分 → 导出 → 报告）。
    """

    def __init__(self, calls: Optional[Sequence[FunctionCall]] = None):
        self.calls = list(calls or [])

    def chat(self, messages, tools=None):
        # ★ 并行：把全部 function_call 放进【同一条】assistant 消息，
        #   这样 Agent 会在一步里执行多个工具（和 BFCL parallel 一致）。
        if self.calls:
            calls, self.calls = self.calls, []
            return Message.assistant(function_calls=calls)
        return Message.assistant('done')


def run_fake(category: str, limit: int) -> BFCLResult:
    """假 LLM 模式：前 3/4 答对，剩下故意给错函数，用来验证失败分类。"""
    cases = load_cases(category)[:limit]
    result = BFCLResult(category=category, total=len(cases))
    lat = []
    for i, case in enumerate(cases, 1):
        calls = _gt_calls(case)
        if i % 4 == 3:
            calls = [FunctionCall(name='__wrong__', arguments='{}')]
        fc_calls, elapsed = run_case(FakeLLM(calls), case)
        ok, reason, args = check_case(fc_calls, case['ground_truth'])
        result.passed += int(ok)
        if not ok:
            result.failures[reason] = result.failures.get(reason, 0) + 1
        result.rows.append({
            'index': i, 'id': case['id'],
            'question': case['messages'][0].content,
            'expected': case['ground_truth'],
            'calls': fc_calls, 'args': args,
            'ok': ok, 'reason': reason, 'latency': elapsed,
        })
        lat.append(elapsed)
    result.accuracy = round(result.passed / result.total, 4)
    result.avg_latency = round(sum(lat) / len(lat), 4)
    return result


# ============================================================================
#  ⑧ CLI
# ============================================================================

def main(argv=None) -> int:
    p = argparse.ArgumentParser(description='BFCL v4 × MiniAgent 评测')
    p.add_argument('--category', default='simple_python', choices=SUPPORTED,
                   help='评测类别（默认 simple_python）')
    p.add_argument('--data', default=None, help='自定义测试数据 JSONL（可选）')
    p.add_argument('--answer', default=None, help='自定义 possible_answer JSONL（可选）')
    p.add_argument('--limit', type=int, default=None, help='只跑前 N 条')
    p.add_argument('--model', default='qwen-plus', help='模型名（默认 qwen-plus，便宜）')
    p.add_argument('--provider', default='dashscope', choices=('dashscope', 'deepseek'),
                   help='LLM 供应商（默认 dashscope）')
    p.add_argument('--report', default=None, help='报告输出路径（默认 eval/bfcl_report.md）')
    p.add_argument('--export-official', default=None,
                   help='把结果导出成 BFCL 官方格式（JSONL）到指定路径')
    p.add_argument('--run-official', action='store_true',
                   help='导出后尝试调用 `bfcl evaluate`（需要先 pip install bfcl-eval）')
    p.add_argument('--official-model', default=None,
                   help='官方评估时用的模型目录名（默认同 --model）')
    p.add_argument('--fake', action='store_true', help='用假 LLM 跑（不联网、不花钱）')
    p.add_argument('--selftest', action='store_true', help='只跑判分器自检')
    args = p.parse_args(argv)

    if args.selftest:
        selftest()
        return 0

    cases = load_cases(args.category, args.data, args.answer)
    print(f'读入 {len(cases)} 条 BFCL case（category={args.category}）')

    if args.fake:
        result = run_fake(args.category, args.limit or 20)
        model = 'FakeLLM（离线自检）'
    else:
        from dotenv import load_dotenv
        load_dotenv()
        from miniagent.llm import LLMClient, build_llm_cfg

        client = LLMClient(build_llm_cfg(model=args.model, provider=args.provider))
        result = run_bfcl(lambda: client, cases, category=args.category,
                          limit=args.limit)
        model = args.model

    report_path = write_report(
        result,
        args.report or (HERE / f'bfcl_report_{args.category}.md' if args.category != 'simple_python'
                        else DEFAULT_REPORT),
        model=model,
    )

    print(f'\n准确率 {result.accuracy * 100:.1f}% ({result.passed}/{result.total})'
          f'　平均延迟 {result.avg_latency}s')
    print(f'失败分类：{result.failures or "无"}')
    print(f'报告已写入：{report_path}')

    # ---- 导出官方格式 ----
    if args.export_official:
        out = export_official(result.rows, args.export_official, args.category)
        print(f'官方格式已导出：{out}')

    # ---- 调官方评估（可选） ----
    if args.run_official:
        official = args.official_model or args.model
        exe = shutil.which('bfcl')
        if not exe:
            print('\n未找到 `bfcl` 命令。安装方式（可选）：')
            print('  pip install bfcl-eval')
            print('  bfcl evaluate --model <名字> --test-category '
                  f'{args.category} --partial-eval')
        else:
            import subprocess
            cmd = [exe, 'evaluate', '--model', official,
                   '--test-category', args.category, '--partial-eval']
            print(f'\n运行官方评估：{" ".join(cmd)}')
            proc = subprocess.run(cmd, cwd=str(Path.cwd()),
                                  capture_output=True, text=True, encoding='utf-8')
            print(proc.stdout or '')
            if proc.returncode != 0:
                print(proc.stderr or '', file=sys.stderr)

    return 0


if __name__ == '__main__':
    sys.exit(main())
