"""MiniAgent 服务化层（L2）：FastAPI + SSE + 多会话。

对外只需要三样东西：

    from miniagent.server import create_app, SessionStore, DefaultRunner

    app = create_app()          # 生产：DefaultRunner + 真实 LLM
    # 测试：create_app(llm_factory=lambda: FakeLLM(...))  全离线

分层刻意做成三个文件，各自职责单一：
    sessions.py  会话历史（内存 / JSONL）
    runner.py    Agent -> 结构化事件（含 StreamingAgent 优先与 fallback）
    app.py       HTTP 路由 + SSE + 后台 run 线程

为什么这里会直接 import fastapi：
    这是「可选能力层」，只有真正用服务的人才会 import miniagent.server；
    `import miniagent`（核心库）完全不依赖本包，核心照旧能在没装
    fastapi 的环境里用。TECH_STACK §4.3 说「核心 import 不得失败」，本包
    不属于核心。
"""
from __future__ import annotations

from miniagent.server.app import app, create_app
from miniagent.server.runner import DefaultRunner, RunEvent, Runner
from miniagent.server.sessions import SessionStore

__all__ = [
    'app',
    'create_app',
    'DefaultRunner',
    'RunEvent',
    'Runner',
    'SessionStore',
]
