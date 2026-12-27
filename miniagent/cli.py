"""P08 —— 统一 CLI：一个入口跑所有事。

用法（在项目根目录）：

    python -m miniagent.cli --help                              # 看菜单
    python -m miniagent.cli run "丁凤阳是哪里人"                  # 跑一轮 Agent
    python -m miniagent.cli run "文档该怎么切分" --rag miniagent/memory/asn.txt --trace trace.jsonl
    python -m miniagent.cli replay trace.jsonl                  # 回放 trace
    python -m miniagent.cli eval                                # 离线可靠性评测

【这个文件的结构 —— CLI 代码的标准三段式】

    ① build_parser()  ── 只负责"描述菜单"：有哪些子命令、每个要什么参数。
                          它不干活，只声明。argparse 会据此生成 --help 和报错。
    ② cmd_xxx(args)   ── 每道菜的实现。参数已经解析好了，直接用 args.xxx。
    ③ main()          ── 解析 → 分派（args.func(args)）→ 返回退出码。

    ★ "解析" 和 "干活" 必须分开。混在一起的话，参数一多就没法读、没法测。
    ★ 本文件里把「重活」（import LLM、建库）都放在函数内部，
      这样 `--help` 不用真的去连模型、不会有副作用 —— 这叫"延迟导入"。
"""
from __future__ import annotations

import argparse
import json
from contextlib import ExitStack
from pathlib import Path
import os
import sys
import time

# 这个文件的上一级目录 = miniagent 包所在目录（用来拼绝对路径，避免受 cwd 影响）
PKG_DIR = os.path.dirname(os.path.abspath(__file__))


def _similar_files(path: str, n: int = 3):
    """给一个打错的路径，猜猜用户想要哪个文件（基于文件名相似度）。

    为什么值得写：路径打错是 CLI 上最高频的错误（少一个字母、写错扩展名…）。
    与其只报“找不到”，不如直接告诉他“你是不是想写 xxx” —— 体验差很多。
    """
    import difflib

    folder = os.path.dirname(path) or '.'
    base = os.path.basename(path)
    if not os.path.isdir(folder):
        return []
    try:
        names = os.listdir(folder)
    except OSError:
        return []
    return [os.path.join(folder, m) for m in difflib.get_close_matches(base, names, n=n, cutoff=0.6)]


# ============================================================
#  ① 描述菜单
# ============================================================
def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog='miniagent',
        description='MiniAgent 统一入口：跑 agent / 回放 trace / 跑评测',
    )
    sub = p.add_subparsers(dest='cmd', required=True)      # 必须给一个子命令

    # ---------------- run：跑一轮 Agent ----------------
    r = sub.add_parser('run', help='跑一轮 Agent（会真的调模型）')
    r.add_argument('question', help='要问的问题')
    r.add_argument('--provider', default='dashscope',
                   help='模型供应商：dashscope（默认）/ deepseek')
    r.add_argument('--model', default=None,
                   help='模型名（默认随 provider：dashscope→qwen-max，deepseek→deepseek-chat）')
    r.add_argument('--base-url', dest='base_url', default=None, metavar='URL',
                   help='覆盖模型服务地址（自建 OpenAI 兼容服务时用）')
    r.add_argument('--api-key-env', dest='api_key_env', default=None, metavar='VAR',
                   help='从哪个环境变量读 key（默认按 provider 推）')
    r.add_argument('--system', dest='system_message',
                   default='你是一个智能助手。回答时优先依据检索到的参考资料；资料里没有就说不知道。',
                   help='system 人设')
    r.add_argument('--max-steps', type=int, default=10, help='最多几步（默认 10）')
    r.add_argument('--tools', default='now,add', help='挂哪些工具，逗号分隔（默认 now,add）')
    r.add_argument('--rag', metavar='TXT', default=None,
                   help='知识库文件；给了就启用长期记忆（例：miniagent/memory/asn.txt）')
    r.add_argument('--max-retries', type=int, default=2, help='LLM 调用失败重试次数（默认 2）')
    r.add_argument('--loop-window', type=int, default=3,
                   help='死循环检测窗口：连续 N 次同样调用就中止（0 = 不检测）')
    r.add_argument('--loop-period', type=int, choices=[1, 2, 3], default=2,
                   help='检测最长多少次调用构成的周期（2 可识别 ABABAB）')
    r.add_argument('--max-tool-calls', type=int, default=32, help='整轮最多派发几次工具，回滚不重置')
    r.add_argument('--context-tokens', type=int, default=8000, help='发送给模型的历史估算预算')
    r.add_argument('--mcp-config', type=Path, help='显式启动可信的本地 stdio 服务，见 docs/reliability.md')
    r.add_argument('--max-tokens', type=int, default=None, help='预算：这轮最多花多少 token')
    r.add_argument('--trace', metavar='JSONL', default=None,
                   help='把事件写到这个文件（例：--trace trace.jsonl）')
    r.add_argument('--otel', action='store_true',
                   help='打开 OpenTelemetry 可观测性（打印 span + 本轮 token/成本汇总；'
                        '需 pip install "miniagent[observe]"）')
    r.add_argument('--approve', choices=['ask', 'auto', 'deny'], default='ask',
                   help='写文件、执行 Python、MCP 和危险词匹配时，ask=每次问我（默认）、auto=自动批准、deny=一律拒绝')
    r.add_argument('--verbose', action='store_true', help='把每一步事件也打出来')
    r.add_argument('--workdir', metavar='DIR', default=None,
                   help='工作目录：给了就启用 Checkpoint（文件+上下文可回滚），不传 = 关掉')
    r.add_argument('--rollback', choices=['ask', 'never'], default='never',
                   help='每步结束要不要问你“是否回滚”（需配合 --workdir）')
    r.add_argument('--rollback-on-abort', action='store_true',
                   help='中止时撤销本轮已登记的文件修改，要求独占 --workdir，不含 MCP 等外部副作用')
    r.set_defaults(func=cmd_run)

    # ---------------- replay：回放 trace ----------------
    s = sub.add_parser('replay', help='回放一次 trace（按时间线打印）')
    s.add_argument('path', help='trace 文件（JSONL）')
    s.add_argument('--trace-id', default=None, help='只看某一次 run（文件里有很多次时用）')
    s.set_defaults(func=cmd_replay)

    e = sub.add_parser('eval', help='离线验证工具调用、回滚、压缩和沙箱，可选 MCP')
    e.add_argument('--mcp', action='store_true', help='同时启动本地 MCP 测试服务')
    e.add_argument('--report', type=Path, help='写入 Markdown 报告')
    e.add_argument('--json', type=Path, help='写入机器可读 JSON')
    e.add_argument('--live-cases', type=Path, help='改用真实模型跑自定义 JSONL，会发送题目并产生费用')
    e.add_argument('--provider', choices=['dashscope', 'deepseek'], default='dashscope')
    e.add_argument('--model')
    e.set_defaults(func=cmd_eval)

    return p


# ============================================================
#  ② 每道菜的实现
# ============================================================
def _mount_mcp(config_path, tools, stack):
    """只读取用户显式指定的可信配置。配置可启动进程，不能来自模型输出。"""
    from miniagent.mcp import MCPClient
    cfg = json.loads(config_path.read_text(encoding='utf-8-sig'))
    if not isinstance(cfg, dict) or set(cfg) - {
        'command', 'args', 'prefix', 'allowed_tools', 'connect_timeout', 'call_timeout', 'cwd'
    }:
        raise ValueError('MCP 配置需要一个 stdio 服务对象，请检查字段')
    if not isinstance(cfg.get('allowed_tools'), list) or not cfg['allowed_tools']:
        raise ValueError('MCP 配置必须明确列出 allowed_tools')
    if not isinstance(cfg.get('args', []), list) or not all(isinstance(a, str) for a in cfg.get('args', [])):
        raise ValueError('MCP args 必须是字符串数组')
    if cfg.get('command') == '{python}':
        cfg['command'] = sys.executable
    cfg.setdefault('prefix', 'mcp_')
    client = stack.enter_context(MCPClient.stdio(**cfg))
    names = {t if isinstance(t, str) else t['name'] for t in tools}
    collision = names.intersection(client.tool_names())
    if collision:
        raise ValueError(f'MCP 工具与本地工具重名，请修改 prefix：{sorted(collision)}')
    tools.extend(client.tools)


def cmd_run(args) -> int:
    if (args.rollback_on_abort or args.rollback == 'ask') and not args.workdir:
        raise ValueError('回滚选项需要 --workdir')
    if min(args.max_retries, args.loop_window, args.max_tool_calls, args.max_steps) < 0:
        raise ValueError('重试、步数、循环窗口和调用上限不能为负数')
    if args.context_tokens < 1 or (args.max_tokens is not None and args.max_tokens < 1):
        raise ValueError('token 预算必须为正数')
    with ExitStack() as stack:
        return _run(args, stack)


def _run(args, stack) -> int:
    """跑一轮 Agent：装配所有零件 → 跑 → 打印结果。"""
    # 延迟导入：这些 import 有副作用（注册工具）或需要网络/密钥，别在 --help 时就执行
    from dotenv import load_dotenv
    load_dotenv()                                     # 读 .env 里的 DASHSCOPE_API_KEY

    # ★ 先校验输入（便宜），再装配零件（贵）——“参数错了就别去连模型”
    #   路径打错是最高频的错，这里直接给“猜你想要”的提示。
    if args.rag and not os.path.exists(args.rag):
        print(f'找不到知识库文件: {args.rag}', file=sys.stderr)
        for guess in _similar_files(args.rag):
            print(f'  你是不是想写: {guess}', file=sys.stderr)
        return 1

    from miniagent.core.hooks import EventBus, EventType
    from miniagent.core.mem_agent import Agent
    from miniagent.core.message import Message
    from miniagent.llm import LLMClient, build_llm_cfg
    from miniagent.memory.short_term import ShortTermMemory
    from miniagent.runtime.budget import Budget
    from miniagent.runtime.retry import LoopDetector
    from miniagent.runtime.tracer import Tracer
    from miniagent.tools import demo_tools     # noqa: F401  import 一下，now/add 才会注册

    bus = EventBus()

    # 想把每一步事件打出来看，就把这一行打开（默认只打印对话结果）
    if args.verbose:
        bus.subscribe_all(lambda **kw: print(f'    [事件] {kw}'))

    # ---- Tracer：可选。给了 --trace 就把事件落盘 ----
    tracer = None
    if args.trace:
        tracer = Tracer(args.trace)
        stack.callback(tracer.close)
        tracer.attach(bus)

    # ---- 模型 ----
    # ★ 换供应商只换 cfg：'dashscope'（默认）或 'deepseek'（OpenAI 兼容）。
    #   key 从 .env 读：DASHSCOPE_API_KEY / DEEPSEEK_API_KEY。
    try:
        llm_cfg = build_llm_cfg(args.model, args.provider,
                                base_url=args.base_url,
                                api_key_env=args.api_key_env)
    except ValueError as exc:
        print(f'[配置错误] {exc}', file=sys.stderr)
        return 1
    if args.verbose:
        print(f'    [配置] provider={args.provider}  model={llm_cfg["model"]}  '
              f'server={llm_cfg["model_server"]}')
    # 由主循环统一计数和退避，避免网络层与主循环重复重试。
    llm_cfg['retries'] = 0
    llm = LLMClient(llm_cfg)

    # ---- 可观测性（2026-11 补厚）：把事件总线桥成 OTel span + token/成本指标 ----
    # ★ 和 tracer/budget 一样，这里只「挂一个订阅者」，主循环一行不用改。
    #   模型名要显式传：事件 payload 里没有模型字段，而模型决定单价。
    obs = None
    if getattr(args, 'otel', False):
        try:
            from miniagent.observability import attach
        except Exception as exc:                      # 没装 OTel SDK 时给出可操作提示
            print(f'[可观测性] 不可用：{exc}', file=sys.stderr)
            return 1
        obs = attach(bus, model=llm_cfg['model'])
        stack.callback(obs.shutdown)

    # ---- 短期记忆（把 llm 传进去，超预算时能做摘要压缩）----
    mem = ShortTermMemory(max_tokens=args.context_tokens, llm=llm)

    # ---- 长期记忆：只有给了 --rag 才启用（文件存在性已在开头校验过）----
    rag = None
    if args.rag:
        from miniagent.memory.vector_store import DashScopeChromaRAG
        stem = os.path.splitext(os.path.basename(args.rag))[0]
        rag = DashScopeChromaRAG(
            collection_name=f'cli_{stem}',
            file_path=args.rag,
            # ★ 固定成包内绝对路径：默认的 './chroma_db' 会跟着 cwd 走，
            #   在项目根跑和在别的目录跑会变成两个库（踩过这个坑）。
            persist_path=os.path.join(PKG_DIR, 'memory', 'chroma_db'),
        )

    # ---- 死循环检测：--loop-window 0 表示关掉 ----
    loop_detector = LoopDetector(window=args.loop_window, max_period=args.loop_period) if args.loop_window else None

    # ---- 预算：只在给了 --max-tokens 时启用（Budget 靠 attach 订阅事件记账）----
    budget = None
    if args.max_tokens:
        budget = Budget(max_tokens=args.max_tokens)
        budget.attach(bus)

    # ---- 审批闸门（P09）：危险操作执行前拦一下 ----
    # ★ 同一个 ApprovalGate，三种行为，只差一个 policy 函数：
    #     ask  → policy=None → input() 问人（真人用）
    #     auto → 永远批准（信得过的批处理）
    #     deny → 永远拒绝（CI / 演练「拦得住吗」）
    from miniagent.runtime.approval import ApprovalGate

    if args.approve == 'auto':
        _policy = lambda name, cmd: True      # noqa: E731
    elif args.approve == 'deny':
        _policy = lambda name, cmd: False     # noqa: E731
    else:
        _policy = None                        # 交互模式
    ApprovalGate(policy=_policy).attach(bus)  # ★ 接入 = 挂个订阅者，主循环一行不用改

    # ---- Checkpoint（P10）：回滚要有个“工作目录”作为边界 ----
    # ★ 它是唯一【不能】靠挂订阅者完成的功能：回滚要把主循环的 step 拨小，
    #   订阅者改不了循环变量，所以 Agent 得直面接一个 ckpt + 一个决策者。
    ckpt = None
    rollback_gate = None
    workdir = os.path.abspath(args.workdir) if args.workdir else None
    if workdir:
        os.makedirs(workdir, exist_ok=True)
        from miniagent.checkpoint import Checkpoint
        from miniagent.runtime.rollback import RollbackGate

        # 喂 mem.message（内部分那个 list 的【引用】）—— 回滚就是原地截断它
        ckpt = Checkpoint(workdir, mem.message)
        if args.rollback == 'ask':
            rollback_gate = RollbackGate()    # 不传 policy → input() 问人
        else:
            rollback_gate = None              # never：装了 ckpt 但不问（只能手摇 rollback）
        print(f'[checkpoint] 工作目录 = {workdir}（启动时 step = {ckpt.step}）')

    # ---- 工具清单：给了 --workdir 就额外挂上文件工具（回滚要有东东可回）----
    tool_specs = [t.strip() for t in args.tools.split(',') if t.strip()]
    if 'python_sandbox' in tool_specs:
        from miniagent.tools import sandbox  # noqa: F401
    if not workdir and {'write_file', 'read_file'}.intersection(tool_specs):
        raise ValueError('文件工具需要 --workdir')
    if workdir:
        from miniagent.tools import file_tools     # noqa: F401  import 即注册

        # ★ root 必须和 Checkpoint 的 root 一致：越界的文件 Checkpoint 存不了档
        tool_specs += [{'name': 'write_file', 'root': workdir},
                       {'name': 'read_file', 'root': workdir}]

    if args.mcp_config:
        _mount_mcp(args.mcp_config, tool_specs, stack)
    # ---- 装配 Agent ----
    agent = Agent(
        llm=llm,
        system_message=args.system_message,
        tools=tool_specs,
        max_steps=args.max_steps,
        mem=mem,
        bus=bus,
        rag=rag,
        budget=budget,
        loop_detector=loop_detector,
        max_retries=args.max_retries,
        max_tool_calls=args.max_tool_calls,
        rollback_on_abort=args.rollback_on_abort,
        sleep=time.sleep,
        ckpt=ckpt,                        # ★ P10
        rollback_gate=rollback_gate,      # ★ P10
    )

    # ---- 跑：run() 是生成器，必须迭代 ----
    print(f'用户: {args.question}\n')
    reason = 'done'
    try:
        for msg in agent.run([Message.user(args.question)]):
            reason = msg.extra.get('stop_reason', reason)
            if msg.content:
                print(f'{msg.role}> {msg.content}\n')
            for call in msg.calls:
                print(f'assistant> [调工具] {call.name}({call.arguments})')
    except KeyboardInterrupt:
        print('\n[已中断]')
        return 130                                   # 惯例：Ctrl+C 的退出码是 130

    if tracer is not None:
        print(f'trace 已写到: {args.trace}')
        print(f'（看它：miniagent replay {args.trace}）')

    if obs is not None:
        summary = obs.summary()
        print(f"[otel] 本轮 {summary['llm_calls']} 次 LLM / {summary['tool_calls']} 次工具 / "
              f"{summary['input_tokens']}+{summary['output_tokens']} tokens / "
              f"${summary['cost_usd']:.8f}")
    if reason != 'done':
        print(f'[中止] {reason}', file=sys.stderr)
        return 2
    return 0


def cmd_replay(args) -> int:
    """回放 trace：直接复用 P05 写好的 replay()，这里只是"接线"。"""
    from miniagent.runtime.tracer import replay

    if not os.path.exists(args.path):
        print(f'找不到 trace 文件: {args.path}', file=sys.stderr)
        return 1
    replay(args.path, trace_id=args.trace_id)
    return 0


def cmd_eval(args) -> int:
    """默认只跑本地脚本模型。真实模型仅在显式给出 --live-cases 时使用。"""
    if args.report and args.json and args.report.resolve() == args.json.resolve():
        raise ValueError('报告和 JSON 需要不同的输出路径')
    if args.live_cases:
        if args.mcp:
            raise ValueError('--mcp 只适用于离线可靠性评测')
        from dotenv import load_dotenv
        from miniagent.core.mem_agent import Agent
        from miniagent.eval.harness import load_cases, run_eval, write_report
        from miniagent.llm import build_llm_cfg, LLMClient
        from miniagent.memory.short_term import ShortTermMemory
        from miniagent.runtime.retry import LoopDetector
        from miniagent.tools import demo_tools  # noqa: F401
        cases = load_cases(args.live_cases)
        load_dotenv()
        cfg = build_llm_cfg(args.model, args.provider)
        cfg['retries'] = 0

        def factory():
            return Agent(LLMClient(cfg), tools=['now', 'add'], mem=ShortTermMemory(8000),
                         loop_detector=LoopDetector(window=3, max_period=2),
                         max_steps=10, max_tool_calls=32, max_retries=2)

        result = run_eval(factory, cases)
        result.update(mode='live', model=cfg['model'], provider=args.provider)
        if args.report:
            write_report(result, args.report, title=f"自定义题目评测 · {args.provider} / {cfg['model']}")
    else:
        from miniagent.eval.reliability import run_suite, render_report
        result = run_suite(include_mcp=args.mcp)
        for row in result['rows']:
            print(f"[{'PASS' if row['ok'] else 'FAIL'}] {row['name']}  {row['detail']}")
        if args.report:
            args.report.parent.mkdir(parents=True, exist_ok=True)
            args.report.write_text(render_report(result), encoding='utf-8')
    if args.json:
        args.json.parent.mkdir(parents=True, exist_ok=True)
        args.json.write_text(json.dumps(result, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    print(f"{result['mode']}  {result['passed']}/{result['total']}")
    return 0 if result['total'] and result['passed'] == result['total'] else 1


# ============================================================
#  ③ 入口：解析 → 分派 → 退出码
# ============================================================
def main(argv=None) -> int:
    args = build_parser().parse_args(argv)
    try:
        return args.func(args)          # ★ 分派：每个子命令自己存了 func
    except KeyboardInterrupt:
        print('\n[已中断]')
        return 130
    except Exception as e:              # 兜底：别把一屏栈甩给用户
        print(f'\n[出错] {type(e).__name__}: {e}', file=sys.stderr)
        return 1


if __name__ == '__main__':
    sys.exit(main())
