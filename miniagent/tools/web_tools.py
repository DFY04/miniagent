"""P24 · Web 搜索工具（给 GAIA / 需要联网的 Agent 用）。

实现方式：`ddgs`（DuckDuckGo/Bing 等后端的统一封装）。
为什么不在 import 时依赖它：没装 `ddgs` 时，工具调用返回错误字符串，
不会让整个包 import 失败（工具失败的降级原则）。

用法：
    from miniagent.tools import web_tools   # import 即注册
    agent = Agent(llm=llm, tools=["web_search"])
"""
from __future__ import annotations

from typing import Union

from miniagent.core.tool import BaseTool, tool


@tool('web_search')
class WebSearch(BaseTool):
    """在互联网上搜索，返回标题 / URL / 摘要。"""

    description = (
        '在互联网上搜索关键词，返回若干条结果的标题、链接和摘要。'
        '适合查最新信息、事实、人物、地点、数值等。'
    )
    parameters = {
        'type': 'object',
        'properties': {
            'query': {
                'type': 'string',
                'description': '搜索关键词，例如 "2024 年奥运会举办城市"',
            },
            'max_results': {
                'type': 'integer',
                'description': '返回多少条（默认 5，最多 10）',
            },
        },
        'required': ['query'],
    }

    def __init__(self, cfg=None):
        super().__init__(cfg)
        self.default_results = int(self.cfg.get('max_results', 5))
        self.max_results = int(self.cfg.get('max_results_cap', 10))

    def call(self, params: Union[str, dict], **kwargs) -> str:
        """执行搜索。永远返回字符串，不抛异常。"""
        try:
            p = self.parse_params(params)
        except (ValueError, TypeError) as exc:
            return f'错误：参数不是合法 JSON（{exc}）'

        query = str(p.get('query') or '').strip()
        if not query:
            return '错误：query 不能为空'

        try:
            n = int(p.get('max_results', self.default_results))
        except (TypeError, ValueError):
            n = self.default_results
        n = max(1, min(n, self.max_results))

        try:
            from ddgs import DDGS
        except ImportError:
            return '错误：未安装 ddgs，无法联网搜索（pip install ddgs）'

        try:
            rows = list(DDGS().text(query, max_results=n))
        except Exception as exc:                              # noqa: BLE001
            return f'搜索失败：{type(exc).__name__}: {exc}'

        if not rows:
            return f'没有搜到与 {query!r} 相关的结果'

        lines = [f'搜索 {query!r} 的结果（{len(rows)} 条）：']
        for i, row in enumerate(rows, 1):
            title = (row.get('title') or '').strip()
            href = (row.get('href') or row.get('url') or '').strip()
            body = (row.get('body') or row.get('snippet') or '').strip()
            body = body.replace('\n', ' ')[:200]
            lines.append(f'{i}. {title}\n   URL: {href}\n   摘要: {body}')
        return '\n'.join(lines)
