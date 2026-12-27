"""短期记忆保存完整对话，按需构建独立的模型上下文。"""
from __future__ import annotations

from miniagent.core.context import compress, truncate
from miniagent.core.message import Message
from miniagent.core.protocols import ChatModel


class ShortTermMemory:
    """保留原列表引用，检查点可对 message 做原地回滚。"""

    def __init__(self, max_tokens: int, llm: ChatModel | None = None):
        self.max_tokens = max_tokens
        self.llm = llm
        self.message: list[Message] = []
        self._summary_cache: dict[str, str] = {}

    def add(self, msg: Message) -> None:
        self.message.append(msg)

    def build(self, *, reserved_tokens: int = 0) -> list[Message]:
        """可为外部追加的系统指令和检索结果预留空间。构建视图不会覆盖原历史。"""
        available = max(0, self.max_tokens - max(0, reserved_tokens))
        if self.llm is None:
            return truncate(self.message, available)
        return compress(self.message, self.llm, available, cache=self._summary_cache)
